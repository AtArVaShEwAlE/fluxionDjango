"""Phase 29E tests: reports and boards in groups (shared by owners, made by group owner/admin). Real DB."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from django.conf import settings
from django.test import Client
from accounts.models import User
from charts.models import Chart, Dashboard, Report
from datasets.models import Dataset
from groups.models import ChartShare, Group, GroupBoard, GroupReport, Membership

rows = []


def check(label, got, expected):
    exp = expected if isinstance(expected, (list, tuple, set)) else [expected]
    ok = got in exp
    rows.append((('PASS' if ok else 'FAIL'), label, got, '/'.join(map(str, exp))))
    return ok


def js(r):
    try:
        return r.json()
    except Exception:
        return {}


def post(c, url, data=None):
    return c.post(url, json.dumps(data if data is not None else {}), content_type='application/json')


H = {'HTTP_HOST': 'localhost'}
PW = 'Tst-pass-12345'
PREFIX = 'zz_test_r'
User.objects.filter(username__startswith=PREFIX).delete()
sa = User.objects.create_user('zz_test_ra', 'zz_ra@example.com', PW)   # group owner
sb = User.objects.create_user('zz_test_rb', 'zz_rb@example.com', PW)   # member, owns a report + a board
sc = User.objects.create_user('zz_test_rc', 'zz_rc@example.com', PW)   # viewer
sd = User.objects.create_user('zz_test_rd', 'zz_rd@example.com', PW)   # outsider
se = User.objects.create_user('zz_test_re', 'zz_re@example.com', PW)   # admin

CSV = b'name,sales,cost\na,10,1\nb,20,2\nc,30,3\n'


def make_chart(owner, title):
    os.makedirs(settings.UPLOAD_ROOT, exist_ok=True)
    fname = f'{owner.id}_zz_rep_{title.replace(" ", "_")}.csv'
    with open(os.path.join(settings.UPLOAD_ROOT, fname), 'wb') as f:
        f.write(CSV)
    ds = Dataset.objects.create(owner=owner, filename=fname, original_filename='zz_rep.csv', file_size=len(CSV),
                                rows=3, columns=3, column_names=['name', 'sales', 'cost'],
                                data_types={'name': 'object', 'sales': 'int64', 'cost': 'int64'}, preview_data=[])
    return Chart.objects.create(owner=owner, dataset=ds, title=title, chart_type='bar',
                                config={'x_axis': 'name', 'y_axis': 'sales', 'color_scheme': 'default', 'chart_options': {}})


try:
    anon, A, B, C, D, E = (Client(**H) for _ in range(6))
    for cl, u in ((A, sa), (B, sb), (C, sc), (D, sd), (E, se)):
        cl.force_login(u)

    g = Group.objects.create(name='ZZ rep team', owner=sa)
    for u, role in ((sa, 'owner'), (sb, 'member'), (sc, 'viewer'), (se, 'admin')):
        Membership.objects.create(group=g, user=u, role=role)
    g2 = Group.objects.create(name='ZZ rep other', owner=sa)
    for u, role in ((sa, 'owner'), (sb, 'member')):
        Membership.objects.create(group=g2, user=u, role=role)
    gd = Group.objects.create(name='ZZ rep outsider', owner=sd)
    Membership.objects.create(group=gd, user=sd, role='owner')

    ca = make_chart(sa, 'ZZ R chart A')
    cb = make_chart(sb, 'ZZ R chart B')
    cb2 = make_chart(sb, 'ZZ R chart B2')
    cd = make_chart(sd, 'ZZ R chart D')

    rb = Report.objects.create(owner=sb, title='ZZ B report', chart_ids=[cb.id, cb2.id])
    bb = Dashboard.objects.create(owner=sb, title='ZZ B board', items=[{'chart_id': cb.id, 'size': 'l'}, {'chart_id': cb2.id, 'size': 's'}],
                                  slicers=['name'], slicers_public=False)
    rd = Report.objects.create(owner=sd, title='ZZ D report', chart_ids=[cd.id])

    # ---- anonymous ----
    for url in (f'/item-group-shares/report/{rb.id}', f'/group/{g.id}/report/1', f'/group/{g.id}/board/1',
                f'/group/{g.id}/build/report', f'/group-report-data/{g.id}/1/{cb.id}', f'/group-board-data/{g.id}/1/{cb.id}',
                f'/group-board-slicers/{g.id}/1'):
        check(f'anon GET {url.split("/")[1]}', anon.get(url).status_code, 302)
    for url in (f'/share-item-group/report/{rb.id}', f'/unshare-item-group/report/{rb.id}',
                f'/group-item-remove/{g.id}/report/1', f'/group-item-save/{g.id}/report'):
        check(f'anon POST {url.split("/")[1]}', post(anon, url, {}).status_code, 302)

    # ---- share my report / board ----
    check('options: not owner', B.get(f'/item-group-shares/report/{rd.id}').status_code, 404)
    check('options: bad kind', B.get(f'/item-group-shares/chart/{rb.id}').status_code, 404)
    o = js(B.get(f'/item-group-shares/report/{rb.id}'))
    check('options lists my groups', sorted(x['name'] for x in o['groups']), [sorted(['ZZ rep team', 'ZZ rep other'])])
    check('options viewer cannot share', {x['name']: x['can_share'] for x in js(C.get(f'/item-group-shares/report/{rd.id}')).get('groups', [])}, [{}])
    check('share: not owner', post(A, f'/share-item-group/report/{rb.id}', {'group_id': g.id}).status_code, 404)
    check('share: outsider group', post(B, f'/share-item-group/report/{rb.id}', {'group_id': gd.id}).status_code, 404)
    check('share: no group id', post(B, f'/share-item-group/report/{rb.id}', {}).status_code, 400)
    check('share: bool group id', post(B, f'/share-item-group/report/{rb.id}', {'group_id': True}).status_code, 400)
    rc = Report.objects.create(owner=sc, title='ZZ C report', chart_ids=[])
    check('share: viewer 403', post(C, f'/share-item-group/report/{rc.id}', {'group_id': g.id}).status_code, 403)
    r1 = post(B, f'/share-item-group/report/{rb.id}', {'group_id': g.id})
    check('share report ok', (r1.status_code, js(r1).get('created')), [(200, True)])
    r2 = post(B, f'/share-item-group/report/{rb.id}', {'group_id': g.id})
    check('share again = same row', (r2.status_code, js(r2).get('created'), GroupReport.objects.filter(group=g, report=rb).count()), [(200, False, 1)])
    r3 = post(B, f'/share-item-group/board/{bb.id}', {'group_id': g.id})
    check('share board ok', (r3.status_code, js(r3).get('created')), [(200, True)])
    check('options shows shared', [x['shared'] for x in js(B.get(f'/item-group-shares/report/{rb.id}'))['groups'] if x['id'] == g.id], [[True]])
    gr = GroupReport.objects.get(group=g, report=rb)
    gb = GroupBoard.objects.get(group=g, board=bb)

    # ---- open shared report ----
    for name, cl in (('owner', A), ('member', B), ('viewer', C), ('admin', E)):
        check(f'{name} opens shared report', cl.get(f'/group/{g.id}/report/{gr.id}').status_code, 200)
        check(f'{name} opens shared board', cl.get(f'/group/{g.id}/board/{gb.id}').status_code, 200)
    check('outsider report 404', D.get(f'/group/{g.id}/report/{gr.id}').status_code, 404)
    check('outsider board 404', D.get(f'/group/{g.id}/board/{gb.id}').status_code, 404)
    check('other group (member of both) 404', B.get(f'/group/{g2.id}/report/{gr.id}').status_code, 404)
    check('missing item 404', A.get(f'/group/{g.id}/report/999999').status_code, 404)
    page = C.get(f'/group/{g.id}/report/{gr.id}').content.decode()
    check('report page lists both charts', ('ZZ R chart B' in page, 'ZZ R chart B2' in page), [(True, True)])
    check('report page: link + pdf button', ('id="giLinkBtn"' in page, 'id="giPdfBtn"' in page), [(True, True)])
    check('viewer sees no Edit on shared report', '/build/report/' in page, False)
    check('report page leaks no dataset file name', 'zz_rep.csv' in page, False)

    # ---- data endpoints ----
    d = C.get(f'/group-report-data/{g.id}/{gr.id}/{cb.id}')
    check('viewer chart data ok', (d.status_code, js(d).get('success')), [(200, True)])
    check('outsider chart data 404', D.get(f'/group-report-data/{g.id}/{gr.id}/{cb.id}').status_code, 404)
    check('chart not in report 404', A.get(f'/group-report-data/{g.id}/{gr.id}/{ca.id}').status_code, 404)
    check('chart of other owner 404', A.get(f'/group-report-data/{g.id}/{gr.id}/{cd.id}').status_code, 404)
    check('board data ok', (C.get(f'/group-board-data/{g.id}/{gb.id}/{cb.id}').status_code), 200)
    check('board data: outsider 404', D.get(f'/group-board-data/{g.id}/{gb.id}/{cb.id}').status_code, 404)
    check('board data: chart not in board 404', A.get(f'/group-board-data/{g.id}/{gb.id}/{ca.id}').status_code, 404)
    check('report id used as board id 404', A.get(f'/group-board-data/{g.id}/{gr.id + 999}/{cb.id}').status_code, 404)

    # ---- slicers: hidden unless owner allowed ----
    bp = C.get(f'/group/{g.id}/board/{gb.id}').content.decode()
    check('slicers off: no slicer url in page', '/group-board-slicers/' in bp, False)
    check('slicers off: endpoint empty', js(C.get(f'/group-board-slicers/{g.id}/{gb.id}')).get('slicers'), [[]])
    bb.slicers_public = True
    bb.save()
    bp = C.get(f'/group/{g.id}/board/{gb.id}').content.decode()
    check('slicers on: slicer url in page', '/group-board-slicers/' in bp, True)
    check('slicers on: endpoint has options', len(js(C.get(f'/group-board-slicers/{g.id}/{gb.id}')).get('slicers', [])), 1)
    check('slicers on: outsider 404', D.get(f'/group-board-slicers/{g.id}/{gb.id}').status_code, 404)
    bb.slicers_public = False
    bb.save()
    check('board tile sizes kept', ('"size": "l"' in bp or '"size":"l"' in bp), True)

    # ---- charts shared in the group, then make a report ----
    check('build page: member 404', B.get(f'/group/{g.id}/build/report').status_code, 404)
    check('build page: viewer 404', C.get(f'/group/{g.id}/build/board').status_code, 404)
    check('build page: outsider 404', D.get(f'/group/{g.id}/build/report').status_code, 404)
    check('build page: bad kind 404', A.get(f'/group/{g.id}/build/chart').status_code, 404)
    check('build page: owner 200', A.get(f'/group/{g.id}/build/report').status_code, 200)
    check('build page: admin 200', E.get(f'/group/{g.id}/build/board').status_code, 200)
    post(A, f'/share-chart-group/{ca.id}', {'group_id': g.id})
    post(B, f'/share-chart-group/{cb.id}', {'group_id': g.id})
    post(B, f'/share-chart-group/{cb2.id}', {'group_id': g2.id})   # only in the OTHER group
    bp = A.get(f'/group/{g.id}/build/report').content.decode()
    check('picker lists charts shared to this group', ('ZZ R chart A' in bp, 'ZZ R chart B' in bp), [(True, True)])
    check('picker hides chart shared elsewhere', 'ZZ R chart B2' in bp, False)
    check('picker names the sharer', 'zz_test_rb' in bp, True)

    sv = f'/group-item-save/{g.id}/report'
    check('save: member 403', post(B, sv, {'title': 'x', 'chart_ids': [ca.id]}).status_code, 403)
    check('save: viewer 403', post(C, sv, {'title': 'x', 'chart_ids': [ca.id]}).status_code, 403)
    check('save: outsider 404', post(D, sv, {'title': 'x', 'chart_ids': [ca.id]}).status_code, 404)
    check('save: bad kind 404', post(A, f'/group-item-save/{g.id}/chart', {}).status_code, 404)
    check('save: empty 400', post(A, sv, {'title': 'x', 'chart_ids': []}).status_code, 400)
    check('save: not a list 400', post(A, sv, {'title': 'x', 'chart_ids': 'abc'}).status_code, 400)
    check('save: junk id 400', post(A, sv, {'title': 'x', 'chart_ids': ['abc']}).status_code, 400)
    check('save: chart not shared in group 403', post(A, sv, {'title': 'x', 'chart_ids': [cd.id]}).status_code, 403)
    check('save: chart shared only elsewhere 403', post(A, sv, {'title': 'x', 'chart_ids': [cb2.id]}).status_code, 403)
    check('save: too many 400', post(A, sv, {'title': 'x', 'chart_ids': list(range(1, 40))}).status_code, 400)
    check('save: bad json 400', A.post(sv, 'nope', content_type='application/json').status_code, 400)
    ok = post(A, sv, {'title': '  Team report  ', 'chart_ids': [cb.id, ca.id, cb.id]})
    check('owner makes report', (ok.status_code, js(ok).get('success')), [(200, True)])
    mr = GroupReport.objects.get(group=g, title='Team report')
    check('made report: ids deduped, order kept', mr.chart_ids, [[cb.id, ca.id]])
    check('made report: no source report', mr.report_id, [None])
    check('made report: creator', mr.created_by_id, sa.id)
    mp = C.get(f'/group/{g.id}/report/{mr.id}')
    check('viewer opens made report', mp.status_code, 200)
    check('made report page shows sharers', ('zz_test_rb' in mp.content.decode(), 'Shared by' in mp.content.decode()), [(True, True)])
    check('made report data for member chart', js(C.get(f'/group-report-data/{g.id}/{mr.id}/{cb.id}')).get('success'), True)
    check('outsider made report 404', D.get(f'/group/{g.id}/report/{mr.id}').status_code, 404)

    # ---- unshared chart drops out of the made report ----
    check('member unshares own chart', post(B, f'/unshare-chart-group/{cb.id}', {'group_id': g.id}).status_code, 200)
    check('made report data: unshared chart 404', C.get(f'/group-report-data/{g.id}/{mr.id}/{cb.id}').status_code, 404)
    page = C.get(f'/group/{g.id}/report/{mr.id}').content.decode()
    check('made report page drops unshared chart', ('ZZ R chart B' in page, 'ZZ R chart A' in page), [(False, True)])
    check('stored ids untouched (comes back when re-shared)', GroupReport.objects.get(pk=mr.id).chart_ids, [[cb.id, ca.id]])
    post(B, f'/share-chart-group/{cb.id}', {'group_id': g.id})
    check('re-share brings chart back', 'ZZ R chart B' in C.get(f'/group/{g.id}/report/{mr.id}').content.decode(), True)
    check('shared report unaffected by chart unshare', 'ZZ R chart B' in C.get(f'/group/{g.id}/report/{gr.id}').content.decode(), True)

    # ---- edit made report ----
    eb = f'/group/{g.id}/build/report/{mr.id}'
    check('edit page: owner 200', A.get(eb).status_code, 200)
    check('edit page: admin 200', E.get(eb).status_code, 200)
    check('edit page: member 404', B.get(eb).status_code, 404)
    check('edit page: shared item 404', A.get(f'/group/{g.id}/build/report/{gr.id}').status_code, 404)
    check('save edit: member 403', post(B, sv, {'id': mr.id, 'title': 'hack', 'chart_ids': [ca.id]}).status_code, 403)
    check('save edit: shared item 403', post(A, sv, {'id': gr.id, 'title': 'hack', 'chart_ids': [ca.id]}).status_code, 403)
    check('save edit: missing 404', post(A, sv, {'id': 999999, 'title': 'x', 'chart_ids': [ca.id]}).status_code, 404)
    check('save edit: other group item 404', post(B, f'/group-item-save/{g2.id}/report', {'id': mr.id, 'title': 'x', 'chart_ids': [cb2.id]}).status_code, 404)
    up = post(E, sv, {'id': mr.id, 'title': 'Renamed', 'chart_ids': [ca.id]})
    check('admin edits made report', (up.status_code, GroupReport.objects.get(pk=mr.id).title, GroupReport.objects.get(pk=mr.id).chart_ids), [(200, 'Renamed', [ca.id])])
    check('edit keeps creator', GroupReport.objects.get(pk=mr.id).created_by_id, sa.id)

    # ---- creator keeps edit rights even after demotion; others cannot ----
    er = post(E, sv, {'title': 'By admin', 'chart_ids': [ca.id]})
    ar = GroupReport.objects.get(pk=js(er)['id'])
    Membership.objects.filter(group=g, user=se).update(role='member')
    check('demoted creator may still edit', post(E, sv, {'id': ar.id, 'title': 'By admin 2', 'chart_ids': [ca.id]}).status_code, 200)
    check('demoted creator may not create', post(E, sv, {'title': 'new', 'chart_ids': [ca.id]}).status_code, 403)
    check('demoted creator may not edit owner item', post(E, sv, {'id': mr.id, 'title': 'z', 'chart_ids': [ca.id]}).status_code, 403)
    check('demoted creator may delete own', post(E, f'/group-item-remove/{g.id}/report/{ar.id}').status_code, 200)
    Membership.objects.filter(group=g, user=se).update(role='admin')

    # ---- make a board ----
    sb_url = f'/group-item-save/{g.id}/board'
    check('board save: member 403', post(B, sb_url, {'title': 'x', 'items': [{'chart_id': ca.id}]}).status_code, 403)
    check('board save: empty 400', post(A, sb_url, {'title': 'x', 'items': []}).status_code, 400)
    check('board save: not shared here 403', post(A, sb_url, {'title': 'x', 'items': [{'chart_id': cd.id}]}).status_code, 403)
    check('board save: items not list 400', post(A, sb_url, {'title': 'x', 'items': 'a'}).status_code, 400)
    okb = post(A, sb_url, {'title': 'Team board', 'refresh_seconds': 60,
                           'items': [{'chart_id': ca.id, 'size': 'l'}, {'chart_id': cb.id, 'size': 'weird'}]})
    check('owner makes board', (okb.status_code, js(okb).get('success')), [(200, True)])
    mb = GroupBoard.objects.get(group=g, title='Team board')
    check('board: sizes cleaned, refresh kept', (mb.items, mb.refresh_seconds),
          [([{'chart_id': ca.id, 'size': 'l'}, {'chart_id': cb.id, 'size': 'm'}], 60)])
    check('viewer opens made board', C.get(f'/group/{g.id}/board/{mb.id}').status_code, 200)
    check('made board data ok', js(C.get(f'/group-board-data/{g.id}/{mb.id}/{cb.id}')).get('success'), True)
    check('made board: no slicers ever', (js(C.get(f'/group-board-slicers/{g.id}/{mb.id}')).get('slicers'),
                                          '/group-board-slicers/' in C.get(f'/group/{g.id}/board/{mb.id}').content.decode()), [([], False)])
    check('made board: bad refresh -> 0', (post(A, sb_url, {'id': mb.id, 'title': 'Team board', 'refresh_seconds': 7, 'items': [{'chart_id': ca.id}]}).status_code,
                                           GroupBoard.objects.get(pk=mb.id).refresh_seconds), [(200, 0)])
    check('edit board page: owner 200', A.get(f'/group/{g.id}/build/board/{mb.id}').status_code, 200)

    # ---- group page ----
    gp = B.get(f'/group/{g.id}').content.decode()
    check('group page lists shared + made', ('ZZ B report' in gp, 'Team report' in gp or 'Renamed' in gp, 'ZZ B board' in gp, 'Team board' in gp), [(True, True, True, True)])
    check('owner sees make buttons', ('Make a report from shared charts' in A.get(f'/group/{g.id}').content.decode()), True)
    check('member sees no make button', 'Make a report from shared charts' in gp, False)
    vp = C.get(f'/group/{g.id}').content.decode()
    check('viewer sees open but no remove-item', ('/report/' in vp, 'data-act="remove-item"' in vp), [(True, False)])
    check('sharer sees remove on own shared', 'data-act="remove-item"' in gp, True)

    # ---- remove ----
    check('remove: viewer 403', post(C, f'/group-item-remove/{g.id}/report/{gr.id}').status_code, 403)
    check('remove: outsider 404', post(D, f'/group-item-remove/{g.id}/report/{gr.id}').status_code, 404)
    check('remove: bad kind 404', post(A, f'/group-item-remove/{g.id}/chart/{gr.id}').status_code, 404)
    check('remove: member on made item 403', post(B, f'/group-item-remove/{g.id}/board/{mb.id}').status_code, 403)
    check('remove: wrong group 404', post(B, f'/group-item-remove/{g2.id}/report/{gr.id}').status_code, 404)
    check('remove: sharer stops share', post(B, f'/group-item-remove/{g.id}/board/{gb.id}').status_code, 200)
    check('remove keeps the owners board', Dashboard.objects.filter(pk=bb.id).exists(), True)
    check('remove: owner deletes made board', post(A, f'/group-item-remove/{g.id}/board/{mb.id}').status_code, 200)
    check('removed board page 404', A.get(f'/group/{g.id}/board/{mb.id}').status_code, 404)
    post(B, f'/share-item-group/board/{bb.id}', {'group_id': g.id})
    check('unshare via owner API', post(B, f'/unshare-item-group/board/{bb.id}', {'group_id': g.id}).status_code, 200)
    check('unshare again 404', post(B, f'/unshare-item-group/board/{bb.id}', {'group_id': g.id}).status_code, 404)
    check('unshare: not owner 404', post(A, f'/unshare-item-group/report/{rb.id}', {'group_id': g.id}).status_code, 404)

    # ---- leave / removed: shared items go, made items stay ----
    check('member leaves', post(B, f'/leave-group/{g.id}').status_code, 200)
    check('leaving drops shared report', GroupReport.objects.filter(group=g, report=rb).count(), 0)
    check('leaving keeps made report', GroupReport.objects.filter(pk=mr.id).exists(), True)
    check('leaving keeps own report itself', Report.objects.filter(pk=rb.id).exists(), True)
    check('left member cannot open', B.get(f'/group/{g.id}/report/{mr.id}').status_code, 404)
    Membership.objects.create(group=g, user=sb, role='member')
    post(B, f'/share-item-group/report/{rb.id}', {'group_id': g.id})
    post(B, f'/share-item-group/board/{bb.id}', {'group_id': g.id})
    check('re-shared before removal', GroupReport.objects.filter(group=g, report=rb).count() + GroupBoard.objects.filter(group=g, board=bb).count(), 2)
    check('admin removes member', E.delete(f'/group-member-remove/{g.id}/{sb.id}').status_code, 200)
    check('removed member items dropped', GroupReport.objects.filter(group=g, report=rb).count() + GroupBoard.objects.filter(group=g, board=bb).count(), 0)

    # ---- source deleted / chart deleted / group deleted ----
    Membership.objects.create(group=g2, user=sd, role='member')
    post(D, f'/share-item-group/report/{rd.id}', {'group_id': g2.id})
    gd_item = GroupReport.objects.get(group=g2, report=rd)
    check('outsider-of-g member sees d report in g2', A.get(f'/group/{g2.id}/report/{gd_item.id}').status_code, 200)
    cd.delete()
    check('deleted chart skipped in shared report', 'ZZ R chart D' in A.get(f'/group/{g2.id}/report/{gd_item.id}').content.decode(), False)
    rd.delete()
    check('deleting a report removes its group item', GroupReport.objects.filter(pk=gd_item.id).count(), 0)
    check('group delete', A.delete(f'/delete-group/{g.id}').status_code, 200)
    check('group delete drops made items', GroupReport.objects.filter(group_id=g.id).count() + GroupBoard.objects.filter(group_id=g.id).count(), 0)
    check('group delete keeps source report', Report.objects.filter(pk=rb.id).exists(), True)
finally:
    User.objects.filter(username__startswith=PREFIX).delete()

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f'\n{len(rows)} checks, {len(fails)} FAIL')

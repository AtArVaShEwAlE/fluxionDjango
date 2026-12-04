"""Phase 29C tests: edit rights on shared charts, revision history, restore, stale-save warning. Real DB."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from django.conf import settings
from django.test import Client
from accounts.models import User
from charts.models import Chart
from datasets.models import Dataset
from groups.models import ChartRevision, ChartShare, Group, Membership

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


def put(c, url, data=None):
    return c.put(url, json.dumps(data if data is not None else {}), content_type='application/json')


H = {'HTTP_HOST': 'localhost'}
PW = 'Tst-pass-12345'
PREFIX = 'zz_test_e'
User.objects.filter(username__startswith=PREFIX).delete()
sa = User.objects.create_user('zz_test_ea', 'zz_ea@example.com', PW)   # chart owner + group owner
sb = User.objects.create_user('zz_test_eb', 'zz_eb@example.com', PW)   # member (editor)
sc = User.objects.create_user('zz_test_ec', 'zz_ec@example.com', PW)   # viewer
sd = User.objects.create_user('zz_test_ed', 'zz_ed@example.com', PW)   # outsider
se = User.objects.create_user('zz_test_ee', 'zz_ee@example.com', PW)   # admin (editor)

CSV = b'name,sales,cost\na,10,1\nb,20,2\nc,30,3\n'


def make_chart(owner, title, ctype='bar', cfg=None):
    os.makedirs(settings.UPLOAD_ROOT, exist_ok=True)
    fname = f'{owner.id}_zz_edit_{title.replace(" ", "_")}.csv'
    with open(os.path.join(settings.UPLOAD_ROOT, fname), 'wb') as f:
        f.write(CSV)
    ds = Dataset.objects.create(owner=owner, filename=fname, original_filename='zz_edit.csv', file_size=len(CSV),
                                rows=3, columns=3, column_names=['name', 'sales', 'cost'],
                                data_types={'name': 'object', 'sales': 'int64', 'cost': 'int64'},
                                preview_data=[{'name': 'SECRET-CELL', 'sales': 1, 'cost': 1}])
    return Chart.objects.create(owner=owner, dataset=ds, title=title, chart_type=ctype,
                                config=cfg or {'x_axis': 'name', 'y_axis': 'sales', 'y_axes': ['sales'],
                                               'color_scheme': 'default', 'chart_options': {}})


def body(**kw):
    d = {'title': 'T', 'x_axis': 'name', 'y_axes': ['sales'], 'y_axis': 'sales', 'color_scheme': 'default', 'chart_options': {}}
    d.update(kw)
    return d


try:
    anon, A, B, C, D, E = (Client(**H) for _ in range(6))
    for cl, u in ((A, sa), (B, sb), (C, sc), (D, sd), (E, se)):
        cl.force_login(u)
    g = Group.objects.create(name='ZZ edit team', owner=sa)
    for u, role in ((sa, 'owner'), (sb, 'member'), (sc, 'viewer'), (se, 'admin')):
        Membership.objects.create(group=g, user=u, role=role)

    ce = make_chart(sa, 'ZZ E edit')      # shared with edit
    cv = make_chart(sa, 'ZZ E view')      # shared with view
    cp = make_chart(sa, 'ZZ E copy')      # shared with copy
    cs = make_chart(sa, 'ZZ E scatter', 'scatter')
    cn = make_chart(sa, 'ZZ E notshared')
    cd = make_chart(sd, 'ZZ E outsider')
    for ch, perm in ((ce, 'edit'), (cv, 'view'), (cp, 'copy'), (cs, 'edit')):
        ChartShare.objects.create(chart=ch, group=g, shared_by=sa, permission=perm)
    gid = g.id
    EDIT = f'/group-chart-edit-data/{gid}/{ce.id}'
    QRY = f'/group-chart-query/{gid}/{ce.id}'
    UPD = f'/group-chart-update/{gid}/{ce.id}'
    REV = f'/group-chart-revisions/{gid}/{ce.id}'

    # ---- anonymous ----
    check('anon edit data', anon.get(EDIT).status_code, 302)
    check('anon query', post(anon, QRY, {}).status_code, 302)
    check('anon update', put(anon, UPD, body()).status_code, 302)
    check('anon revisions', anon.get(REV).status_code, 302)
    check('anon restore', post(anon, f'/group-chart-restore/{gid}/{ce.id}/1').status_code, 302)
    check('anon owner history', anon.get(f'/chart-revisions/{ce.id}').status_code, 302)

    # ---- who may load the editor ----
    r = B.get(EDIT)
    d = js(r)
    check('member loads editor', (r.status_code, d.get('success')), [(200, True)])
    check('editor payload has no raw rows', d['chart']['dataset']['preview'], [[]])
    check('editor payload leaks no cell text', 'SECRET-CELL' in r.content.decode(), False)
    check('editor payload has columns + version', (d['chart']['dataset']['column_names'], d['chart']['version']), [(['name', 'sales', 'cost'], 'r0')])
    check('admin loads editor', E.get(EDIT).status_code, 200)
    check('viewer 403', C.get(EDIT).status_code, 403)
    check('outsider 404', D.get(EDIT).status_code, 404)
    check('owner told to use My Charts', A.get(EDIT).status_code, 400)
    check('view-permission chart 403', B.get(f'/group-chart-edit-data/{gid}/{cv.id}').status_code, 403)
    check('copy-permission chart 403', B.get(f'/group-chart-edit-data/{gid}/{cp.id}').status_code, 403)
    check('chart not shared here 404', B.get(f'/group-chart-edit-data/{gid}/{cn.id}').status_code, 404)
    check('other owner chart 404', B.get(f'/group-chart-edit-data/{gid}/{cd.id}').status_code, 404)

    # ---- builder preview query ----
    q = post(B, QRY, {'x': 'name', 'series': [{'column': 'cost', 'agg': 'sum'}], 'sort': 'none'})
    check('preview query ok', (q.status_code, js(q).get('labels')), [(200, ['a', 'b', 'c'])])
    q = post(B, QRY, {'chart_type': 'table', 'config': {'x_axis': 'name', 'y_axes': ['cost']}})
    check('type is forced to the saved one (no table rows)', (q.status_code, js(q).get('labels'), 'shape' in js(q)), [(200, ['a', 'b', 'c'], False)])
    q = post(B, QRY, {'x': 'name', 'series': [{'column': 'cost'}], 'raw': True})
    check('raw rows refused on a bar chart (stays aggregated)', (q.status_code, js(q).get('labels')), [(200, ['a', 'b', 'c'])])
    check('preview unknown column 400', post(B, QRY, {'x': 'nope', 'series': [{'column': 'cost', 'agg': 'sum'}]}).status_code, 400)
    check('preview viewer 403', post(C, QRY, {'x': 'name', 'series': [{'column': 'cost'}]}).status_code, 403)
    check('preview outsider 404', post(D, QRY, {'x': 'name', 'series': [{'column': 'cost'}]}).status_code, 404)
    check('preview view-permission 403', post(B, f'/group-chart-query/{gid}/{cv.id}', {'x': 'name', 'series': [{'column': 'cost'}]}).status_code, 403)
    check('preview bad json 400', B.post(QRY, 'nope', content_type='application/json').status_code, 400)
    q = post(B, f'/group-chart-query/{gid}/{cs.id}', {'x': 'name', 'series': [{'column': 'cost'}], 'raw': True})
    check('raw allowed on scatter chart', (q.status_code, js(q).get('success')), [(200, True)])

    # ---- save by an editor ----
    before_ds = (ce.dataset_id, open(os.path.join(settings.UPLOAD_ROOT, ce.dataset.filename), 'rb').read())
    check('update: viewer 403', put(C, UPD, body()).status_code, 403)
    check('update: outsider 404', put(D, UPD, body()).status_code, 404)
    check('update: view-permission 403', put(B, f'/group-chart-update/{gid}/{cv.id}', body()).status_code, 403)
    check('update: owner via group url 400', put(A, UPD, body()).status_code, 400)
    check('update: bad column 400', put(B, UPD, body(y_axes=['nope'], y_axis='nope')).status_code, 400)
    check('update: bad json 400', B.put(UPD, 'nope', content_type='application/json').status_code, 400)
    ce.refresh_from_db()
    check('rejected saves changed nothing', (ce.title, ce.config['y_axis'], ce.revisions.count()), [('ZZ E edit', 'sales', 0)])
    u1 = put(B, UPD, body(title='  Renamed by B  ', y_axes=['cost'], y_axis='cost', chart_type='pie',
                          chart_options={'row_from': 2, 'row_to': 3}, dataset_id=cd.dataset_id))
    ce.refresh_from_db()
    check('member edits chart', (u1.status_code, js(u1).get('success'), js(u1).get('version')), [(200, True, f'r{ce.revisions.order_by("-id").first().id}')])
    check('title and columns changed', (ce.title, ce.config['y_axes'], ce.config['y_axis']), [('Renamed by B', ['cost'], 'cost')])
    check('row range saved', (ce.config['chart_options'].get('row_from'), ce.config['chart_options'].get('row_to')), [(2, 3)])
    check('chart type cannot change', ce.chart_type, 'bar')
    check('dataset cannot change', ce.dataset_id, before_ds[0])
    check('data file untouched', open(os.path.join(settings.UPLOAD_ROOT, ce.dataset.filename), 'rb').read(), before_ds[1])
    revs = list(ce.revisions.order_by('id'))
    check('history: base + edit', [r.kind for r in revs], [['base', 'edit']])
    check('history: base is the original state', (revs[0].title, revs[0].config['y_axis'], revs[0].changed_by_id), [('ZZ E edit', 'sales', sa.id)])
    check('history: edit records who', (revs[1].changed_by_id, revs[1].title), [(sb.id, 'Renamed by B')])
    check('history: summary names what changed', all(w in revs[1].summary for w in ('title', 'y_axis', 'option row_from')), True)
    p = js(B.get(EDIT))
    check('editor sees saved row range on reopen', p['chart']['config']['chart_options'].get('row_from'), 2)
    # member data still summarised
    check('viewer still sees chart via view page data', C.get(f'/group-chart-data/{gid}/{ce.id}').status_code, 200)

    # ---- stale save warning, no locking ----
    s1 = put(E, UPD, body(title='Admin wants this', base_version='r0'))
    check('stale save 409 names the editor', (s1.status_code, js(s1).get('conflict'), 'zz_test_eb' in js(s1).get('error', '')), [(409, True, True)])
    ce.refresh_from_db()
    check('stale save changed nothing', ce.title, 'Renamed by B')
    s2 = put(E, UPD, body(title='Admin forced', base_version='r0', force=True))
    check('force overwrites', (s2.status_code, Chart.objects.get(pk=ce.id).title), [(200, 'Admin forced')])
    s3 = put(E, UPD, body(title='Admin fresh', base_version=js(s2)['version']))
    check('current token saves', s3.status_code, 200)
    check('no token = no check', put(B, UPD, body(title='No token')).status_code, 200)
    check('force must be true boolean', put(B, UPD, body(title='x', base_version='r0', force='yes')).status_code, 409)

    # ---- owner path: warning + recording + version ----
    check('owner get-chart has version', js(A.get(f'/get-chart/{ce.id}'))['chart']['version'], f'r{ce.revisions.order_by("-id").first().id}')
    st = put(A, f'/update-chart/{ce.id}', body(title='Owner stale', base_version='r0'))
    check('owner stale save 409', (st.status_code, js(st).get('conflict')), [(409, True)])
    ver = js(A.get(f'/get-chart/{ce.id}'))['chart']['version']
    ok = put(A, f'/update-chart/{ce.id}', body(title='Owner fresh', base_version=ver))
    check('owner fresh save ok', ok.status_code, 200)
    last = ce.revisions.order_by('-id').first()
    check('owner edit recorded', (last.changed_by_id, last.title, last.kind), [(sa.id, 'Owner fresh', 'edit')])
    put(A, f'/update-chart/{cn.id}', body(title='Plain edit'))
    check('no edit share + no history = nothing recorded', cn.revisions.count(), 0)
    check('owner may still not edit others via owner url', put(B, f'/update-chart/{ce.id}', body()).status_code, 403)

    # ---- chart type is part of history ----
    ct = Chart.objects.create(owner=sa, dataset=cn.dataset, title='ZZ E typed', chart_type='bar',
                              config={'x_axis': 'name', 'y_axis': 'sales', 'y_axes': ['sales'], 'color_scheme': 'default', 'chart_options': {}})
    ChartShare.objects.create(chart=ct, group=g, shared_by=sa, permission='edit')
    put(A, f'/update-chart/{ct.id}', body(chart_type='line'))
    check('owner changed type, recorded', (Chart.objects.get(pk=ct.id).chart_type, 'chart type' in ct.revisions.order_by('-id').first().summary), [('line', True)])
    base_rev = ct.revisions.order_by('id').first()
    check('owner restores old type', (post(A, f'/chart-restore/{ct.id}/{base_rev.id}').status_code, Chart.objects.get(pk=ct.id).chart_type), [(200, 'bar')])

    # ---- history list + restore ----
    h = js(B.get(REV))
    check('history list (newest first, one current)', (len(h['revisions']) >= 4, [r['current'] for r in h['revisions']].count(True), h['revisions'][0]['current']), [(True, 1, True)])
    check('history shows who', {r['by'] for r in h['revisions']} >= {'zz_test_eb', 'zz_test_ee', 'zz_test_ea'}, True)
    check('history: viewer 403', C.get(REV).status_code, 403)
    check('history: outsider 404', D.get(REV).status_code, 404)
    check('owner history', js(A.get(f'/chart-revisions/{ce.id}')).get('success'), True)
    check('owner history of other chart 404', B.get(f'/chart-revisions/{ce.id}').status_code, 404)
    base = ce.revisions.order_by('id').first()
    cur = ce.revisions.order_by('-id').first()
    check('restore: viewer 403', post(C, f'/group-chart-restore/{gid}/{ce.id}/{base.id}').status_code, 403)
    check('restore: outsider 404', post(D, f'/group-chart-restore/{gid}/{ce.id}/{base.id}').status_code, 404)
    check('restore: current version 400', post(B, f'/group-chart-restore/{gid}/{ce.id}/{cur.id}').status_code, 400)
    check('restore: other chart revision 404', post(B, f'/group-chart-restore/{gid}/{ce.id}/{ct.revisions.first().id}').status_code, 404)
    check('restore: GET not allowed', B.get(f'/group-chart-restore/{gid}/{ce.id}/{base.id}').status_code, 405)
    rs = post(B, f'/group-chart-restore/{gid}/{ce.id}/{base.id}')
    ce.refresh_from_db()
    check('member restores original', (rs.status_code, ce.title, ce.config['y_axis']), [(200, 'ZZ E edit', 'sales')])
    last = ce.revisions.order_by('-id').first()
    check('restore is a new revision, nothing lost', (last.kind, last.changed_by_id, 'Restored version' in last.summary), [('restore', sb.id, True)])

    # ---- permission changes take effect at once ----
    ChartShare.objects.filter(chart=ce, group=g).update(permission='view')
    check('edit right removed -> 403', put(B, UPD, body(title='late')).status_code, 403)
    check('edit right removed -> history 403', B.get(REV).status_code, 403)
    ChartShare.objects.filter(chart=ce, group=g).update(permission='edit')
    gp = B.get(f'/group/{gid}').content.decode()
    check('group page: Edit link for editor', f'?edit={ce.id}&amp;group={gid}' in gp, True)
    check('group page: no Edit link on view chart', f'?edit={cv.id}&amp;group={gid}' in gp, False)
    check('group page: viewer has no Edit link', '?edit=' in C.get(f'/group/{gid}').content.decode(), False)
    check('group page: owner has no Edit link on own chart', '?edit=' in A.get(f'/group/{gid}').content.decode(), False)
    Membership.objects.filter(group=g, user=sc).update(role='member')
    check('promoted viewer may edit', put(C, UPD, body(title='From C')).status_code, 200)
    Membership.objects.filter(group=g, user=sc).update(role='viewer')

    # ---- keeps at most 60 tracked edits (+ the base) ----
    for i in range(65):
        put(B, UPD, body(title=f'loop {i}'))
    check('history is pruned, base kept', (ce.revisions.count() <= 61, ce.revisions.filter(kind='base').count()), [(True, 1)])

    # ---- leaving / delete ----
    check('member leaves', post(B, f'/leave-group/{gid}').status_code, 200)
    check('left member cannot edit', put(B, UPD, body()).status_code, 404)
    ce_id = ce.id
    ce.delete()
    check('chart delete drops history', ChartRevision.objects.filter(chart_id=ce_id).count(), 0)
finally:
    User.objects.filter(username__startswith=PREFIX).delete()

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f'\n{len(rows)} checks, {len(fails)} FAIL')

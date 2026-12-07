"""Phase 29F tests: unread badges, @mentions, public links for group reports/boards. Real DB."""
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
from groups import activity
from groups.models import (ChartComment, ChartShare, CommentMention, Group, GroupBoard, GroupReport, Membership)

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
PREFIX = 'zz_test_x'
User.objects.filter(username__startswith=PREFIX).delete()
sa = User.objects.create_user('zz_test_xa', 'zz_xa@example.com', PW)   # group owner
sb = User.objects.create_user('zz_test_xb', 'zz_xb@example.com', PW)   # member
sc = User.objects.create_user('zz_test_xc', 'zz_xc@example.com', PW)   # viewer
sd = User.objects.create_user('zz_test_xd', 'zz_xd@example.com', PW)   # outsider
se = User.objects.create_user('zz_test_xe', 'zz_xe@example.com', PW)   # admin
sf = User.objects.create_user('zz_test_xf', 'zz_xf@example.com', PW)   # joins late

CSV = b'name,sales,cost\na,10,1\nb,20,2\nc,30,3\n'


def make_chart(owner, title):
    os.makedirs(settings.UPLOAD_ROOT, exist_ok=True)
    fname = f'{owner.id}_zz_extra_{title.replace(" ", "_")}.csv'
    with open(os.path.join(settings.UPLOAD_ROOT, fname), 'wb') as f:
        f.write(CSV)
    ds = Dataset.objects.create(owner=owner, filename=fname, original_filename='zz_extra.csv', file_size=len(CSV),
                                rows=3, columns=3, column_names=['name', 'sales', 'cost'],
                                data_types={'name': 'object', 'sales': 'int64', 'cost': 'int64'}, preview_data=[])
    return Chart.objects.create(owner=owner, dataset=ds, title=title, chart_type='bar',
                                config={'x_axis': 'name', 'y_axis': 'sales', 'y_axes': ['sales'], 'color_scheme': 'default', 'chart_options': {}})


def unread(client, gid):
    return js(client.get(f'/group-unread/{gid}'))


try:
    anon, A, B, C, D, E, F = (Client(**H) for _ in range(7))
    for cl, u in ((A, sa), (B, sb), (C, sc), (D, sd), (E, se), (F, sf)):
        cl.force_login(u)
    g = Group.objects.create(name='ZZ extras team', owner=sa)
    for u, role in ((sa, 'owner'), (sb, 'member'), (sc, 'viewer'), (se, 'admin')):
        Membership.objects.create(group=g, user=u, role=role)
    gid = g.id
    ca = make_chart(sa, 'ZZ X chart A')
    cb = make_chart(sb, 'ZZ X chart B')
    ChartShare.objects.create(chart=ca, group=g, shared_by=sa, permission='view')
    ChartShare.objects.create(chart=cb, group=g, shared_by=sb, permission='view')
    cn = make_chart(sa, 'ZZ X notshared')

    # ---- anonymous ----
    check('anon unread', anon.get(f'/group-unread/{gid}').status_code, 302)
    check('anon activity-seen', post(anon, f'/group-activity-seen/{gid}').status_code, 302)
    check('anon chart-seen', post(anon, f'/group-chart-seen/{gid}/{ca.id}').status_code, 302)
    check('anon item-public', post(anon, f'/group-item-public/{gid}/report/1', {'enable': True}).status_code, 302)

    # ---- unread basics ----
    check('outsider unread 404', D.get(f'/group-unread/{gid}').status_code, 404)
    check('fresh member: nothing unread', (unread(C, gid)['activity'], unread(C, gid)['charts']), [(0, {})])
    check('GET not allowed on seen', C.get(f'/group-activity-seen/{gid}').status_code, 405)
    # old history does not count for a late joiner
    activity.log(g, sa, 'chart_shared', 'old news')
    ChartComment.objects.create(chart=ca, group=g, author=sa, body='old comment')
    Membership.objects.create(group=g, user=sf, role='member')
    check('nothing from before I joined counts', (unread(F, gid)['activity'], unread(F, gid)['charts']), [(0, {})])
    check('...but earlier members do see it', (unread(C, gid)['activity'], unread(C, gid)['charts'][str(ca.id)]['comments']), [(1, 1)])
    post(C, f'/group-activity-seen/{gid}')
    post(C, f'/group-chart-seen/{gid}/{ca.id}')
    check('seen clears activity + chart', (unread(C, gid)['activity'], unread(C, gid)['charts']), [(0, {})])

    # ---- new comment: others unread, author not ----
    post(B, f'/group-activity-seen/{gid}')
    post(B, f'/group-chart-seen/{gid}/{ca.id}')
    post(B, f'/group-comment-add/{gid}/{ca.id}', {'body': 'plain comment'})
    u = unread(A, gid)
    check('others see 1 new activity + 1 comment', (u['activity'], u['charts'][str(ca.id)]), [(1, {'comments': 1, 'mentions': 0})])
    check('author sees none of own', (unread(B, gid)['activity'], unread(B, gid)['charts']), [(0, {})])
    check('late joiner sees new ones', unread(F, gid)['charts'][str(ca.id)]['comments'], 1)
    post(A, f'/group-activity-seen/{gid}')
    check('activity seen does not clear comments', (unread(A, gid)['activity'], unread(A, gid)['charts'][str(ca.id)]['comments']), [(0, 1)])
    check('chart-seen: outsider 404', post(D, f'/group-chart-seen/{gid}/{ca.id}').status_code, 404)
    check('chart-seen: unshared chart 404', post(A, f'/group-chart-seen/{gid}/{cn.id}').status_code, 404)
    check('chart-seen ok', post(A, f'/group-chart-seen/{gid}/{ca.id}').status_code, 200)
    check('chart cleared for A only', (unread(A, gid)['charts'], unread(E, gid)['charts'][str(ca.id)]['comments']), [({}, 2)])
    post(B, f'/group-comment-add/{gid}/{ca.id}', {'body': 'second'})
    check('only newer comments count again', unread(A, gid)['charts'][str(ca.id)]['comments'], 1)
    ChartShare.objects.filter(chart=ca, group=g).delete()
    check('unshared chart no longer counts', str(ca.id) in unread(A, gid)['charts'], False)
    ChartShare.objects.create(chart=ca, group=g, shared_by=sa, permission='view')

    # ---- mentions ----
    ChartComment.objects.filter(group=g).delete()
    CommentMention.objects.all().delete()
    post(A, f'/group-chart-seen/{gid}/{ca.id}')
    text = '@zz_test_xa please check, cc @zz_test_xc. mail me at x@zz_test_xe.com @zz_test_xb @zz_test_xd @nobody'
    r = post(B, f'/group-comment-add/{gid}/{ca.id}', {'body': text})
    cm = ChartComment.objects.get(pk=js(r)['comment']['id'])
    who = sorted(User.objects.get(pk=m.user_id).username for m in cm.mentions.all())
    check('mentions: members only, not self, not email, not outsider', who, [['zz_test_xa', 'zz_test_xc']])
    check('mention shows as @ badge', unread(A, gid)['charts'][str(ca.id)], {'comments': 1, 'mentions': 1})
    check('viewer can be mentioned', unread(C, gid)['mentions'], 1)
    check('admin not mentioned (email text)', unread(E, gid)['mentions'], 0)
    check('mention total', unread(A, gid)['mentions'], 1)
    post(A, f'/group-chart-seen/{gid}/{ca.id}')
    check('opening thread clears mention + comment', unread(A, gid)['charts'], {})
    check('other mention untouched', unread(C, gid)['mentions'], 1)
    r = post(B, f'/group-comment-add/{gid}/{ca.id}', {'body': '@zz_test_xa @zz_test_xa again'})
    check('same name twice = one mention', CommentMention.objects.filter(comment_id=js(r)['comment']['id']).count(), 1)
    check('comment delete removes its mention', (post(B, f'/group-comment-delete/{gid}/{js(r)["comment"]["id"]}').status_code, CommentMention.objects.filter(comment_id=js(r)['comment']['id']).count()), [(200, 0)])

    # ---- groups list gets totals ----
    resp = A.get('/groups')
    check('groups page shows the unread badge', (resp.status_code, ' new</span>' in resp.content.decode()), [(200, True)])
    check('no badge when nothing is unread', ' new</span>' in D.get('/groups').content.decode(), False)

    # ---- public links ----
    rb = Report.objects.create(owner=sb, title='ZZ X B report', chart_ids=[cb.id])
    bb = Dashboard.objects.create(owner=sb, title='ZZ X B board', items=[{'chart_id': cb.id, 'size': 'm'}], slicers=['name'], slicers_public=True)
    ra = Report.objects.create(owner=sa, title='ZZ X A report', chart_ids=[ca.id])
    post(B, f'/share-item-group/report/{rb.id}', {'group_id': gid})
    post(B, f'/share-item-group/board/{bb.id}', {'group_id': gid})
    post(A, f'/share-item-group/report/{ra.id}', {'group_id': gid})
    sr = GroupReport.objects.get(group=g, report=rb)
    sbd = GroupBoard.objects.get(group=g, board=bb)
    sra = GroupReport.objects.get(group=g, report=ra)
    mr = js(post(A, f'/group-item-save/{gid}/report', {'title': 'Made X', 'chart_ids': [ca.id, cb.id]}))['id']
    mb = js(post(A, f'/group-item-save/{gid}/board', {'title': 'Made X board', 'items': [{'chart_id': ca.id}, {'chart_id': cb.id}]}))['id']
    PUB = lambda k, pk: f'/group-item-public/{gid}/{k}/{pk}'
    check('public: viewer 403', post(C, PUB('report', mr), {'enable': True}).status_code, 403)
    check('public: outsider 404', post(D, PUB('report', mr), {'enable': True}).status_code, 404)
    check('public: member on made item 403', post(B, PUB('report', mr), {'enable': True}).status_code, 403)
    check('public: admin on member shared item 403', post(E, PUB('report', sr.id), {'enable': True}).status_code, 403)
    check('public: owner on member shared item 403', post(A, PUB('report', sr.id), {'enable': True}).status_code, 403)
    check('public: bad kind 404', post(A, PUB('chart', mr), {'enable': True}).status_code, 404)
    check('public: bad json 400', A.post(PUB('report', mr), 'nope', content_type='application/json').status_code, 400)
    check('public: GET not allowed', A.get(PUB('report', mr)).status_code, 405)
    check('public: wrong group 404', post(A, f'/group-item-public/{g.id + 999}/report/{mr}', {'enable': True}).status_code, 404)
    check('nothing public by default', anon.get('/public-group/report/abc').status_code, 404)

    on = post(A, PUB('report', mr), {'enable': True})
    url = js(on)['url']
    token = url.rsplit('/', 1)[1]
    check('owner enables made report', (on.status_code, js(on)['enabled'], '/public-group/report/' in url, len(token) >= 24), [(200, True, True, True)])
    again = js(post(A, PUB('report', mr), {'enable': True}))['url']
    check('enable again keeps the same link', again, url)
    page = anon.get(f'/public-group/report/{token}')
    html = page.content.decode()
    check('anonymous opens public report', page.status_code, 200)
    check('public page: charts listed', ('ZZ X chart A' in html and 'ZZ X chart B' in html), True)
    check('public page: no usernames, group name or back link', ('zz_test_x' in html, 'ZZ extras team' in html, 'Back to group' in html, 'giLinkBtn' in html), [(False, False, False, False)])
    check('public page: noindex', 'name="robots" content="noindex"' in html, True)
    d = anon.get(f'/public-group-data/report/{token}/{ca.id}')
    check('public data ok', (d.status_code, js(d).get('success')), [(200, True)])
    check('public data: chart not in item 404', anon.get(f'/public-group-data/report/{token}/{make_chart(sd, "ZZ X other").id}').status_code, 404)
    check('public data: wrong token 404', anon.get(f'/public-group-data/report/nope/{ca.id}').status_code, 404)
    check('public data: wrong kind 404', anon.get(f'/public-group-data/board/{token}/{ca.id}').status_code, 404)
    check('public data: bad kind 404', anon.get(f'/public-group-data/chart/{token}/{ca.id}').status_code, 404)
    # members' unshare takes the chart out of the public view too
    ChartShare.objects.filter(chart=cb, group=g).delete()
    check('unshared chart leaves public view', anon.get(f'/public-group-data/report/{token}/{cb.id}').status_code, 404)
    ChartShare.objects.create(chart=cb, group=g, shared_by=sb, permission='view')
    # off / on
    off = post(A, PUB('report', mr), {'enable': False})
    check('turn off', (off.status_code, js(off)['enabled']), [(200, False)])
    check('off: page + data dead', (anon.get(f'/public-group/report/{token}').status_code, anon.get(f'/public-group-data/report/{token}/{ca.id}').status_code), [(404, 404)])
    new = js(post(E, PUB('report', mr), {'enable': True}))['url']
    check('admin may enable; link is new', (new != url, new.rsplit('/', 1)[1] != token), [(True, True)])
    check('old token stays dead', anon.get(f'/public-group/report/{token}').status_code, 404)
    post(A, PUB('report', mr), {'enable': False})

    # shared item: only the sharer
    own = js(post(B, PUB('report', sr.id), {'enable': True}))
    check('sharer enables own shared report', (own['enabled'], anon.get(own['url'].replace('http://localhost', '')).status_code), [(True, 200)])
    check('sharer-only: viewer page shows member chart', 'ZZ X chart B' in anon.get(own['url'].replace('http://localhost', '')).content.decode(), True)
    # board: public never has slicers even when owner allowed them for members
    bt = js(post(B, PUB('board', sbd.id), {'enable': True}))['url']
    bpage = anon.get(bt.replace('http://localhost', ''))
    bhtml = bpage.content.decode()
    check('public board opens', bpage.status_code, 200)
    check('public board: no slicers even if slicers_public', ('slicer_url": ""' in bhtml or "slicer_url\": \"\"" in bhtml) and '/group-board-slicers/' not in bhtml, True)
    check('public board data', anon.get(f'/public-group-data/board/{bt.rsplit("/", 1)[1]}/{cb.id}').status_code, 200)
    mbt = js(post(A, PUB('board', mb), {'enable': True}))['url']
    check('made board public ok', anon.get(mbt.replace('http://localhost', '')).status_code, 200)
    t = [f"{i['by']} {i['text']}" for i in js(A.get(f'/group-activity/{gid}'))['items']]
    check('public on/off is logged', ('zz_test_xa turned on a public link for report “Made X”' in t, 'zz_test_xa turned off the public link for report “Made X”' in t), [(True, True)])

    # links die with the item / membership
    post(A, f'/group-item-remove/{gid}/board/{mb}')
    check('item deleted: link dead', anon.get(mbt.replace('http://localhost', '')).status_code, 404)
    check('member leaves', post(B, f'/leave-group/{gid}').status_code, 200)
    check('sharer left: shared link dead', anon.get(own['url'].replace('http://localhost', '')).status_code, 404)
    check('sharer left: board link dead', anon.get(bt.replace('http://localhost', '')).status_code, 404)
    check('made item link survives a member leaving', (post(A, PUB('report', mr), {'enable': True}).status_code, GroupReport.objects.filter(pk=mr).exists()), [(200, True)])

    # unique tokens
    t1 = GroupReport.objects.get(pk=mr).public_token
    t2 = GroupReport.objects.get(pk=sra.id)
    t2.public_token = t1
    try:
        t2.save()
        dup = False
    except Exception:
        dup = True
    check('tokens are unique', dup, True)

    # cascade
    check('group delete', A.delete(f'/delete-group/{gid}').status_code, 200)
    check('group delete kills public link', anon.get(f'/public-group/report/{t1}').status_code, 404)
    check('group delete drops read states + mentions', (CommentMention.objects.filter(comment__group_id=gid).count()), 0)
finally:
    User.objects.filter(username__startswith=PREFIX).delete()

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f'\n{len(rows)} checks, {len(fails)} FAIL')
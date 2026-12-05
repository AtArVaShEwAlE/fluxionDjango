"""Phase 29D tests: chart comments, group activity feed, presence. Real DB."""
import json, os, sys
from datetime import timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from django.conf import settings
from django.test import Client
from django.utils import timezone
from accounts.models import User
from charts.models import Chart, Dashboard, Report
from datasets.models import Dataset
from groups import activity
from groups.models import (ChartComment, ChartShare, Group, GroupActivity, GroupInvite, GroupPresence, Membership)
from groups.views import _join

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
PREFIX = 'zz_test_l'
User.objects.filter(username__startswith=PREFIX).delete()
sa = User.objects.create_user('zz_test_la', 'zz_la@example.com', PW)   # group owner, chart owner
sb = User.objects.create_user('zz_test_lb', 'zz_lb@example.com', PW)   # member
sc = User.objects.create_user('zz_test_lc', 'zz_lc@example.com', PW)   # viewer
sd = User.objects.create_user('zz_test_ld', 'zz_ld@example.com', PW)   # outsider
se = User.objects.create_user('zz_test_le', 'zz_le@example.com', PW)   # admin
sf = User.objects.create_user('zz_test_lf', 'zz_lf@example.com', PW)   # joins later

CSV = b'name,sales,cost\na,10,1\nb,20,2\nc,30,3\n'


def make_chart(owner, title):
    os.makedirs(settings.UPLOAD_ROOT, exist_ok=True)
    fname = f'{owner.id}_zz_live_{title.replace(" ", "_")}.csv'
    with open(os.path.join(settings.UPLOAD_ROOT, fname), 'wb') as f:
        f.write(CSV)
    ds = Dataset.objects.create(owner=owner, filename=fname, original_filename='zz_live.csv', file_size=len(CSV),
                                rows=3, columns=3, column_names=['name', 'sales', 'cost'],
                                data_types={'name': 'object', 'sales': 'int64', 'cost': 'int64'}, preview_data=[])
    return Chart.objects.create(owner=owner, dataset=ds, title=title, chart_type='bar',
                                config={'x_axis': 'name', 'y_axis': 'sales', 'y_axes': ['sales'], 'color_scheme': 'default', 'chart_options': {}})


def feed(client, gid, **q):
    r = client.get(f'/group-activity/{gid}', q)
    return r, js(r)


def texts(client, gid):
    return [f"{i['by']} {i['text']}" for i in feed(client, gid)[1].get('items', [])]


try:
    anon, A, B, C, D, E, F = (Client(**H) for _ in range(7))
    for cl, u in ((A, sa), (B, sb), (C, sc), (D, sd), (E, se), (F, sf)):
        cl.force_login(u)
    g = Group.objects.create(name='ZZ live team', owner=sa)
    for u, role in ((sa, 'owner'), (sb, 'member'), (sc, 'viewer'), (se, 'admin')):
        Membership.objects.create(group=g, user=u, role=role)
    g2 = Group.objects.create(name='ZZ live other', owner=sa)
    for u, role in ((sa, 'owner'), (sb, 'member')):
        Membership.objects.create(group=g2, user=u, role=role)
    gid = g.id
    ca = make_chart(sa, 'ZZ L chart A')
    cn = make_chart(sa, 'ZZ L notshared')
    cd = make_chart(sd, 'ZZ L outsider')
    ChartShare.objects.create(chart=ca, group=g, shared_by=sa, permission='edit')
    ChartShare.objects.create(chart=ca, group=g2, shared_by=sa, permission='view')
    CM = f'/group-comments/{gid}/{ca.id}'
    ADD = f'/group-comment-add/{gid}/{ca.id}'

    # ---- anonymous ----
    for url in (CM, f'/group-activity/{gid}'):
        check(f'anon GET {url.split("/")[1]}', anon.get(url).status_code, 302)
    for url in (ADD, f'/group-comment-delete/{gid}/1', f'/group-presence/{gid}'):
        check(f'anon POST {url.split("/")[1]}', post(anon, url, {}).status_code, 302)

    # ---- comments: who may read / write ----
    check('member reads empty thread', (B.get(CM).status_code, js(B.get(CM)).get('comments'), js(B.get(CM)).get('can_post')), [(200, [], True)])
    check('viewer reads, cannot post flag', js(C.get(CM)).get('can_post'), False)
    check('outsider read 404', D.get(CM).status_code, 404)
    check('chart not shared here 404', B.get(f'/group-comments/{gid}/{cn.id}').status_code, 404)
    check('other owner chart 404', B.get(f'/group-comments/{gid}/{cd.id}').status_code, 404)
    check('post: viewer 403', post(C, ADD, {'body': 'hi'}).status_code, 403)
    check('post: outsider 404', post(D, ADD, {'body': 'hi'}).status_code, 404)
    check('post: chart not shared 404', post(B, f'/group-comment-add/{gid}/{cn.id}', {'body': 'hi'}).status_code, 404)
    check('post: empty 400', post(B, ADD, {'body': '   '}).status_code, 400)
    check('post: not a string 400', post(B, ADD, {'body': 123}).status_code, 400)
    check('post: too long 400', post(B, ADD, {'body': 'x' * 2001}).status_code, 400)
    check('post: bad json 400', B.post(ADD, 'nope', content_type='application/json').status_code, 400)
    check('post: GET not allowed', B.get(ADD).status_code, 405)
    r1 = post(B, ADD, {'body': '  <b>hello</b> team  '})
    check('member comments', (r1.status_code, js(r1)['comment']['body'], js(r1)['comment']['by'], js(r1)['comment']['mine']), [(200, '<b>hello</b> team', 'zz_test_lb', True)])
    r2 = post(E, ADD, {'body': 'admin here'})
    r3 = post(A, ADD, {'body': 'owner here'})
    check('thread in order', [c['body'] for c in js(C.get(CM))['comments']], [['<b>hello</b> team', 'admin here', 'owner here']])
    first = js(r1)['comment']['id']
    check('after= returns only newer', [c['body'] for c in js(C.get(CM + f'?after={js(r2)["comment"]["id"]}'))['comments']], [['owner here']])
    check('after= junk is ignored', js(C.get(CM + '?after=abc')).get('success'), True)
    check('viewer sees no delete rights on others', [c['can_delete'] for c in js(C.get(CM))['comments']], [[False, False, False]])
    check('author may delete own, admin may delete any', ([c['can_delete'] for c in js(B.get(CM))['comments']], [c['can_delete'] for c in js(E.get(CM))['comments']]), [([True, False, False], [True, True, True])])
    # same chart, other group = own thread
    post(A, f'/group-comment-add/{g2.id}/{ca.id}', {'body': 'g2 only'})
    check('threads are per group', ([c['body'] for c in js(B.get(f'/group-comments/{g2.id}/{ca.id}'))['comments']], len(js(B.get(CM))['comments'])), [(['g2 only'], 3)])
    check('member of g2 only cannot read g', D.get(f'/group-comments/{g2.id}/{ca.id}').status_code, 404)

    # ---- delete ----
    check('delete: viewer 403', post(C, f'/group-comment-delete/{gid}/{first}').status_code, 403)
    check('delete: other member 403', post(Client(**H), f'/group-comment-delete/{gid}/{first}').status_code, 302)
    check('delete: outsider 404', post(D, f'/group-comment-delete/{gid}/{first}').status_code, 404)
    check('delete: wrong group 404', post(B, f'/group-comment-delete/{g2.id}/{first}').status_code, 404)
    check('delete: missing 404', post(B, f'/group-comment-delete/{gid}/999999').status_code, 404)
    cid2 = js(r2)['comment']['id']
    check('delete: member cannot delete admin comment', post(B, f'/group-comment-delete/{gid}/{cid2}').status_code, 403)
    check('delete: own', post(B, f'/group-comment-delete/{gid}/{first}').status_code, 200)
    check('delete: owner deletes any', post(A, f'/group-comment-delete/{gid}/{cid2}').status_code, 200)
    check('thread after deletes', [c['body'] for c in js(C.get(CM))['comments']], [['owner here']])

    # ---- comment rate limit ----
    ChartComment.objects.filter(author=sb).delete()
    codes = [post(B, ADD, {'body': f'spam {i}'}).status_code for i in range(12)]
    check('rate limit: 10 ok then 429', (codes[:10].count(200), codes[10:]), [(10, [429, 429])])
    ChartComment.objects.filter(author=sb).delete()
    ChartComment.objects.create(chart=ca, group=g, author=sb, body='old', )
    ChartComment.objects.filter(author=sb).update(created_at=timezone.now() - timedelta(minutes=5))
    check('old comments do not count', post(B, ADD, {'body': 'again'}).status_code, 200)

    # ---- activity feed ----
    GroupActivity.objects.filter(group=g).delete()
    ChartShare.objects.filter(chart=ca, group=g).delete()
    check('share chart (logged)', post(A, f'/share-chart-group/{ca.id}', {'group_id': gid, 'permission': 'edit'}).status_code, 200)
    post(A, f'/share-chart-group/{ca.id}', {'group_id': gid, 'permission': 'edit'})   # re-share = no second line
    check('re-share not logged twice', sum('shared chart' in t for t in texts(C, gid)), 1)
    post(B, f'/group-comment-add/{gid}/{ca.id}', {'body': 'for the feed'})
    upd = {'title': 'Renamed L', 'x_axis': 'name', 'y_axes': ['cost'], 'y_axis': 'cost', 'color_scheme': 'default', 'chart_options': {}}
    check('member edits (logged)', B.put(f'/group-chart-update/{gid}/{ca.id}', json.dumps(upd), content_type='application/json').status_code, 200)
    base = ca.revisions.order_by('id').first()
    check('member restores (logged)', post(B, f'/group-chart-restore/{gid}/{ca.id}/{base.id}').status_code, 200)
    cc = make_chart(sa, 'ZZ L copyable')
    ChartShare.objects.create(chart=cc, group=g, shared_by=sa, permission='copy')
    check('copy ok', post(B, f'/group-chart-copy/{gid}/{cc.id}').status_code, 200)
    rep = Report.objects.create(owner=sb, title='ZZ L report', chart_ids=[ca.id])
    brd = Dashboard.objects.create(owner=sb, title='ZZ L board', items=[{'chart_id': ca.id, 'size': 'm'}])
    post(B, f'/share-item-group/report/{rep.id}', {'group_id': gid})
    post(B, f'/share-item-group/board/{brd.id}', {'group_id': gid})
    mk = post(A, f'/group-item-save/{gid}/report', {'title': 'Made L', 'chart_ids': [ca.id]})
    post(A, f'/group-item-save/{gid}/board', {'title': 'Made board L', 'items': [{'chart_id': ca.id}]})
    post(A, f'/group-item-remove/{gid}/report/{js(mk)["id"]}')
    inv = GroupInvite.objects.create(group=g, role='member', created_by=sa, max_uses=5)
    _join(inv.id, sf)
    post(A, f'/group-member-role/{gid}/{sf.id}', {'role': 'viewer'})
    post(E, f'/group-member-remove/{gid}/{sf.id}')
    post(B, f'/unshare-chart-group/{ca.id}', {'group_id': gid})   # not his chart: no log
    post(A, f'/unshare-chart-group/{ca.id}', {'group_id': gid})
    post(A, f'/share-chart-group/{ca.id}', {'group_id': gid})
    sh = ChartShare.objects.get(chart=ca, group=g)
    post(A, f'/group-share-remove/{gid}/{sh.id}')
    check('member leaves', post(B, f'/leave-group/{gid}').status_code, 200)
    t = texts(A, gid)
    want = ['zz_test_la shared chart “ZZ L chart A”', 'zz_test_lb commented on chart “ZZ L chart A”',
            'zz_test_lb edited chart “Renamed L” (title, y_axes, y_axis)', 'zz_test_lb restored an older version of chart “ZZ L chart A”',
            'zz_test_lb shared report “ZZ L report”', 'zz_test_lb shared board “ZZ L board”',
            'zz_test_la made report “Made L”', 'zz_test_la made board “Made board L”',
            'zz_test_la removed report “Made L”', 'zz_test_lf joined the group',
            'zz_test_la made zz_test_lf a viewer', 'zz_test_le removed zz_test_lf from the group',
            'zz_test_la stopped sharing chart “ZZ L chart A”', 'zz_test_lb left the group']
    for w in want:
        check(f'feed has: {w[:60]}', w in t, True)
    check('copy logged', 'zz_test_lb made a copy of chart “ZZ L copyable”' in t, True)
    check('non-owner unshare not logged twice', sum('stopped sharing' in x for x in t), 2)
    check('feed newest first', t[0], 'zz_test_lb left the group')
    check('feed: outsider 404', feed(D, gid)[0].status_code, 404)
    check('feed: other group sees none of it', [x for x in texts(A, g2.id) if 'shared report' in x or 'left the group' in x or 'edited' in x], [[]])
    Membership.objects.create(group=g, user=sc, role='viewer') if not Membership.objects.filter(group=g, user=sc).exists() else None
    check('feed: viewer reads', feed(C, gid)[0].status_code, 200)

    # ---- feed paging + prune + never raises ----
    GroupActivity.objects.filter(group=g).delete()
    for i in range(35):
        activity.log(g, sa, 'member_joined', extra=str(i))
    r, d = feed(A, gid)
    check('page 1 has 30 + has_more', (len(d['items']), d['has_more']), [(30, True)])
    r, d2 = feed(A, gid, before=d['items'][-1]['id'])
    check('page 2 has the rest', (len(d2['items']), d2['has_more']), [(5, False)])
    check('pages do not overlap', len({i['id'] for i in d['items']} & {i['id'] for i in d2['items']}), 0)
    check('before= junk ignored', feed(A, gid, before='x')[0].status_code, 200)
    try:
        activity.log(99999999, None, 'chart_shared', 'x')
        raised = False
    except Exception:
        raised = True
    check('log never raises', raised, False)
    for i in range(activity.KEEP + 101):
        GroupActivity.objects.create(group=g, actor=sa, verb='member_joined')
    activity.log(g, sa, 'member_left')
    check('feed is pruned to ~500', GroupActivity.objects.filter(group=g).count() <= activity.KEEP + 1, True)
    check('unknown verb renders as is', activity.render(GroupActivity(id=1, group=g, verb='mystery', created_at=timezone.now()))['text'], 'mystery')

    # ---- presence ----
    P = f'/group-presence/{gid}'
    Membership.objects.get_or_create(group=g, user=sb, defaults={'role': 'member'})
    ChartShare.objects.get_or_create(chart=ca, group=g, defaults={'shared_by': sa, 'permission': 'view'})
    check('presence: outsider 404', post(D, P, {}).status_code, 404)
    check('presence: bad json 400', B.post(P, 'nope', content_type='application/json').status_code, 400)
    check('presence: GET not allowed', B.get(P).status_code, 405)
    v = js(post(B, P, {'chart_id': ca.id}))['viewers']
    check('presence: self online with chart', [(x['username'], x['you'], x['chart_id']) for x in v], [[('zz_test_lb', True, ca.id)]])
    v = js(post(C, P, {}))['viewers']
    check('presence: viewer sees member too', [(x['username'], x['you']) for x in v], [[('zz_test_lb', False), ('zz_test_lc', True)]])
    v = js(post(A, P, {'chart_id': cn.id}))['viewers']
    check('presence: unshared chart is not a place', [x['chart_id'] for x in v if x['username'] == 'zz_test_la'], [[None]])
    v = js(post(A, P, {'chart_id': 'abc'}))['viewers']
    check('presence: junk chart id ignored', [x['chart_id'] for x in v if x['username'] == 'zz_test_la'], [[None]])
    GroupPresence.objects.filter(group=g, user=sb).update(last_seen=timezone.now() - timedelta(seconds=120))
    v = js(post(C, P, {}))['viewers']
    check('presence: stale heartbeat = offline', 'zz_test_lb' in [x['username'] for x in v], False)
    check('presence: one row per user', GroupPresence.objects.filter(group=g, user=sc).count(), 1)
    v = js(post(C, P, {'leave': True}))['viewers']
    check('presence: leave removes me', 'zz_test_lc' in [x['username'] for x in v], False)
    check('presence: other group untouched', GroupPresence.objects.filter(group=g2).count(), 0)

    # ---- cascade + former members ----
    c9 = ChartComment.objects.create(chart=ca, group=g, author=sb, body='ghost')
    activity.log(g, sb, 'member_left')
    User.objects.filter(pk=sb.pk).delete()
    c9.refresh_from_db()
    check('deleted user: comment stays, author blank', c9.author_id, None)
    check('deleted user: feed says former member', 'a former member left the group' in texts(A, gid), True)
    check('deleted user: thread shows former member', 'a former member' in [c['by'] for c in js(A.get(CM))['comments']], True)
    check('group delete', A.delete(f'/delete-group/{gid}').status_code, 200)
    check('group delete drops comments/feed/presence', (ChartComment.objects.filter(group_id=gid).count(), GroupActivity.objects.filter(group_id=gid).count(), GroupPresence.objects.filter(group_id=gid).count()), [(0, 0, 0)])
    check('other group thread survives', ChartComment.objects.filter(group_id=g2.id).count(), 1)
finally:
    User.objects.filter(username__startswith=PREFIX).delete()

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f'\n{len(rows)} checks, {len(fails)} FAIL')

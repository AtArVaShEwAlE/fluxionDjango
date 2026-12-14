"""Phase 31D tests: sharing a live board to a group + the watch page. Real DB, test users zz_test_ls* removed at the end."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from django.conf import settings
from django.test import Client
from accounts.models import User
from groups import live_boards
from groups.models import Group, GroupLiveBoard, Membership
from streaming.models import LiveCanvas, LivePanel, LiveSource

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


STUB = getattr(settings, 'SBX', False)          # the stub project used while developing has no real group pages
H = {'HTTP_HOST': 'localhost'}
SECRET = 'https://secret.example.com/api?key=TOPSECRET123'
User.objects.filter(username__startswith='zz_test_ls').delete()
U = {n: User.objects.create_user(f'zz_test_ls{n}', f'zz_ls{n}@example.com', 'Tst-pass-12345') for n in 'abcdef'}
try:
    C = {}
    for n in U:
        C[n] = Client(**H)
        C[n].force_login(U[n])
    anon = Client(**H)

    g1 = Group.objects.create(name='ZZ live share', owner=U['a'])
    g2 = Group.objects.create(name='ZZ live share 2', owner=U['a'])
    for g in (g1, g2):
        Membership.objects.create(group=g, user=U['a'], role='owner')
    for n, role in (('b', 'member'), ('c', 'viewer'), ('e', 'admin'), ('f', 'member')):
        Membership.objects.create(group=g1, user=U[n], role=role)

    src = LiveSource.objects.create(owner=U['a'], name='Coin', kind='api', url=SECRET, poll_seconds=3,
                                    value_fields=[{'name': 'price', 'path': 'data.amount'}])
    canvas = LiveCanvas.objects.create(owner=U['a'], title='My <b>board</b>')
    for i, kind in enumerate(('line', 'gauge')):
        LivePanel.objects.create(canvas=canvas, source=src, field='price', chart_type=kind, position=i)
    src_f = LiveSource.objects.create(owner=U['f'], name='Sim', kind='sim', poll_seconds=3, value_fields=[{'name': 'value', 'path': 'value'}])
    canvas_f = LiveCanvas.objects.create(owner=U['f'], title='F board')
    LivePanel.objects.create(canvas=canvas_f, source=src_f, field='value', chart_type='bar')

    OPT = lambda cid: f'/live-board-group-shares/{cid}'
    SH = lambda cid: f'/share-live-board-group/{cid}'
    UN = lambda cid: f'/unshare-live-board-group/{cid}'

    # ---- anonymous ----
    check('anon options', anon.get(OPT(canvas.id)).status_code, 302)
    check('anon share', post(anon, SH(canvas.id), {'group_id': g1.id}).status_code, 302)
    check('anon unshare', post(anon, UN(canvas.id), {'group_id': g1.id}).status_code, 302)
    check('anon page', anon.get(f'/group/{g1.id}/live/1').status_code, 302)
    check('anon remove', post(anon, f'/group-live-remove/{g1.id}/1').status_code, 302)

    # ---- methods ----
    check('POST on options 405', post(C['a'], OPT(canvas.id)).status_code, 405)
    check('GET on share 405', C['a'].get(SH(canvas.id)).status_code, 405)
    check('GET on unshare 405', C['a'].get(UN(canvas.id)).status_code, 405)
    check('GET on remove 405', C['a'].get(f'/group-live-remove/{g1.id}/1').status_code, 405)

    # ---- options ----
    r = C['a'].get(OPT(canvas.id))
    check('options: my groups with flags', sorted((g['name'], g['can_share'], g['shared']) for g in js(r).get('groups', [])),
          [[('ZZ live share', True, False), ('ZZ live share 2', True, False)]])
    check("other user's canvas 404", C['b'].get(OPT(canvas.id)).status_code, 404)
    check('unknown canvas 404', C['a'].get(OPT(999999999)).status_code, 404)
    cvv = LiveCanvas.objects.create(owner=U['c'], title='viewer own')
    check('viewer sees group but cannot share', [(g['name'], g['can_share']) for g in js(C['c'].get(OPT(cvv.id))).get('groups', [])], [[('ZZ live share', False)]])

    # ---- share ----
    check('share: bad json', C['a'].post(SH(canvas.id), 'nope', content_type='application/json').status_code, 400)
    check('share: json list', C['a'].post(SH(canvas.id), '[1]', content_type='application/json').status_code, 400)
    check('share: no group', post(C['a'], SH(canvas.id), {}).status_code, 400)
    check('share: group id as text', post(C['a'], SH(canvas.id), {'group_id': 'x'}).status_code, 400)
    check("share: other user's canvas 404", post(C['b'], SH(canvas.id), {'group_id': g1.id}).status_code, 404)
    check('share: not my group 404', post(C['a'], SH(canvas.id), {'group_id': 999999999}).status_code, 404)
    check('share: outsider into group 404', post(C['d'], SH(canvas_f.id), {'group_id': g1.id}).status_code, 404)
    cv = LiveCanvas.objects.create(owner=U['c'], title='viewer board')
    check('share: viewer refused 403', post(C['c'], SH(cv.id), {'group_id': g1.id}).status_code, 403)
    check('nothing created by refusals', GroupLiveBoard.objects.filter(group__in=[g1, g2]).count(), 0)
    r = post(C['a'], SH(canvas.id), {'group_id': g1.id})
    check('share ok', (r.status_code, js(r).get('created')), [(200, True)])
    r = post(C['a'], SH(canvas.id), {'group_id': g1.id})
    check('share twice = no duplicate', (r.status_code, js(r).get('created'), GroupLiveBoard.objects.filter(group=g1, canvas=canvas).count()), [(200, False, 1)])
    check('member f shares own board', post(C['f'], SH(canvas_f.id), {'group_id': g1.id}).status_code, 200)
    item = GroupLiveBoard.objects.get(group=g1, canvas=canvas)
    item_f = GroupLiveBoard.objects.get(group=g1, canvas=canvas_f)
    check('creator recorded', (item.created_by_id, item_f.created_by_id), [(U['a'].id, U['f'].id)])
    check('options now show shared', sorted((g['name'], g['shared']) for g in js(C['a'].get(OPT(canvas.id))).get('groups', [])),
          [[('ZZ live share', True), ('ZZ live share 2', False)]])

    # ---- watch page ----
    page = f'/group/{g1.id}/live/{item.id}'
    for who in 'abcef':
        check(f'page opens for {who} ({"viewer" if who == "c" else "member"})', C[who].get(page).status_code, 200)
    check('page: outsider 404', C['d'].get(page).status_code, 404)
    check('page: unknown item 404', C['b'].get(f'/group/{g1.id}/live/999999999').status_code, 404)
    check('page: item of another group 404', C['a'].get(f'/group/{g2.id}/live/{item.id}').status_code, 404)
    check('page: unknown group 404', C['a'].get(f'/group/999999999/live/{item.id}').status_code, 404)
    body = C['b'].get(page).content.decode()
    check('page: board data present', ('id="glbData"' in body, '"panels"' in body), [(True, True)])
    check('page: source URL and key never sent', ('secret.example.com' in body, 'TOPSECRET123' in body), [(False, False)])
    check('page: source name is shown', 'Coin' in body, True)
    check('page: title is escaped, not markup', ('<b>board</b>' in body, 'My &lt;b&gt;board&lt;/b&gt;' in body or 'My \\u003Cb\\u003Eboard\\u003C/b\\u003E' in body), [(False, True)])
    check('page: loads viewer + export scripts', all(n in body for n in ('group_live_board.js', 'live_board_export.js', 'live_charts.js')), True)

    # ---- group page tab (real project only) ----
    if not STUB:
        gp = C['b'].get(f'/group/{g1.id}').content.decode()
        check('group page: Live boards tab + row', ('data-tab="liveboards"' in gp, 'Watch live' in gp), [(True, True)])
        check('group page: outsider 404', C['d'].get(f'/group/{g1.id}').status_code, 404)
    rows_a = live_boards.group_list(g1, U['b'], 'member')
    check('group_list rows', sorted((r['title'], r['count'], r['by'], r['can_remove']) for r in rows_a),
          [[('F board', 1, 'zz_test_lsf', False), ('My <b>board</b>', 2, 'zz_test_lsa', False)]])
    check('group_list: creator + admin can remove', (
        [r['can_remove'] for r in live_boards.group_list(g1, U['f'], 'member') if r['title'] == 'F board'],
        all(r['can_remove'] for r in live_boards.group_list(g1, U['e'], 'admin'))), [([True], True)])

    # ---- remove ----
    RM = lambda gid, iid: f'/group-live-remove/{gid}/{iid}'
    check('remove: outsider 404', post(C['d'], RM(g1.id, item.id)).status_code, 404)
    check('remove: other member 403', post(C['b'], RM(g1.id, item.id)).status_code, 403)
    check('remove: viewer 403', post(C['c'], RM(g1.id, item.id)).status_code, 403)
    check('remove: unknown 404', post(C['a'], RM(g1.id, 999999999)).status_code, 404)
    check('remove: wrong group 404', post(C['a'], RM(g2.id, item.id)).status_code, 404)
    check('remove refusals kept both', GroupLiveBoard.objects.filter(group=g1).count(), 2)
    check('remove: admin removes anyone', post(C['e'], RM(g1.id, item_f.id)).status_code, 200)
    check('remove: creator removes own', post(C['a'], RM(g1.id, item.id)).status_code, 200)
    check('both gone, canvases untouched', (GroupLiveBoard.objects.filter(group=g1).count(), LiveCanvas.objects.filter(pk__in=[canvas.id, canvas_f.id]).count()), [(0, 2)])
    check('page after remove 404', C['b'].get(page).status_code, 404)

    # ---- unshare by the canvas owner ----
    post(C['a'], SH(canvas.id), {'group_id': g1.id})
    check('unshare: other user 404', post(C['b'], UN(canvas.id), {'group_id': g1.id}).status_code, 404)
    check('unshare: not shared there 404', post(C['a'], UN(canvas.id), {'group_id': g2.id}).status_code, 404)
    check('unshare: no group id 404', post(C['a'], UN(canvas.id), {}).status_code, 404)
    check('unshare ok', post(C['a'], UN(canvas.id), {'group_id': g1.id}).status_code, 200)
    check('unshare removed it', GroupLiveBoard.objects.filter(canvas=canvas).count(), 0)

    # ---- leaving / removal / deletes ----
    post(C['f'], SH(canvas_f.id), {'group_id': g1.id})
    post(C['a'], SH(canvas.id), {'group_id': g1.id})
    live_boards.drop_shares(g1.id, U['f'].id)
    check('drop_shares removes only that member\'s boards', (GroupLiveBoard.objects.filter(canvas=canvas_f).count(), GroupLiveBoard.objects.filter(canvas=canvas).count()), [(0, 1)])
    if not STUB:
        post(C['f'], SH(canvas_f.id), {'group_id': g1.id})
        check('member leaves group', post(C['f'], f'/leave-group/{g1.id}').status_code, 200)
        check('leaving removes their shared live boards', GroupLiveBoard.objects.filter(canvas=canvas_f).count(), 0)
        Membership.objects.create(group=g1, user=U['f'], role='member')
        post(C['f'], SH(canvas_f.id), {'group_id': g1.id})
        check('owner removes member', C['a'].delete(f'/group-member-remove/{g1.id}/{U["f"].id}').status_code, 200)
        check('removal removes their shared live boards', GroupLiveBoard.objects.filter(canvas=canvas_f).count(), 0)
    check('canvas delete removes shares', (LiveCanvas.objects.filter(pk=canvas.id).delete()[0] > 0, GroupLiveBoard.objects.filter(group=g1).count()), [(True, 0)])
finally:
    User.objects.filter(username__startswith='zz_test_ls').delete()

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f"\n{len(rows)} checks, {len(fails)} FAIL")

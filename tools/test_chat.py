"""Phase 30 tests: group chat. Real DB, test users zz_test_ch* are removed at the end."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from datetime import timedelta
from django.test import Client
from django.utils import timezone
from accounts.models import User
from groups.models import Group, GroupMessage, GroupReadState, Membership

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
NAMES = ['a', 'b', 'c', 'd', 'e', 'f', 'g']   # owner, member, viewer, admin, outsider, spare member, rate-limit member
User.objects.filter(username__startswith='zz_test_ch').delete()
U = {n: User.objects.create_user(f'zz_test_ch{n}', f'zz_ch{n}@example.com', PW) for n in NAMES}

try:
    anon = Client(**H)
    C = {}
    for n in NAMES:
        C[n] = Client(**H)
        C[n].force_login(U[n])

    gid = js(post(C['a'], '/create-group', {'name': 'ZZ chat'})).get('group_id')
    other = js(post(C['a'], '/create-group', {'name': 'ZZ chat other'})).get('group_id')
    for n, role in (('b', 'member'), ('c', 'viewer'), ('d', 'admin'), ('f', 'member'), ('g', 'member')):
        Membership.objects.create(group_id=gid, user=U[n], role=role)
    L = f'/group-messages/{gid}'
    S = f'/group-message-send/{gid}'

    # ---- anonymous + outsider ----
    check('anon list', anon.get(L).status_code, 302)
    check('anon send', post(anon, S, {'body': 'x'}).status_code, 302)
    check('outsider list', C['e'].get(L).status_code, 404)
    check('outsider send', post(C['e'], S, {'body': 'x'}).status_code, 404)
    check('outsider seen', post(C['e'], f'/group-chat-seen/{gid}').status_code, 404)
    check('no message created by outsider', GroupMessage.objects.filter(group_id=gid).count(), 0)

    # ---- methods ----
    check('GET on send is 405', C['b'].get(S).status_code, 405)
    check('POST on list is 405', post(C['b'], L).status_code, 405)

    # ---- empty chat ----
    r = C['b'].get(L)
    check('empty list ok', (r.status_code, js(r).get('messages'), js(r).get('has_more')), [(200, [], False)])
    check('member can_post', js(r).get('can_post'), True)

    # ---- sending: validation ----
    check('empty body', post(C['b'], S, {'body': ''}).status_code, 400)
    check('spaces only', post(C['b'], S, {'body': '   \n '}).status_code, 400)
    check('missing body', post(C['b'], S, {}).status_code, 400)
    check('body not a string', post(C['b'], S, {'body': 5}).status_code, 400)
    check('invalid json', C['b'].post(S, 'nope', content_type='application/json').status_code, 400)
    check('json list', C['b'].post(S, '[1]', content_type='application/json').status_code, 400)
    check('2001 chars refused', post(C['b'], S, {'body': 'x' * 2001}).status_code, 400)
    check('nothing saved yet', GroupMessage.objects.filter(group_id=gid).count(), 0)
    check('2000 chars ok', post(C['f'], S, {'body': 'x' * 2000}).status_code, 200)
    GroupMessage.objects.filter(group_id=gid).delete()

    # ---- sending: roles ----
    check('viewer cannot send', post(C['c'], S, {'body': 'hi'}).status_code, 403)
    check('viewer list ok', C['c'].get(L).status_code, 200)
    check('viewer can_post false', js(C['c'].get(L)).get('can_post'), False)
    r = post(C['b'], S, {'body': '  hello <script>alert(1)</script>  '})
    check('member send ok', r.status_code, 200)
    m1 = js(r).get('message', {})
    check('body trimmed, markup kept as text', m1.get('body'), 'hello <script>alert(1)</script>')
    check('sender sees mine', m1.get('mine'), True)
    check('sender can delete', m1.get('can_delete'), True)
    check('author name', m1.get('by'), 'zz_test_chb')
    check('admin send ok', post(C['d'], S, {'body': 'from admin'}).status_code, 200)
    check('owner send ok', post(C['a'], S, {'body': 'from owner'}).status_code, 200)
    check('3 messages stored', GroupMessage.objects.filter(group_id=gid).count(), 3)

    # ---- listing ----
    r = C['a'].get(L)
    ms = js(r).get('messages', [])
    check('list order ascending', [m['body'] for m in ms], [['hello <script>alert(1)</script>', 'from admin', 'from owner']])
    check('owner: mine flag only on own', [m['mine'] for m in ms], [[False, False, True]])
    check('owner can delete all', [m['can_delete'] for m in ms], [[True, True, True]])
    ms_b = js(C['b'].get(L)).get('messages', [])
    check('member can delete only own', [m['can_delete'] for m in ms_b], [[True, False, False]])
    check('viewer can delete none', [m['can_delete'] for m in js(C['c'].get(L)).get('messages', [])], [[False, False, False]])
    first_id = ms[0]['id']
    r = C['a'].get(L + f'?after={first_id}')
    check('after = newer only', [m['body'] for m in js(r).get('messages', [])], [['from admin', 'from owner']])
    check('after last = empty', js(C['a'].get(L + f'?after={ms[-1]["id"]}')).get('messages'), [[]])
    check('after bad value ignored', C['a'].get(L + '?after=abc').status_code, 200)
    check('other group has no messages', js(C['a'].get(f'/group-messages/{other}')).get('messages'), [[]])

    # ---- paging ----
    GroupMessage.objects.filter(group_id=gid).delete()
    GroupMessage.objects.bulk_create([GroupMessage(group_id=gid, author=U['a'], body=f'm{i}') for i in range(55)])
    GroupMessage.objects.filter(group_id=gid).update(created_at=timezone.now() - timedelta(hours=2))
    r = C['b'].get(L)
    ms = js(r).get('messages', [])
    check('first page is 50', len(ms), 50)
    check('first page is the newest 50', (ms[0]['body'], ms[-1]['body']), [('m5', 'm54')])
    check('has_more true', js(r).get('has_more'), True)
    r = C['b'].get(L + f'?before={ms[0]["id"]}')
    older = js(r).get('messages', [])
    check('older page = remaining 5', [m['body'] for m in older], [['m0', 'm1', 'm2', 'm3', 'm4']])
    check('older page has_more false', js(r).get('has_more'), False)
    GroupMessage.objects.filter(group_id=gid).delete()

    # ---- delete rules ----
    mb = js(post(C['b'], S, {'body': 'b says'})).get('message', {})
    mf = js(post(C['f'], S, {'body': 'f says'})).get('message', {})
    md = js(post(C['d'], S, {'body': 'd says'})).get('message', {})
    D = lambda n, mid, g=gid: post(C[n], f'/group-chat-delete/{g}/{mid}')
    check('anon delete', post(anon, f'/group-chat-delete/{gid}/{mb["id"]}').status_code, 302)
    check('outsider delete', D('e', mb['id']).status_code, 404)
    check('viewer cannot delete others', D('c', mb['id']).status_code, 403)
    check('member cannot delete others', D('f', mb['id']).status_code, 403)
    check('message still there', GroupMessage.objects.filter(pk=mb['id']).exists(), True)
    check('wrong group id = 404', D('a', mb['id'], other).status_code, 404)
    check('unknown id = 404', D('a', 999999999).status_code, 404)
    check('author deletes own', D('b', mb['id']).status_code, 200)
    check('own message gone', GroupMessage.objects.filter(pk=mb['id']).exists(), False)
    check('admin deletes member message', D('d', mf['id']).status_code, 200)
    check('owner deletes admin message', D('a', md['id']).status_code, 200)
    check('chat empty again', GroupMessage.objects.filter(group_id=gid).count(), 0)

    # ---- unread counts ----
    U_URL = f'/group-unread/{gid}'
    post(C['b'], S, {'body': 'one'})
    post(C['b'], S, {'body': 'two'})
    check('owner unread chat = 2', js(C['a'].get(U_URL)).get('chat'), 2)
    check('sender unread chat = 0 (own do not count)', js(C['b'].get(U_URL)).get('chat'), 0)
    check('groups total counts chat', js(C['a'].get('/groups-unread-total')).get('total', 0) >= 2, True)
    check('groups list page ok', C['a'].get('/groups').status_code, 200)
    check('seen ok', post(C['a'], f'/group-chat-seen/{gid}').status_code, 200)
    check('owner unread chat = 0 after seen', js(C['a'].get(U_URL)).get('chat'), 0)
    check('read state saved', GroupReadState.objects.get(group_id=gid, user=U['a']).chat_seen_id > 0, True)
    post(C['d'], S, {'body': 'three'})
    check('new message after seen = 1', js(C['a'].get(U_URL)).get('chat'), 1)
    check('activity unread untouched by chat seen', 'activity' in js(C['a'].get(U_URL)), True)
    # messages from before you joined do not count
    Membership.objects.filter(group_id=gid, user=U['f']).update(joined_at=timezone.now() + timedelta(hours=1))
    check('no unread from before joining', js(C['f'].get(U_URL)).get('chat'), 0)
    # sending marks your own chat as read
    post(C['c'], S, {'body': 'viewer try'})
    check('viewer blocked, unread stays 3', js(C['c'].get(U_URL)).get('chat'), 3)

    # ---- rate limit (20 per minute per author) ----
    codes = [post(C['g'], S, {'body': f'r{i}'}).status_code for i in range(20)]
    check('20 messages in a minute ok', codes.count(200), 20)
    check('21st refused 429', post(C['g'], S, {'body': 'too many'}).status_code, 429)

    # ---- cascade ----
    check('messages exist before delete', GroupMessage.objects.filter(group_id=gid).exists(), True)
    check('owner deletes group', C['a'].delete(f'/delete-group/{gid}').status_code, 200)
    check('messages gone with group', GroupMessage.objects.filter(group_id=gid).count(), 0)
finally:
    User.objects.filter(username__startswith='zz_test_ch').delete()

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f"\n{len(rows)} checks, {len(fails)} FAIL")
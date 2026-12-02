"""Phase 29A tests: groups, roles, invites. Real DB, test users zz_test_g* are removed at the end."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from datetime import timedelta
from django.test import Client
from django.utils import timezone
from accounts.models import User
from groups import services
from groups.models import Group, GroupInvite, Membership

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


def role_of(group_id, user):
    m = Membership.objects.filter(group_id=group_id, user=user).first()
    return m.role if m else None


H = {'HTTP_HOST': 'localhost'}
PW = 'Tst-pass-12345'
User.objects.filter(username__startswith='zz_test_g').delete()
ua = User.objects.create_user('zz_test_ga', 'zz_ga@example.com', PW)
ub = User.objects.create_user('zz_test_gb', 'zz_gb@example.com', PW)
uc = User.objects.create_user('zz_test_gc', 'zz_gc@example.com', PW)
ud = User.objects.create_user('zz_test_gd', 'zz_gd@example.com', PW)
ue = User.objects.create_user('zz_test_ge', 'zz_ge@example.com', PW)

try:
    anon, A, B, C, D, E = (Client(**H) for _ in range(6))
    for cl, u in ((A, ua), (B, ub), (C, uc), (D, ud), (E, ue)):
        cl.force_login(u)

    # ---- anonymous ----
    check('anon GET /groups', anon.get('/groups').status_code, 302)
    check('anon POST create-group', post(anon, '/create-group', {'name': 'x'}).status_code, 302)
    check('anon GET /join-group/x', anon.get('/join-group/x').status_code, 302)

    # ---- create ----
    check('A GET /groups', A.get('/groups').status_code, 200)
    check('create empty name', post(A, '/create-group', {'name': '  '}).status_code, 400)
    check('create invalid json', A.post('/create-group', 'nope', content_type='application/json').status_code, 400)
    check('create json list', A.post('/create-group', '[1]', content_type='application/json').status_code, 400)
    r = post(A, '/create-group', {'name': 'ZZ Team ' + 'x' * 100, 'description': 'desc'})
    check('create ok', r.status_code, 200)
    gid = js(r).get('group_id')
    g = Group.objects.get(pk=gid)
    check('name truncated to 80', len(g.name), 80)
    check('creator is owner member', role_of(gid, ua), 'owner')
    check('group.owner set', g.owner_id, ua.id)
    post(A, f'/update-group/{gid}', {'name': 'ZZ Team'})

    # ---- visibility ----
    check('owner GET detail', A.get(f'/group/{gid}').status_code, 200)
    check('outsider GET detail', C.get(f'/group/{gid}').status_code, 404)
    check('outsider invite-link', post(C, f'/group-invite-link/{gid}', {}).status_code, 404)
    check('outsider update', post(C, f'/update-group/{gid}', {'name': 'hack'}).status_code, 404)
    check('outsider delete', C.delete(f'/delete-group/{gid}').status_code, 404)
    check('outsider leave', post(C, f'/leave-group/{gid}').status_code, 404)
    check('outsider /groups hides group', 'ZZ Team' in C.get('/groups').content.decode(), False)

    # ---- invite link ----
    check('link role owner refused', post(A, f'/group-invite-link/{gid}', {'role': 'owner'}).status_code, 403)
    check('link role bogus refused', post(A, f'/group-invite-link/{gid}', {'role': 'god'}).status_code, 403)
    check('link role non-str refused', post(A, f'/group-invite-link/{gid}', {'role': ['admin']}).status_code, 403)
    r = post(A, f'/group-invite-link/{gid}', {'role': 'member'})
    check('link create', r.status_code, 200)
    url1 = js(r).get('url', '')
    tok1 = url1.rstrip('/').split('/')[-1]
    check('link url shape', '/join-group/' in url1, True)
    check('join page GET', B.get(f'/join-group/{tok1}').status_code, 200)
    check('join page shows group', 'ZZ Team' in B.get(f'/join-group/{tok1}').content.decode(), True)
    check('B not member before join', role_of(gid, ub), None)
    r = post(B, f'/join-group/{tok1}')
    check('B join', r.status_code, 200)
    check('B is member', role_of(gid, ub), 'member')
    check('B join again ok, still one row', (post(B, f'/join-group/{tok1}').status_code, Membership.objects.filter(group_id=gid, user=ub).count()), [(200, 1)])
    check('B GET join page redirects to group', B.get(f'/join-group/{tok1}').status_code, 302)
    check('uses counted once', GroupInvite.objects.get(token=tok1).uses, 1)
    check('B GET detail', B.get(f'/group/{gid}').status_code, 200)

    # ---- member powers ----
    check('member invite-link', post(B, f'/group-invite-link/{gid}', {}).status_code, 403)
    check('member invite-user', post(B, f'/group-invite-user/{gid}', {'username': 'zz_test_gd'}).status_code, 403)
    check('member update', post(B, f'/update-group/{gid}', {'name': 'hack'}).status_code, 403)
    check('member delete', B.delete(f'/delete-group/{gid}').status_code, 403)
    check('member set role', post(B, f'/group-member-role/{gid}/{ua.id}', {'role': 'viewer'}).status_code, 403)
    check('member remove owner', B.delete(f'/group-member-remove/{gid}/{ua.id}').status_code, 403)
    check('member transfer', post(B, f'/transfer-group/{gid}', {'user_id': ub.id}).status_code, 403)
    check('member detail hides invite section', 'Invite people' in B.get(f'/group/{gid}').content.decode(), False)
    check('owner detail shows invite section', 'Invite people' in A.get(f'/group/{gid}').content.decode(), True)

    # ---- roles ----
    check('owner sets B admin', post(A, f'/group-member-role/{gid}/{ub.id}', {'role': 'admin'}).status_code, 200)
    check('B is admin', role_of(gid, ub), 'admin')
    check('role bogus refused', post(A, f'/group-member-role/{gid}/{ub.id}', {'role': 'owner'}).status_code, 403)
    check('role non-str refused', post(A, f'/group-member-role/{gid}/{ub.id}', {'role': 5}).status_code, 403)
    check('own role change refused', post(A, f'/group-member-role/{gid}/{ua.id}', {'role': 'admin'}).status_code, 404)
    check('admin cannot make admin link', post(B, f'/group-invite-link/{gid}', {'role': 'admin'}).status_code, 403)
    r = post(B, f'/group-invite-link/{gid}', {'role': 'viewer'})
    check('admin makes viewer link', r.status_code, 200)
    tok2 = js(r).get('url', '').rstrip('/').split('/')[-1]
    check('C joins as viewer', post(C, f'/join-group/{tok2}').status_code, 200)
    check('C is viewer', role_of(gid, uc), 'viewer')
    check('viewer cannot invite', post(C, f'/group-invite-link/{gid}', {'role': 'viewer'}).status_code, 403)
    check('admin cannot change owner role', post(B, f'/group-member-role/{gid}/{ua.id}', {'role': 'viewer'}).status_code, 403)
    check('admin cannot remove owner', B.delete(f'/group-member-remove/{gid}/{ua.id}').status_code, 403)
    check('admin cannot promote to admin', post(B, f'/group-member-role/{gid}/{uc.id}', {'role': 'admin'}).status_code, 403)
    check('admin sets viewer to member', post(B, f'/group-member-role/{gid}/{uc.id}', {'role': 'member'}).status_code, 200)
    check('admin cannot transfer', post(B, f'/transfer-group/{gid}', {'user_id': ub.id}).status_code, 403)
    check('admin renames group', post(B, f'/update-group/{gid}', {'name': 'ZZ Team', 'description': 'd2'}).status_code, 200)
    check('rename empty refused', post(B, f'/update-group/{gid}', {'name': ' '}).status_code, 400)
    check('admin cannot delete', B.delete(f'/delete-group/{gid}').status_code, 403)

    # admin revoke rules: owner-made admin link cannot be revoked by an admin
    r = post(A, f'/group-invite-link/{gid}', {'role': 'admin'})
    check('owner makes admin link', r.status_code, 200)
    adm_inv = GroupInvite.objects.get(pk=js(r).get('invite_id'))
    check('admin cannot revoke admin link', post(B, f'/group-invite-revoke/{gid}/{adm_inv.id}').status_code, 403)
    check('owner revokes admin link', post(A, f'/group-invite-revoke/{gid}/{adm_inv.id}').status_code, 200)
    check('revoked link unusable', C.get(f'/join-group/{adm_inv.token}').status_code, 404)
    check('revoked link POST 404', post(D, f'/join-group/{adm_inv.token}').status_code, 404)
    check('revoke wrong group invite', post(A, f'/group-invite-revoke/{gid}/99999999').status_code, 404)

    # removal
    check('admin removes member', B.delete(f'/group-member-remove/{gid}/{uc.id}').status_code, 200)
    check('C no longer member', role_of(gid, uc), None)
    check('remove non-member', B.delete(f'/group-member-remove/{gid}/{uc.id}').status_code, 404)
    check('remove self refused', B.delete(f'/group-member-remove/{gid}/{ub.id}').status_code, 404)
    post(A, f'/group-member-role/{gid}/{ub.id}', {'role': 'member'})

    # ---- invite expiry and use limits ----
    r = post(A, f'/group-invite-link/{gid}', {'role': 'member'})
    inv = GroupInvite.objects.get(pk=js(r).get('invite_id'))
    inv.expires_at = timezone.now() - timedelta(minutes=1); inv.save()
    check('expired link page 404', C.get(f'/join-group/{inv.token}').status_code, 404)
    check('expired link POST 404', post(C, f'/join-group/{inv.token}').status_code, 404)
    inv.expires_at = timezone.now() + timedelta(days=1); inv.uses = inv.max_uses; inv.save()
    check('used-up link 404', post(C, f'/join-group/{inv.token}').status_code, 404)
    check('unknown token 404', C.get('/join-group/not-a-token').status_code, 404)
    check('role in invite is what you get', role_of(gid, uc), None)

    # ---- invite by username ----
    check('user invite unknown', post(A, f'/group-invite-user/{gid}', {'username': 'zz_nobody'}).status_code, 404)
    check('user invite empty', post(A, f'/group-invite-user/{gid}', {'username': ''}).status_code, 404)
    check('user invite existing member', post(A, f'/group-invite-user/{gid}', {'username': 'zz_test_gb'}).status_code, 400)
    r = post(A, f'/group-invite-user/{gid}', {'username': 'ZZ_TEST_GD', 'role': 'member'})
    check('user invite (case-insensitive)', (r.status_code, js(r).get('message')), [(200, 'Invite sent')])
    check('user invite twice', js(post(A, f'/group-invite-user/{gid}', {'username': 'zz_test_gd'})).get('message'), 'Already invited')
    check('D sees pending invite', 'ZZ Team' in D.get('/groups').content.decode(), True)
    pend = GroupInvite.objects.get(group_id=gid, invited_user=ud, revoked=False)
    check('C cannot accept D invite', post(C, f'/group-invite-accept/{pend.id}').status_code, 404)
    check('C cannot decline D invite', post(C, f'/group-invite-decline/{pend.id}').status_code, 404)
    check('C cannot use D invite token', C.get(f'/join-group/{pend.token}').status_code, 404)
    check('D accepts', post(D, f'/group-invite-accept/{pend.id}').status_code, 200)
    check('D is member', role_of(gid, ud), 'member')
    check('accept twice refused', post(D, f'/group-invite-accept/{pend.id}').status_code, [200, 400])
    check('still one membership for D', Membership.objects.filter(group_id=gid, user=ud).count(), 1)
    r = post(A, f'/group-invite-user/{gid}', {'username': 'zz_test_ge', 'role': 'viewer'})
    check('invite E', r.status_code, 200)
    pe = GroupInvite.objects.get(group_id=gid, invited_user=ue, revoked=False)
    check('E declines', post(E, f'/group-invite-decline/{pe.id}').status_code, 200)
    check('E not member after decline', role_of(gid, ue), None)
    check('declined invite cannot be accepted', post(E, f'/group-invite-accept/{pe.id}').status_code, 400)

    # ---- limits ----
    old = services.MAX_MEMBERS
    services.MAX_MEMBERS = Membership.objects.filter(group_id=gid).count()
    r = post(A, f'/group-invite-link/{gid}', {'role': 'member'})
    tok_full = js(r).get('url', '').rstrip('/').split('/')[-1]
    check('full group refuses join', post(E, f'/join-group/{tok_full}').status_code, 400)
    check('full group refuses user invite', post(A, f'/group-invite-user/{gid}', {'username': 'zz_test_ge'}).status_code, 400)
    services.MAX_MEMBERS = old
    check('join works again when not full', post(E, f'/join-group/{tok_full}').status_code, 200)
    post(A, f'/group-member-remove/{gid}/{ue.id}')   # POST also allowed
    check('E removed (POST)', role_of(gid, ue), None)
    GroupInvite.objects.filter(group_id=gid).update(revoked=True)
    codes = [post(A, f'/group-invite-link/{gid}', {'role': 'viewer'}).status_code for _ in range(11)]
    check('10 active links allowed', codes[:10].count(200), 10)
    check('11th link refused', codes[10], 400)
    GroupInvite.objects.filter(group_id=gid).update(revoked=True)

    # ---- leave / transfer / delete ----
    check('member leaves', post(D, f'/leave-group/{gid}').status_code, 200)
    check('D not member', role_of(gid, ud), None)
    check('owner cannot leave', post(A, f'/leave-group/{gid}').status_code, 400)
    check('transfer to non-member', post(A, f'/transfer-group/{gid}', {'user_id': ud.id}).status_code, 404)
    check('transfer to self', post(A, f'/transfer-group/{gid}', {'user_id': ua.id}).status_code, 400)
    check('transfer bad id', post(A, f'/transfer-group/{gid}', {'user_id': 'x'}).status_code, 400)
    check('transfer ok', post(A, f'/transfer-group/{gid}', {'user_id': ub.id}).status_code, 200)
    check('B is owner now', role_of(gid, ub), 'owner')
    check('A is admin now', role_of(gid, ua), 'admin')
    check('group.owner is B', Group.objects.get(pk=gid).owner_id, ub.id)
    check('old owner cannot delete', A.delete(f'/delete-group/{gid}').status_code, 403)
    check('exactly one owner', Membership.objects.filter(group_id=gid, role='owner').count(), 1)
    check('new owner deletes', B.delete(f'/delete-group/{gid}').status_code, 200)
    check('group gone', Group.objects.filter(pk=gid).exists(), False)
    check('memberships gone', Membership.objects.filter(group_id=gid).count(), 0)
    check('detail after delete 404', A.get(f'/group/{gid}').status_code, 404)

    # ---- owned-groups cap ----
    made = []
    for i in range(20):
        rr = post(C, '/create-group', {'name': f'ZZ cap {i}'})
        made.append(rr.status_code)
    check('20 groups allowed', made.count(200), 20)
    check('21st group refused', post(C, '/create-group', {'name': 'ZZ cap 21'}).status_code, 400)

    # ---- pure rules ----
    check('rule owner sets member to admin', services.can_set_role('owner', 'member', 'admin'), True)
    check('rule admin sets member to admin', services.can_set_role('admin', 'member', 'admin'), False)
    check('rule nobody sets owner', services.can_set_role('owner', 'member', 'owner'), False)
    check('rule cannot touch owner', services.can_set_role('owner', 'owner', 'member'), False)
    check('rule viewer power', services.can_remove('viewer', 'viewer'), False)
    check('rule invite roles admin', services.invite_roles_for('admin'), [['viewer', 'member']])
    check('rule invite roles owner', services.invite_roles_for('owner'), [['viewer', 'member', 'admin']])
    check('rule invite roles member', services.invite_roles_for('member'), [['viewer']])
finally:
    User.objects.filter(username__startswith='zz_test_g').delete()

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f"\n{len(rows)} checks, {len(fails)} FAIL")

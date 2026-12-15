"""Phase 32 tests: group Media folders (create, rename, delete, move, upload into a folder, list, limits, activity).
Real DB + real files, test users zz_test_gf* removed at the end."""
import json, os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import Client
from accounts.models import User
from groups import activity, media, media_folders
from groups.models import Group, GroupActivity, GroupMedia, GroupMediaFolder, Membership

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


PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 40
PDF = b'%PDF-1.4\n' + b'x' * 40
H = {'HTTP_HOST': 'localhost'}
User.objects.filter(username__startswith='zz_test_gf').delete()
U = {n: User.objects.create_user(f'zz_test_gf{n}', f'zz_gf{n}@example.com', 'Tst-pass-12345') for n in 'abcde'}
gids = []
try:
    C = {}
    for n in U:
        C[n] = Client(**H)
        C[n].force_login(U[n])
    anon = Client(**H)
    group = Group.objects.create(name='ZZ folders', owner=U['a'])
    other = Group.objects.create(name='ZZ folders 2', owner=U['a'])
    Membership.objects.create(group=group, user=U['a'], role='owner')
    Membership.objects.create(group=other, user=U['a'], role='owner')
    for n, role in (('b', 'member'), ('c', 'viewer'), ('e', 'admin')):
        Membership.objects.create(group=group, user=U[n], role=role)
    gid = group.id
    gids[:] = [group.id, other.id]
    LIST, FC = f'/group-media/{gid}', f'/group-media-folder-create/{gid}'
    FR = lambda fid, g=gid: f'/group-media-folder-rename/{g}/{fid}'
    FD = lambda fid, g=gid: f'/group-media-folder-delete/{g}/{fid}'
    MV = lambda iid, g=gid: f'/group-media-move/{g}/{iid}'

    def post(who, url, data=None):
        return C[who].post(url, json.dumps(data or {}), content_type='application/json')

    def up(who, name, data, folder=None, g=gid):
        payload = {'file': SimpleUploadedFile(name, data)}
        if folder is not None:
            payload['folder_id'] = str(folder)
        return C[who].post(f'/group-media-upload/{g}', payload)

    def folders():
        return js(C['a'].get(LIST)).get('folders', [])

    # ---- auth + methods ----
    check('anon create', anon.post(FC, '{}', content_type='application/json').status_code, 302)
    check('anon rename', anon.post(FR(1), '{}', content_type='application/json').status_code, 302)
    check('anon delete', anon.post(FD(1)).status_code, 302)
    check('anon move', anon.post(MV(1), '{}', content_type='application/json').status_code, 302)
    check('GET on create 405', C['b'].get(FC).status_code, 405)
    check('GET on rename 405', C['b'].get(FR(1)).status_code, 405)
    check('GET on delete 405', C['b'].get(FD(1)).status_code, 405)
    check('GET on move 405', C['b'].get(MV(1)).status_code, 405)
    check('list has folders key (empty)', js(C['b'].get(LIST)).get('folders'), [[]])

    # ---- create ----
    r = post('b', FC, {'name': 'Plans'})
    check('member creates folder', (r.status_code, js(r).get('success'), js(r).get('folder', {}).get('name')), [(200, True, 'Plans')])
    plans = js(r)['folder']['id']
    check('new folder: count 0, creator can manage', (js(r)['folder']['count'], js(r)['folder']['can_manage']), [(0, True)])
    check('viewer cannot create 403', post('c', FC, {'name': 'Nope'}).status_code, 403)
    check('outsider create 404', post('d', FC, {'name': 'Nope'}).status_code, 404)
    check('admin creates folder', post('e', FC, {'name': 'Reports'}).status_code, 200)
    reports = GroupMediaFolder.objects.get(group=group, name='Reports').id
    check('empty name 400', post('b', FC, {'name': ''}).status_code, 400)
    check('spaces only 400', post('b', FC, {'name': '   '}).status_code, 400)
    check('name not text 400', post('b', FC, {'name': 12}).status_code, 400)
    check('missing name 400', post('b', FC, {}).status_code, 400)
    check('61 characters 400', post('b', FC, {'name': 'x' * 61}).status_code, 400)
    check('60 characters ok', post('b', FC, {'name': 'y' * 60}).status_code, 200)
    check('invalid JSON 400', C['b'].post(FC, 'not json', content_type='application/json').status_code, 400)
    check('JSON list 400', C['b'].post(FC, '[1]', content_type='application/json').status_code, 400)
    check('same name other case 409', post('b', FC, {'name': 'plans'}).status_code, 409)
    check('same name from another member 409', post('e', FC, {'name': 'PLANS '}).status_code, 409)
    r = post('b', FC, {'name': '  A\x00B   C \n'})
    check('control characters removed, spaces collapsed', js(r).get('folder', {}).get('name'), 'AB C')
    abc = js(r)['folder']['id']
    check('same name in another group is fine', post('a', f'/group-media-folder-create/{other.id}', {'name': 'Plans'}).status_code, 200)
    try:
        with transaction.atomic():
            GroupMediaFolder.objects.create(group=group, name='pLaNs', created_by=U['a'])
        check('database rule blocks a duplicate', 'allowed', 'blocked')
    except IntegrityError:
        check('database rule blocks a duplicate', 'blocked', 'blocked')

    # ---- list ----
    lst = js(C['b'].get(LIST))
    names = [f['name'] for f in lst['folders']]
    check('list: folders sorted without case', names, [['AB C', 'Plans', 'Reports', 'y' * 60]])
    by_name = {f['name']: f for f in lst['folders']}
    check('list: member can manage own, not admin\'s', (by_name['Plans']['can_manage'], by_name['Reports']['can_manage']), [(True, False)])
    check('list: admin can manage everything', all(f['can_manage'] for f in js(C['e'].get(LIST))['folders']), True)
    check('list: viewer manages nothing', any(f['can_manage'] for f in js(C['c'].get(LIST))['folders']), False)
    check('list: viewer sees folders', len(js(C['c'].get(LIST))['folders']), 4)
    check('list: outsider 404', C['d'].get(LIST).status_code, 404)

    # ---- upload into a folder ----
    r = up('b', 'plan.png', PNG, folder=plans)
    check('upload into folder', (r.status_code, js(r).get('item', {}).get('folder_id')), [(200, plans)])
    item1 = js(r)['item']['id']
    r = up('b', 'free.png', PNG)
    check('upload without folder', (r.status_code, js(r)['item']['folder_id']), [(200, None)])
    item2 = js(r)['item']['id']
    r = C['b'].post(f'/group-media-upload/{gid}', {'file': SimpleUploadedFile('e.png', PNG), 'folder_id': ''})
    check('empty folder_id = no folder', (r.status_code, js(r)['item']['folder_id']), [(200, None)])
    item3 = js(r)['item']['id']
    n_before = GroupMedia.objects.filter(group=group).count()
    other_folder = GroupMediaFolder.objects.get(group=other, name='Plans').id
    check('upload into folder of another group 404', up('b', 'x.png', PNG, folder=other_folder).status_code, 404)
    check('upload with unknown folder 404', up('b', 'x.png', PNG, folder=999999).status_code, 404)
    check('upload with folder "abc" 404', C['b'].post(f'/group-media-upload/{gid}', {'file': SimpleUploadedFile('x.png', PNG), 'folder_id': 'abc'}).status_code, 404)
    check('upload with huge folder id 404', C['b'].post(f'/group-media-upload/{gid}', {'file': SimpleUploadedFile('x.png', PNG), 'folder_id': '9' * 40}).status_code, 404)
    check('a refused upload saves no file', GroupMedia.objects.filter(group=group).count(), n_before)
    check('list: folder counts', {f['name']: f['count'] for f in js(C['b'].get(LIST))['folders']}['Plans'], 1)
    check('list: item has folder_id', {i['id']: i['folder_id'] for i in js(C['b'].get(LIST))['items']}[item1], plans)

    # ---- move ----
    r = post('b', MV(item2), {'folder_id': plans})
    check('uploader moves own file', (r.status_code, js(r).get('item', {}).get('folder_id')), [(200, plans)])
    check('admin moves anybody\'s file', post('e', MV(item2), {'folder_id': reports}).status_code, 200)
    check('uploader moves own file again', post('b', MV(item1), {'folder_id': reports}).status_code, 200)
    up_c = up('a', 'owner.png', PNG)
    item_a = js(up_c)['item']['id']
    check('member cannot move another member\'s file 403', post('b', MV(item_a), {'folder_id': plans}).status_code, 403)
    check('viewer cannot move 403', post('c', MV(item1), {'folder_id': plans}).status_code, 403)
    check('outsider move 404', post('d', MV(item1), {'folder_id': plans}).status_code, 404)
    check('owner moves anybody\'s file', post('a', MV(item1), {'folder_id': plans}).status_code, 200)
    r = post('b', MV(item1), {'folder_id': None})
    check('null puts the file back under All files', (r.status_code, js(r)['item']['folder_id']), [(200, None)])
    check('folder of another group 404', post('b', MV(item1), {'folder_id': other_folder}).status_code, 404)
    check('unknown folder 404', post('b', MV(item1), {'folder_id': 999999}).status_code, 404)
    check('folder_id text 400', post('b', MV(item1), {'folder_id': 'x'}).status_code, 400)
    check('folder_id true 400', post('b', MV(item1), {'folder_id': True}).status_code, 400)
    check('invalid JSON 400', C['b'].post(MV(item1), 'nope', content_type='application/json').status_code, 400)
    check('unknown file 404', post('b', MV(999999), {'folder_id': plans}).status_code, 404)
    check('file of another group 404', post('a', MV(item1, g=other.id), {'folder_id': None}).status_code, 404)
    before = GroupActivity.objects.filter(group=group, verb='media_moved').count()
    post('b', MV(item1), {'folder_id': None})
    check('move to the same place writes no activity line', GroupActivity.objects.filter(group=group, verb='media_moved').count(), before)

    # ---- rename folder ----
    post('b', MV(item1), {'folder_id': plans})        # one file inside, so the rename answer has a count
    check('creator renames', post('b', FR(plans), {'name': 'Project plans'}).status_code, 200)
    check('rename shows count', js(post('b', FR(plans), {'name': 'Project plans'}))['folder']['count'], 1)
    check('other member cannot rename 403', post('b', FR(reports), {'name': 'Hacked'}).status_code, 403)
    check('viewer cannot rename 403', post('c', FR(plans), {'name': 'Hacked'}).status_code, 403)
    check('outsider rename 404', post('d', FR(plans), {'name': 'Hacked'}).status_code, 404)
    check('admin renames anybody\'s', post('e', FR(plans), {'name': 'Plans'}).status_code, 200)
    check('rename to a taken name 409', post('b', FR(plans), {'name': 'REPORTS'}).status_code, 409)
    check('rename to own name in other case ok', post('b', FR(plans), {'name': 'PLANS'}).status_code, 200)
    check('rename empty 400', post('b', FR(plans), {'name': ' '}).status_code, 400)
    check('rename unknown 404', post('b', FR(999999), {'name': 'x'}).status_code, 404)
    check('rename folder of another group 404', post('a', FR(other_folder), {'name': 'x'}).status_code, 404)

    # ---- limit ----
    have = GroupMediaFolder.objects.filter(group=group).count()
    GroupMediaFolder.objects.bulk_create([GroupMediaFolder(group=group, name=f'fill {i}', created_by=U['a']) for i in range(media_folders.MAX_FOLDERS - have)])
    check('30 folders now', GroupMediaFolder.objects.filter(group=group).count(), media_folders.MAX_FOLDERS)
    check('31st folder 409', post('a', FC, {'name': 'one too many'}).status_code, 409)

    # ---- delete folder ----
    post('b', MV(item2), {'folder_id': plans})
    n_files = GroupMedia.objects.filter(group=group).count()
    check('other member cannot delete 403', post('b', FD(reports)).status_code, 403)
    check('viewer cannot delete 403', post('c', FD(plans)).status_code, 403)
    check('outsider delete 404', post('d', FD(plans)).status_code, 404)
    r = post('b', FD(plans))
    check('creator deletes folder, files move', (r.status_code, js(r).get('moved')), [(200, 2)])
    check('files stay, folder_id cleared', (GroupMedia.objects.filter(group=group).count(), GroupMedia.objects.get(pk=item2).folder_id), [(n_files, None)])
    check('files still on disk', all(os.path.isfile(media.disk_path(i)) for i in GroupMedia.objects.filter(group=group)), True)
    check('second delete 404', post('b', FD(plans)).status_code, 404)
    check('admin deletes anybody\'s', post('e', FD(abc)).status_code, 200)
    check('delete folder of another group 404', post('a', FD(other_folder)).status_code, 404)

    # ---- file delete / group delete / user delete ----
    post('a', MV(item_a), {'folder_id': reports})
    check('deleting a file keeps the folder', (post('a', f'/group-media-delete/{gid}/{item_a}').status_code, GroupMediaFolder.objects.filter(pk=reports).exists()), [(200, True)])
    U['e'].delete()
    by = {f['name']: f for f in js(C['a'].get(LIST))['folders']}
    check('creator deleted: folder stays, "a former member"', (by['Reports']['by'], by['Reports']['can_manage']), [('a former member', True)])   # owner a manages it
    check('creator deleted: a plain member cannot manage it', {f['name']: f for f in js(C['b'].get(LIST))['folders']}['Reports']['can_manage'], False)

    # ---- activity ----
    verbs = set(GroupActivity.objects.filter(group=group).values_list('verb', flat=True))
    check('activity verbs written', {'folder_made', 'folder_renamed', 'folder_deleted', 'media_moved'} <= verbs, True)
    texts = [activity.render(a)['text'] for a in GroupActivity.objects.filter(group=group, verb__in=['folder_made', 'folder_renamed', 'folder_deleted', 'media_moved'])]
    check('activity lines read well (no raw verb)', any('made folder' in t for t in texts) and any('renamed folder' in t for t in texts)
          and any('deleted folder' in t for t in texts) and any('moved file' in t for t in texts), True)
    check('no raw braces in activity text', any('{' in t for t in texts), False)

    group.delete()
    check('group delete removes folders', GroupMediaFolder.objects.filter(group_id=gid).count(), 0)
finally:
    User.objects.filter(username__startswith='zz_test_gf').delete()
    for g_id in gids:
        shutil.rmtree(media.folder(g_id), ignore_errors=True)

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f"\n{len(rows)} checks, {len(fails)} FAIL")

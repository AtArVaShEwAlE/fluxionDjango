"""Phase 31 tests: group Media tab (upload, list, serve, delete, limits). Real DB + real files, test users zz_test_gm* removed at the end."""
import json, os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from datetime import timedelta
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.test.utils import override_settings
from django.utils import timezone
from accounts.models import User
from groups import media
from groups.models import Group, GroupMedia, Membership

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
JPG = b'\xff\xd8\xff\xe0' + b'\x00' * 40
GIF = b'GIF89a' + b'\x00' * 40
WEBP = b'RIFF\x00\x00\x00\x00WEBP' + b'\x00' * 30
PDF = b'%PDF-1.4\n' + b'x' * 40
MP4 = b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 40
MOV = b'\x00\x00\x00\x14ftypqt  ' + b'\x00' * 40
WEBM = b'\x1a\x45\xdf\xa3' + b'\x00' * 40
HTML = b'<html><script>alert(1)</script></html>'
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'

STUB = getattr(settings, 'SBX', False)          # the stub project used while developing has no real group page
H = {'HTTP_HOST': 'localhost'}
User.objects.filter(username__startswith='zz_test_gm').delete()
U = {n: User.objects.create_user(f'zz_test_gm{n}', f'zz_gm{n}@example.com', 'Tst-pass-12345') for n in 'abcde'}
group = other = None
gids = []
try:
    C = {}
    for n in U:
        C[n] = Client(**H)
        C[n].force_login(U[n])
    anon = Client(**H)
    group = Group.objects.create(name='ZZ media', owner=U['a'])
    other = Group.objects.create(name='ZZ media 2', owner=U['a'])
    Membership.objects.create(group=group, user=U['a'], role='owner')
    Membership.objects.create(group=other, user=U['a'], role='owner')
    for n, role in (('b', 'member'), ('c', 'viewer'), ('e', 'admin')):
        Membership.objects.create(group=group, user=U[n], role=role)
    gid = group.id
    gids[:] = [group.id, other.id]
    LIST, UP = f'/group-media/{gid}', f'/group-media-upload/{gid}'
    FILE = lambda iid, g=gid: f'/group-media-file/{g}/{iid}'
    DEL = lambda iid, g=gid: f'/group-media-delete/{g}/{iid}'

    def up(who, name, data, g=gid):
        return C[who].post(f'/group-media-upload/{g}', {'file': SimpleUploadedFile(name, data)})

    # ---- auth + methods ----
    check('anon list', anon.get(LIST).status_code, 302)
    check('anon upload', anon.post(UP, {}).status_code, 302)
    check('anon file', anon.get(FILE(1)).status_code, 302)
    check('anon delete', anon.post(DEL(1)).status_code, 302)
    check('outsider list 404', C['d'].get(LIST).status_code, 404)
    check('outsider upload 404', up('d', 'a.png', PNG).status_code, 404)
    check('POST on list 405', C['b'].post(LIST).status_code, 405)
    check('GET on upload 405', C['b'].get(UP).status_code, 405)
    check('GET on delete 405', C['b'].get(DEL(1)).status_code, 405)
    check('POST on file 405', C['b'].post(FILE(1)).status_code, 405)

    # ---- group page has the tab (real project only) ----
    if not STUB:
        gp = C['b'].get(f'/group/{gid}').content.decode()
        check('group page: Media tab + panel', ('data-tab="media"' in gp, 'id="gmGrid"' in gp, 'id="gmDrop"' in gp), [(True, True, True)])
        check('group page loads media script + css', ('group_media.js' in gp, 'group_media.css' in gp), [(True, True)])
        for rel in ('static/js/group_media.js', 'static/css/group_media.css'):
            check('file exists: ' + rel, os.path.exists(os.path.join(settings.BASE_DIR, rel)), True)

    # ---- list on an empty group ----
    r = C['b'].get(LIST)
    check('empty list, member can upload', (r.status_code, js(r).get('items'), js(r).get('can_upload'), js(r)['usage']['files']), [(200, [], True, 0)])
    check('viewer list ok, cannot upload', (C['c'].get(LIST).status_code, js(C['c'].get(LIST)).get('can_upload')), [(200, False)])

    # ---- upload: who and what ----
    check('viewer upload 403', up('c', 'a.png', PNG).status_code, 403)
    check('no file 400', C['b'].post(UP, {}).status_code, 400)
    check('empty file 400', up('b', 'empty.png', b'').status_code, 400)
    check('nothing stored by refusals', GroupMedia.objects.filter(group=group).count(), 0)
    made = {}
    for key, name, data, kind, mime in [
        ('png', 'photo.png', PNG, 'image', 'image/png'), ('jpg', 'photo.jpg', JPG, 'image', 'image/jpeg'),
        ('gif', 'anim.gif', GIF, 'gif', 'image/gif'), ('webp', 'p.webp', WEBP, 'image', 'image/webp'),
        ('pdf', 'doc.pdf', PDF, 'pdf', 'application/pdf'), ('mp4', 'clip.mp4', MP4, 'video', 'video/mp4'),
        ('mov', 'clip.mov', MOV, 'video', 'video/quicktime'), ('webm', 'clip.webm', WEBM, 'video', 'video/webm'),
        ('html', 'page.html', HTML, 'other', 'application/octet-stream'), ('svg', 'logo.svg', SVG, 'other', 'application/octet-stream'),
        ('fake', 'fake.png', b'this is text, not a png', 'other', 'application/octet-stream'),
        ('exe', 'run.exe', b'MZ' + b'\x00' * 40, 'other', 'application/octet-stream'),
        ('zip', 'data.zip', b'PK\x03\x04' + b'\x00' * 40, 'other', 'application/octet-stream'),
        ('png_as_txt', 'notes.txt', PNG, 'image', 'image/png'),
    ]:
        r = up('b', name, data)
        item = js(r).get('item', {})
        made[key] = item
        check(f'upload {name}: kind from bytes', (r.status_code, item.get('kind'), GroupMedia.objects.get(pk=item['id']).mime if item else None), [(200, kind, mime)])
    check('14 files stored', GroupMedia.objects.filter(group=group).count(), 14)
    check('inline flag only for safe kinds', sorted((made[k]['name'], made[k]['inline']) for k in ('png', 'html', 'svg', 'fake', 'pdf')),
          [sorted([('photo.png', True), ('page.html', False), ('logo.svg', False), ('fake.png', False), ('doc.pdf', True)])])
    check('files on disk under random names', all(os.path.isfile(os.path.join(media.folder(gid), GroupMedia.objects.get(pk=made[k]['id']).stored_name)) for k in made), True)
    check('stored name is not the user file name', all(GroupMedia.objects.get(pk=made[k]['id']).stored_name != made[k]['name'] for k in made), True)
    check('response has no disk path', all('stored' not in json.dumps(made[k]) and 'group_media' not in json.dumps(made[k]) for k in made), True)

    # ---- names ----
    check('path stripped', js(up('b', '../../etc/evil.png', PNG))['item']['name'], 'evil.png')
    check('backslash path stripped', js(up('b', '..\\..\\win\\evil2.png', PNG))['item']['name'], 'evil2.png')
    check('leading dots removed', js(up('b', '...hidden.png', PNG))['item']['name'], 'hidden.png')
    check('long name cut, extension kept', (lambda n: (len(n) <= 150, n.endswith('.png')))(js(up('b', 'x' * 300 + '.png', PNG))['item']['name']), [(True, True)])
    check('unicode name kept', js(up('b', 'rapport été 日本.png', PNG))['item']['name'], 'rapport été 日本.png')
    check('clean_name: control chars + empty', (media.clean_name('a\x00b\x1f.png'), media.clean_name('   '), media.clean_name('///')), [('ab.png', 'file', 'file')])

    # ---- listing ----
    data = js(C['c'].get(LIST))
    check('viewer sees all files', len(data['items']), 14 + 5)
    check('row fields', sorted(data['items'][0].keys()), [['at', 'by', 'can_delete', 'folder_id', 'id', 'inline', 'kind', 'name', 'size', 'url']])
    check('viewer can delete none', any(i['can_delete'] for i in data['items']), False)
    mine = js(C['b'].get(LIST))['items']
    check('uploader can delete own', all(i['can_delete'] for i in mine), True)
    check('admin can delete all', all(i['can_delete'] for i in js(C['e'].get(LIST))['items']), True)
    check('newest first', [i['id'] for i in mine], [sorted((i['id'] for i in mine), reverse=True)])
    check('usage totals', (data['usage']['files'], data['usage']['used'] == GroupMedia.objects.filter(group=group).aggregate(s=__import__('django').db.models.Sum('size'))['s']), [(19, True)])
    check('other group list is empty', js(C['a'].get(f'/group-media/{other.id}'))['items'], [[]])

    # ---- serving ----
    r = C['c'].get(FILE(made['png']['id']))
    body = b''.join(r.streaming_content)
    check('viewer opens image inline', (r.status_code, r['Content-Type'], r['X-Content-Type-Options'], r['Content-Disposition'].startswith('inline'), body), [(200, 'image/png', 'nosniff', True, PNG)])
    check('range + cache headers', (r['Accept-Ranges'], 'private' in r['Cache-Control']), [('bytes', True)])
    r = C['c'].get(FILE(made['png']['id']) + '?download=1')
    check('download flag forces attachment', (r.status_code, r['Content-Disposition'].startswith('attachment'), 'photo.png' in r['Content-Disposition']), [(200, True, True)])
    for key in ('html', 'svg', 'exe', 'zip', 'fake'):
        r = C['b'].get(FILE(made[key]['id']))
        check(f'{key}: served as download, never as a page', (r['Content-Type'], r['Content-Disposition'].startswith('attachment'), r['X-Content-Type-Options']), [('application/octet-stream', True, 'nosniff')])
    r = C['b'].get(FILE(made['pdf']['id']))
    check('pdf inline', (r['Content-Type'], r['Content-Disposition'].startswith('inline')), [('application/pdf', True)])
    check('png named .txt is still an image', C['b'].get(FILE(made['png_as_txt']['id']))['Content-Type'], 'image/png')
    r = C['b'].get(FILE(made['unicode']['id'] if 'unicode' in made else made['png']['id']) + '?download=1')
    check('outsider file 404', C['d'].get(FILE(made['png']['id'])).status_code, 404)
    check('unknown file 404', C['b'].get(FILE(999999999)).status_code, 404)
    check('file of another group 404', C['a'].get(FILE(made['png']['id'], other.id)).status_code, 404)
    check('unknown group 404', C['a'].get(FILE(made['png']['id'], 999999999)).status_code, 404)

    # ---- range requests (video seeking) ----
    big = bytes(range(256)) * 8                                  # 2048 bytes, an mp4 header on top
    vid = js(up('b', 'long.mp4', MP4 + big))['item']
    total = len(MP4 + big)
    whole = MP4 + big
    R = lambda hdr: C['b'].get(FILE(vid['id']), HTTP_RANGE=hdr)
    r = R('bytes=0-99')
    check('range first 100 bytes', (r.status_code, r['Content-Range'], r['Content-Length'], b''.join(r.streaming_content) == whole[:100]), [(206, f'bytes 0-99/{total}', '100', True)])
    r = R('bytes=100-')
    check('open ended range', (r.status_code, b''.join(r.streaming_content) == whole[100:], r['Content-Range']), [(206, True, f'bytes 100-{total - 1}/{total}')])
    r = R('bytes=-50')
    check('suffix range = last 50 bytes', (r.status_code, b''.join(r.streaming_content) == whole[-50:]), [(206, True)])
    r = R(f'bytes=0-{total * 5}')
    check('end past the file is cut', (r.status_code, r['Content-Range']), [(206, f'bytes 0-{total - 1}/{total}')])
    r = R(f'bytes={total + 10}-')
    check('start past the file 416', (r.status_code, r['Content-Range']), [(416, f'bytes */{total}')])
    r = R('bytes=50-10')
    check('backwards range 416', r.status_code, 416)
    r = R('bytes=0-10,20-30')
    check('multi range ignored: whole file', (r.status_code, r['Content-Length']), [(200, str(total))])
    r = R('garbage')
    check('garbage range ignored: whole file', r.status_code, 200)
    check('outsider range 404', C['d'].get(FILE(vid['id']), HTTP_RANGE='bytes=0-9').status_code, 404)

    # ---- delete ----
    import gc
    gc.collect()     # Windows cannot delete a file that an unclosed test response still holds open
    path = os.path.join(media.folder(gid), GroupMedia.objects.get(pk=made['png']['id']).stored_name)
    check('outsider delete 404', C['d'].post(DEL(made['png']['id'])).status_code, 404)
    check('viewer delete 403', C['c'].post(DEL(made['png']['id'])).status_code, 403)
    check('owner of group (not uploader) can delete', C['a'].post(DEL(made['jpg']['id'])).status_code, 200)
    check('admin can delete others', C['e'].post(DEL(made['gif']['id'])).status_code, 200)
    check('unknown 404', C['b'].post(DEL(999999999)).status_code, 404)
    check('wrong group 404', C['a'].post(DEL(made['png']['id'], other.id)).status_code, 404)
    check('uploader deletes own, file leaves the disk', (C['b'].post(DEL(made['png']['id'])).status_code, os.path.exists(path), GroupMedia.objects.filter(pk=made['png']['id']).exists()), [(200, False, False)])
    other_member = Membership.objects.create(group=group, user=U['d'], role='member')
    own = js(up('d', 'dees.png', PNG))['item']
    check('member cannot delete a file of another member', C['b'].post(DEL(own['id'])).status_code, 403)
    other_member.delete()
    check('deleted file now 404', C['b'].get(FILE(made['png']['id'])).status_code, 404)
    check('delete response has fresh usage', js(C['b'].post(DEL(made['webp']['id'])))['usage']['files'], GroupMedia.objects.filter(group=group).count())

    # ---- limits ----
    with override_settings(GROUP_MEDIA_MAX_FILE_BYTES=100):
        check('file over the limit 413', up('b', 'big.png', PNG + b'0' * 200).status_code, 413)
        check('file at the limit ok', up('b', 'ok.png', PNG + b'0' * 40).status_code, 200)
    n = GroupMedia.objects.filter(group=group).count()
    with override_settings(GROUP_MEDIA_MAX_FILES=n):
        check('file count limit 413', up('b', 'more.png', PNG).status_code, 413)
    used = GroupMedia.objects.filter(group=group).aggregate(s=__import__('django').db.models.Sum('size'))['s']
    with override_settings(GROUP_MEDIA_MAX_GROUP_BYTES=used + 10):
        check('group space limit 413', up('b', 'space.png', PNG).status_code, 413)
        check('small file still fits', up('b', 's.png', b'\x89PNG\r\n\x1a\n').status_code, 200)
    check('limit refusals stored nothing extra', GroupMedia.objects.filter(group=group, original_name__in=['big.png', 'more.png', 'space.png']).count(), 0)
    check('refused uploads leave no stray file', len(os.listdir(media.folder(gid))), GroupMedia.objects.filter(group=group).count())
    GroupMedia.objects.filter(group=group, uploaded_by=U['b']).update(created_at=timezone.now() - timedelta(minutes=20))
    GroupMedia.objects.bulk_create([GroupMedia(group=group, uploaded_by=U['b'], original_name=f'r{i}', stored_name=f'rate{i:04d}', mime='image/png', kind='image', size=1) for i in range(media.RATE_MAX_UPLOADS)])
    with override_settings(GROUP_MEDIA_MAX_FILES=10000):
        check('rate limit 429', up('b', 'fast.png', PNG).status_code, 429)
        check('rate limit is per user', up('e', 'fast2.png', PNG).status_code, 200)
    GroupMedia.objects.filter(stored_name__startswith='rate').delete()

    # ---- cleanup paths ----
    r = None
    import gc
    gc.collect()     # Windows cannot delete a file that a leftover test response still holds open
    folder = media.folder(gid)
    check('files exist before group delete', len(os.listdir(folder)) > 0, True)
    stored = set(GroupMedia.objects.filter(group_id=gid).values_list('stored_name', flat=True))
    check('no stray files before group delete', sorted(set(os.listdir(folder)) - stored), [[]])
    uid = U['b'].id
    U['b'].delete()
    check('uploader deleted: files stay, shown as former member', {i['by'] for i in js(C['a'].get(LIST))['items'] if i['name'] == 'ok.png'}, [{'a former member'}])
    group.delete()
    check('group delete removes every file from disk', (GroupMedia.objects.filter(group_id=gid).count(), len(os.listdir(folder)) if os.path.isdir(folder) else 0), [(0, 0)])
finally:
    User.objects.filter(username__startswith='zz_test_gm').delete()
    for g_id in gids:
        shutil.rmtree(media.folder(g_id), ignore_errors=True)

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f"\n{len(rows)} checks, {len(fails)} FAIL")

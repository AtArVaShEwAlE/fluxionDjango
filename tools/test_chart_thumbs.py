"""Phase 33 tests: real chart thumbnails (save, serve, permissions, validation, cleanup). Real DB + real files, test users zz_test_ct* removed at the end."""
import base64, json, os, struct, sys, zlib
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from django.conf import settings
from django.test import Client
from accounts.models import User
from charts import thumbs
from charts.models import Chart
from datasets.models import Dataset
from groups.models import ChartShare, Group, Membership

rows = []


def check(label, got, expected):
    exp = expected if isinstance(expected, (list, tuple, set)) else [expected]
    ok = got in exp
    rows.append((('PASS' if ok else 'FAIL'), label, got, '/'.join(map(str, exp))))
    return ok


def png(w=8, h=8, color=(200, 30, 30)):
    raw = b''.join(b'\x00' + bytes(color) * w for _ in range(h))

    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))


def url(raw, prefix='data:image/png;base64,'):
    return prefix + base64.b64encode(raw).decode()


H = {'HTTP_HOST': 'localhost'}
JSON = 'application/json'
User.objects.filter(username__startswith='zz_test_ct').delete()
Group.objects.filter(name__startswith='ZZ thumbs').delete()
U = {n: User.objects.create_user(f'zz_test_ct{n}', f'zz_ct{n}@example.com', 'Tst-pass-12345') for n in 'abcde'}
chart_ids = []
try:
    C = {}
    for n in U:
        C[n] = Client(**H)
        C[n].force_login(U[n])
    anon = Client(**H)
    group = Group.objects.create(name='ZZ thumbs', owner=U['a'])
    Membership.objects.create(group=group, user=U['a'], role='owner')
    for n, role in (('b', 'member'), ('c', 'viewer'), ('e', 'admin')):
        Membership.objects.create(group=group, user=U[n], role=role)
    ds = Dataset.objects.create(owner=U['a'], filename='zz_ct.csv', original_filename='zz_ct.csv', file_size=1, rows=1,
                                columns=1, column_names=['x'], data_types={'x': 'int'}, preview_data=[], column_stats={})
    chart = Chart.objects.create(owner=U['a'], dataset=ds, title='ZZ shared chart', chart_type='bar', config={})
    chart2 = Chart.objects.create(owner=U['a'], dataset=ds, title='ZZ private chart', chart_type='bar', config={})
    chart_ids[:] = [chart.id, chart2.id]
    share = ChartShare.objects.create(chart=chart, group=group, permission='view', shared_by=U['a'])
    gid, cid, c2 = group.id, chart.id, chart2.id
    SAVE, GET = f'/chart-thumb-save/{cid}', f'/chart-thumb/{cid}'
    GSAVE, GGET = f'/group-chart-thumb-save/{gid}/{cid}', f'/group-chart-thumb/{gid}/{cid}'

    def post(who, path, body):
        return C[who].post(path, json.dumps(body), content_type=JSON)

    def disk(chart_id):
        p = thumbs.path_for(chart_id)
        return open(p, 'rb').read() if os.path.isfile(p) else None

    media_root = getattr(settings, 'MEDIA_ROOT', None)
    check('thumb folder is private (not under MEDIA_ROOT)',
          (not media_root) or not os.path.abspath(thumbs.folder()).startswith(os.path.abspath(str(media_root))), True)

    # ---- auth + methods ----
    for label, req in (('save', anon.post(SAVE, '{}', content_type=JSON)), ('get', anon.get(GET)),
                       ('group save', anon.post(GSAVE, '{}', content_type=JSON)), ('group get', anon.get(GGET))):
        check(f'anon {label}', req.status_code, 302)
    check('GET on save 405', C['a'].get(SAVE).status_code, 405)
    check('POST on get 405', C['a'].post(GET).status_code, 405)
    check('GET on group save 405', C['a'].get(GSAVE).status_code, 405)
    check('POST on group get 405', C['a'].post(GGET).status_code, 405)

    # ---- nothing saved yet ----
    check('has_thumb false at first', chart.has_thumb, False)
    check('owner get before save 404', C['a'].get(GET).status_code, 404)
    check('group get before save 404', C['b'].get(GGET).status_code, 404)

    # ---- owner saves ----
    p1 = png(color=(200, 30, 30))
    check('non-owner save 404', post('b', SAVE, {'image': url(p1)}).status_code, 404)
    check('outsider save 404', post('d', SAVE, {'image': url(p1)}).status_code, 404)
    check('no file after refused saves', disk(cid), None)
    r = post('a', SAVE, {'image': url(p1)})
    check('owner save 200', r.status_code, 200)
    check('file on disk equals upload', disk(cid), p1)
    check('has_thumb true', Chart.objects.get(pk=cid).has_thumb, True)
    r = C['a'].get(GET)
    check('owner get 200 + png', (r.status_code, r['Content-Type'], r.content[:8]), [(200, 'image/png', b'\x89PNG\r\n\x1a\n')])
    check('private cache header', 'private' in r['Cache-Control'], True)
    check('nosniff header', r['X-Content-Type-Options'], 'nosniff')
    check('304 when unchanged', C['a'].get(GET, HTTP_IF_MODIFIED_SINCE=r['Last-Modified']).status_code, 304)
    check('other member cannot use the owner url', C['b'].get(GET).status_code, 404)

    # ---- validation (file must stay as it was) ----
    bad = [
        ('no prefix', url(p1, '')), ('jpeg prefix', url(p1, 'data:image/jpeg;base64,')),
        ('not base64', 'data:image/png;base64,@@@@'), ('not a png', url(b'GIF89a' + b'\x00' * 60)),
        ('png signature, no IHDR', url(b'\x89PNG\r\n\x1a\n' + b'\x00' * 60)),
        ('too wide', url(png(700, 10))), ('too tall', url(png(10, 500))),
        ('over 150 KB', url(p1 + b'0' * 160000)), ('empty', ''), ('number', 5), ('none', None),
    ]
    for label, value in bad:
        check(f'bad image 400: {label}', post('a', SAVE, {'image': value}).status_code, 400)
    check('missing key 400', post('a', SAVE, {}).status_code, 400)
    check('bad json 400', C['a'].post(SAVE, '{bad', content_type=JSON).status_code, 400)
    check('json list 400', C['a'].post(SAVE, json.dumps([1]), content_type=JSON).status_code, 400)
    check('file unchanged after bad uploads', disk(cid), p1)
    check('max size ok (640x400)', post('a', SAVE, {'image': url(png(640, 400))}).status_code, 200)
    p2 = png(color=(20, 120, 220))
    check('overwrite 200', post('a', SAVE, {'image': url(p2)}).status_code, 200)
    check('overwrite served', C['a'].get(GET).content, p2)
    check('no temp files left', [f for f in os.listdir(thumbs.folder()) if f.endswith('.tmp')], [[]])

    # ---- group view ----
    check('group get: member', C['b'].get(GGET).status_code, 200)
    check('group get: viewer', C['c'].get(GGET).status_code, 200)
    check('group get: owner', C['a'].get(GGET).status_code, 200)
    check('group get: outsider 404', C['d'].get(GGET).status_code, 404)
    check('group get: chart not shared there 404', C['b'].get(f'/group-chart-thumb/{gid}/{c2}').status_code, 404)
    check('group get: unknown chart 404', C['b'].get(f'/group-chart-thumb/{gid}/999999999').status_code, 404)
    check('group get: unknown group 404', C['b'].get(f'/group-chart-thumb/999999999/{cid}').status_code, 404)

    # ---- group save: view-only share ----
    p3 = png(color=(10, 160, 90))
    check('view share: member 403', post('b', GSAVE, {'image': url(p3)}).status_code, 403)
    check('view share: viewer 403', post('c', GSAVE, {'image': url(p3)}).status_code, 403)
    check('view share: outsider 404', post('d', GSAVE, {'image': url(p3)}).status_code, 404)
    check('view share: owner 200', post('a', GSAVE, {'image': url(p3)}).status_code, 200)
    check('owner via group saved', disk(cid), p3)
    check('not-shared chart 404', post('a', f'/group-chart-thumb-save/{gid}/{c2}', {'image': url(p3)}).status_code, 404)
    check('not-shared chart: no file', disk(c2), None)

    # ---- group save: edit share ----
    share.permission = 'edit'
    share.save()
    p4 = png(color=(250, 200, 10))
    check('edit share: viewer 403', post('c', GSAVE, {'image': url(p4)}).status_code, 403)
    check('edit share: member 200', post('b', GSAVE, {'image': url(p4)}).status_code, 200)
    check('member save stored', disk(cid), p4)
    check('edit share: admin 200', post('e', GSAVE, {'image': url(p3)}).status_code, 200)
    check('edit share: bad image 400', post('b', GSAVE, {'image': 'nope'}).status_code, 400)

    # ---- delete cleans up ----
    check('chart2 save for cleanup test', post('a', f'/chart-thumb-save/{c2}', {'image': url(p1)}).status_code, 200)
    check('chart2 file exists', thumbs.exists(c2), True)
    chart2.delete()
    check('chart delete removes picture', thumbs.exists(c2), False)
    check('other chart picture stays', thumbs.exists(cid), True)
finally:
    Group.objects.filter(name__startswith='ZZ thumbs').delete()
    User.objects.filter(username__startswith='zz_test_ct').delete()
    for chart_id in chart_ids:
        thumbs.remove(chart_id)

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f"\n{len(rows)} checks, {len(fails)} FAIL")

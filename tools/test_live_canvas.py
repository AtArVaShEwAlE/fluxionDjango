"""Phase 31A tests: live sources + live canvases API. Real DB, test users zz_test_lc* removed at the end."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from django.test import Client
from accounts.models import User
from datasets.models import Dataset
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


H = {'HTTP_HOST': 'localhost'}
PW = 'Tst-pass-12345'
User.objects.filter(username__startswith='zz_test_lc').delete()
U = {n: User.objects.create_user(f'zz_test_lc{n}', f'zz_lc{n}@example.com', PW) for n in 'abc'}

SAVE_S, SAVE_C = '/live-source-save', '/live-canvas-save'


def api_src(**kw):
    d = {'name': 'Coin', 'kind': 'api', 'url': 'https://api.coinbase.com/v2/prices/BTC-USD/spot',
         'label_path': 'timestamp', 'poll_seconds': 3,
         'value_fields': [{'name': 'price', 'path': 'data.amount'}]}
    d.update(kw)
    return d


def panel(source_id, field='price', chart_type='line', **kw):
    d = {'source_id': source_id, 'field': field, 'chart_type': chart_type, 'x': 0, 'y': 0, 'w': 6, 'h': 4}
    d.update(kw)
    return d


try:
    anon = Client(**H)
    A, B, Cc = Client(**H), Client(**H), Client(**H)
    A.force_login(U['a']); B.force_login(U['b']); Cc.force_login(U['c'])

    # ---- auth + methods ----
    check('anon sources', anon.get('/live-sources').status_code, 302)
    check('anon source save', post(anon, SAVE_S, api_src()).status_code, 302)
    check('anon canvas list', anon.get('/live-canvases').status_code, 302)
    check('anon canvas save', post(anon, SAVE_C, {'title': 'x'}).status_code, 302)
    check('anon canvas get', anon.get('/live-canvas/1').status_code, 302)
    check('GET on source save 405', A.get(SAVE_S).status_code, 405)
    check('POST on sources list 405', post(A, '/live-sources').status_code, 405)
    check('GET on source delete 405', A.get('/live-source-delete/1').status_code, 405)
    check('GET on canvas save 405', A.get(SAVE_C).status_code, 405)
    check('POST on canvas delete 405', post(A, '/live-canvas-delete/1').status_code, 405)
    check('invalid json', A.post(SAVE_S, 'nope', content_type='application/json').status_code, 400)
    check('json list', A.post(SAVE_S, '[1]', content_type='application/json').status_code, 400)
    check('empty list at start', js(A.get('/live-sources')).get('sources'), [[]])

    # ---- sources: create ----
    r = post(A, SAVE_S, api_src())
    check('api source ok', r.status_code, 200)
    s1 = js(r).get('source', {})
    check('source fields saved', (s1.get('kind'), s1.get('poll_seconds'), s1.get('value_fields')),
          [('api', 3, [{'name': 'price', 'path': 'data.amount'}])])
    r = post(A, SAVE_S, {'name': 'Demo', 'kind': 'sim'})
    s2 = js(r).get('source', {})
    check('sim source ok', r.status_code, 200)
    check('sim gets value field', s2.get('value_fields'), [[{'name': 'value', 'path': 'value'}]])
    check('list has 2', len(js(A.get('/live-sources')).get('sources', [])), 2)
    check('other user sees none', js(B.get('/live-sources')).get('sources'), [[]])
    check('duplicate name 409', post(A, SAVE_S, api_src()).status_code, 409)
    check('same name other user ok', post(B, SAVE_S, api_src()).status_code, 200)

    # ---- sources: validation ----
    bad = {
        'no name': api_src(name=''), 'name spaces': api_src(name='   '), 'name 81': api_src(name='n' * 81),
        'name not text': api_src(name=5), 'name control char': api_src(name='a\x00b'),
        'bad kind': api_src(kind='ftp'), 'missing kind': {'name': 'k'},
        'no url': api_src(name='n1', url=''), 'ftp url': api_src(name='n2', url='ftp://example.com/x'),
        'file url': api_src(name='n3', url='file:///etc/passwd'), 'no scheme': api_src(name='n4', url='example.com/x'),
        'no host': api_src(name='n5', url='http://'), 'js url': api_src(name='n6', url='javascript:alert(1)'),
        'creds in url': api_src(name='n7', url='https://user:pw@example.com/x'),
        'bad port': api_src(name='n8', url='http://example.com:99999/x'),
        'url 501': api_src(name='n9', url='https://example.com/' + 'a' * 490),
        'url not text': api_src(name='n10', url=['x']),
        'poll 0': api_src(name='p0', poll_seconds=0), 'poll 3601': api_src(name='p1', poll_seconds=3601),
        'poll bool': api_src(name='p2', poll_seconds=True), 'poll text': api_src(name='p3', poll_seconds='3'),
        'poll float': api_src(name='p4', poll_seconds=1.5),
        'no fields': api_src(name='f0', value_fields=[]), 'fields not list': api_src(name='f1', value_fields='x'),
        'field not object': api_src(name='f2', value_fields=['x']),
        'field no name': api_src(name='f3', value_fields=[{'path': 'a'}]),
        'field no path': api_src(name='f4', value_fields=[{'name': 'a'}]),
        'field dup name': api_src(name='f5', value_fields=[{'name': 'a', 'path': 'x'}, {'name': 'a', 'path': 'y'}]),
        '9 fields': api_src(name='f6', value_fields=[{'name': f'f{i}', 'path': 'x'} for i in range(9)]),
        'label path 201': api_src(name='l0', label_path='p' * 201),
    }
    for label, payload in bad.items():
        check('source refused: ' + label, post(A, SAVE_S, payload).status_code, 400)
    check('8 fields ok', post(A, SAVE_S, api_src(name='eight', value_fields=[{'name': f'f{i}', 'path': 'x'} for i in range(8)])).status_code, 200)
    check('poll 1 ok', post(A, SAVE_S, api_src(name='p-min', poll_seconds=1)).status_code, 200)
    check('poll 3600 ok', post(A, SAVE_S, api_src(name='p-max', poll_seconds=3600)).status_code, 200)
    check('label path optional', post(A, SAVE_S, api_src(name='nolabel', label_path='')).status_code, 200)
    check('localhost url saved (blocked at fetch time, 31B)', post(A, SAVE_S, api_src(name='local', url='http://127.0.0.1:8000/x')).status_code, 200)
    LiveSource.objects.filter(owner=U['a']).exclude(pk__in=[s1['id'], s2['id']]).delete()

    # ---- sources: dataset kind ----
    ds_a = Dataset.objects.create(owner=U['a'], filename='zz_lc_a.csv', original_filename='sales.csv', file_size=1,
                                  rows=3, columns=3, column_names=['day', 'sales', 'cost'])
    ds_b = Dataset.objects.create(owner=U['b'], filename='zz_lc_b.csv', original_filename='other.csv', file_size=1,
                                  rows=3, columns=2, column_names=['day', 'sales'])
    dsrc = lambda **kw: dict({'name': 'Sales', 'kind': 'dataset', 'dataset_id': ds_a.id, 'label_path': 'day',
                              'poll_seconds': 1, 'value_fields': [{'name': 'sales', 'path': 'sales'}]}, **kw)
    r = post(A, SAVE_S, dsrc())
    check('dataset source ok', r.status_code, 200)
    s3 = js(r).get('source', {})
    check('dataset name shown', (s3.get('dataset_name'), s3.get('dataset_missing')), [('sales.csv', False)])
    check('other user dataset refused', post(A, SAVE_S, dsrc(name='x1', dataset_id=ds_b.id)).status_code, 400)
    check('unknown dataset refused', post(A, SAVE_S, dsrc(name='x2', dataset_id=999999999)).status_code, 400)
    check('no dataset id refused', post(A, SAVE_S, {k: v for k, v in dsrc(name='x3').items() if k != 'dataset_id'}).status_code, 400)
    check('unknown label column', post(A, SAVE_S, dsrc(name='x4', label_path='nope')).status_code, 400)
    check('missing label column', post(A, SAVE_S, dsrc(name='x5', label_path='')).status_code, 400)
    check('unknown value column', post(A, SAVE_S, dsrc(name='x6', value_fields=[{'name': 'z', 'path': 'nope'}])).status_code, 400)
    check('two fields from dataset ok', post(A, SAVE_S, dsrc(name='two', value_fields=[{'name': 'sales', 'path': 'sales'}, {'name': 'cost', 'path': 'cost'}])).status_code, 200)
    LiveSource.objects.filter(owner=U['a'], name='two').delete()

    # ---- sources: update ----
    r = post(A, SAVE_S, api_src(id=s1['id'], name='Coin renamed', poll_seconds=5))
    check('update ok', (r.status_code, js(r).get('source', {}).get('name'), js(r).get('source', {}).get('poll_seconds')), [(200, 'Coin renamed', 5)])
    check('update keeps same id', js(r).get('source', {}).get('id'), s1['id'])
    check('update unknown id 404', post(A, SAVE_S, api_src(id=999999999)).status_code, 404)
    check('update other user source 404', post(B, SAVE_S, api_src(id=s1['id'], name='hijack')).status_code, 404)
    check('source name unchanged after hijack', LiveSource.objects.get(pk=s1['id']).name, 'Coin renamed')
    check('rename to taken name 409', post(A, SAVE_S, api_src(id=s1['id'], name='Demo')).status_code, 409)
    check('update id not a number', post(A, SAVE_S, api_src(id='1')).status_code, 400)
    check('keep own name on update ok', post(A, SAVE_S, api_src(id=s1['id'], name='Coin renamed')).status_code, 200)

    # ---- canvases: create ----
    check('canvas list empty', js(A.get('/live-canvases')).get('canvases'), [[]])
    r = post(A, SAVE_C, {'title': 'My canvas', 'settings': {'bg': 'white'},
                         'panels': [panel(s1['id'], chart_type='line'),
                                    panel(s1['id'], chart_type='gauge', x=6, w=6, title='Now'),
                                    panel(s2['id'], field='value', chart_type='bar', y=4, w=12, scheme='blue', max_points=50)]})
    check('canvas create ok', r.status_code, 200)
    cv = js(r).get('canvas', {})
    check('3 panels saved', len(cv.get('panels', [])), 3)
    check('one source, two chart types', sorted(p['chart_type'] for p in cv['panels'] if p['source_id'] == s1['id']), [['gauge', 'line']])
    check('panel fields kept', (cv['panels'][2]['scheme'], cv['panels'][2]['max_points'], cv['panels'][2]['w']), [('blue', 50, 12)])
    check('panel order kept', [p['chart_type'] for p in cv['panels']], [['line', 'gauge', 'bar']])
    check('settings kept', cv.get('settings'), [{'bg': 'white'}])
    r = A.get(f"/live-canvas/{cv['id']}")
    check('canvas get ok', r.status_code, 200)
    check('canvas get has used sources', sorted(s['id'] for s in js(r).get('sources', [])), [sorted([s1['id'], s2['id']])])
    check('canvas list 1 with count', [(c['title'], c['panels_count']) for c in js(A.get('/live-canvases')).get('canvases', [])], [[('My canvas', 3)]])
    check('sources list shows panel counts', sorted(s['panels_count'] for s in js(A.get('/live-sources')).get('sources', [])), [[0, 1, 2]])

    # ---- canvases: update replaces panels ----
    r = post(A, SAVE_C, {'id': cv['id'], 'title': 'Renamed', 'panels': [panel(s2['id'], field='value', chart_type='area')]})
    check('canvas update ok', r.status_code, 200)
    check('panels replaced', (js(r)['canvas']['title'], [p['chart_type'] for p in js(r)['canvas']['panels']]), [('Renamed', ['area'])])
    check('old panels gone from db', LivePanel.objects.filter(canvas_id=cv['id']).count(), 1)
    check('still one canvas', LiveCanvas.objects.filter(owner=U['a']).count(), 1)
    check('no panels allowed', post(A, SAVE_C, {'id': cv['id'], 'title': 'Empty'}).status_code, 200)
    check('panels list empty after', LivePanel.objects.filter(canvas_id=cv['id']).count(), 0)

    # ---- canvases: ownership ----
    check('other user get 404', B.get(f"/live-canvas/{cv['id']}").status_code, 404)
    check('other user update 404', post(B, SAVE_C, {'id': cv['id'], 'title': 'hijack'}).status_code, 404)
    check('other user delete 404', B.delete(f"/live-canvas-delete/{cv['id']}").status_code, 404)
    check('title unchanged', LiveCanvas.objects.get(pk=cv['id']).title, 'Empty')
    check('other user canvas list empty', js(B.get('/live-canvases')).get('canvases'), [[]])
    check('panel with other user source refused', post(B, SAVE_C, {'title': 'x', 'panels': [panel(s1['id'])]}).status_code, 400)
    check('unknown canvas 404', A.get('/live-canvas/999999999').status_code, 404)

    # ---- canvases: validation ----
    P = lambda **kw: post(A, SAVE_C, {'title': 'v', 'panels': [panel(s1['id'], **kw)]}).status_code
    check('no title', post(A, SAVE_C, {'panels': []}).status_code, 400)
    check('title spaces', post(A, SAVE_C, {'title': '  '}).status_code, 400)
    check('title 121', post(A, SAVE_C, {'title': 't' * 121}).status_code, 400)
    check('settings not object', post(A, SAVE_C, {'title': 'v', 'settings': []}).status_code, 400)
    check('settings too large', post(A, SAVE_C, {'title': 'v', 'settings': {'k': 'x' * 2500}}).status_code, 400)
    check('panels not list', post(A, SAVE_C, {'title': 'v', 'panels': 'x'}).status_code, 400)
    check('panel not object', post(A, SAVE_C, {'title': 'v', 'panels': [5]}).status_code, 400)
    check('unknown source', post(A, SAVE_C, {'title': 'v', 'panels': [panel(999999999)]}).status_code, 400)
    check('source id as text', post(A, SAVE_C, {'title': 'v', 'panels': [panel(str(s1['id']))]}).status_code, 400)
    check('unknown field', P(field='nope'), 400)
    check('unknown chart type', P(chart_type='3d-pie'), 400)
    check('missing chart type', post(A, SAVE_C, {'title': 'v', 'panels': [{'source_id': s1['id'], 'field': 'price'}]}).status_code, 400)
    check('unknown scheme', P(scheme='neon'), 400)
    check('panel title 121', P(title='t' * 121), 400)
    check('max_points 4', P(max_points=4), 400)
    check('max_points 101', P(max_points=101), 400)
    check('max_points 5 ok', P(max_points=5), 200)
    check('max_points 100 ok', P(max_points=100), 200)
    check('options not object', P(options=[1]), 400)
    check('options too large', P(options={'k': 'x' * 2500}), 400)
    check('x too big', P(x=12), 400)
    check('x negative', P(x=-1), 400)
    check('w zero', P(w=0), 400)
    check('x + w over 12', P(x=8, w=6), 400)
    check('x + w exactly 12 ok', P(x=6, w=6), 200)
    check('h zero', P(h=0), 400)
    check('h 13', P(h=13), 400)
    check('y 201', P(y=201), 400)
    check('x as float', P(x=1.5), 400)
    check('x as bool', P(x=True), 400)
    many = [panel(s1['id'], x=0, w=3, y=i) for i in range(13)]
    check('13 panels refused', post(A, SAVE_C, {'title': 'v', 'panels': many}).status_code, 400)
    check('12 panels ok', post(A, SAVE_C, {'title': 'v', 'panels': many[:12]}).status_code, 200)
    extra = [LiveSource.objects.create(owner=U['a'], name=f'extra{i}', kind='sim',
                                       value_fields=[{'name': 'value', 'path': 'value'}]) for i in range(6)]
    six = [panel(s.id, field='value') for s in extra]
    check('6 sources on one canvas ok', post(A, SAVE_C, {'title': 'six', 'panels': six}).status_code, 200)
    check('7 sources on one canvas refused', post(A, SAVE_C, {'title': 'seven', 'panels': six + [panel(s2['id'], field='value')]}).status_code, 400)
    check('failed save left nothing', LiveCanvas.objects.filter(title='seven').count(), 0)
    check('failed update keeps old panels', (post(A, SAVE_C, {'id': cv['id'], 'title': 'keep', 'panels': [panel(s2['id'], field='value')]}).status_code,
                                              post(A, SAVE_C, {'id': cv['id'], 'title': 'broken', 'panels': [panel(s2['id'], field='nope')]}).status_code,
                                              LivePanel.objects.filter(canvas_id=cv['id']).count(), LiveCanvas.objects.get(pk=cv['id']).title),
          [(200, 400, 1, 'keep')])
    LiveCanvas.objects.filter(owner=U['a']).exclude(pk=cv['id']).delete()
    LiveSource.objects.filter(owner=U['a'], name__startswith='extra').delete()

    # ---- sources in use ----
    post(A, SAVE_C, {'id': cv['id'], 'title': 'keep', 'panels': [panel(s2['id'], field='value'), panel(s3['id'], field='sales', chart_type='bar')]})
    check('delete used source 409', A.delete(f"/live-source-delete/{s2['id']}").status_code, 409)
    check('used source still there', LiveSource.objects.filter(pk=s2['id']).exists(), True)
    check('remove used field 409', post(A, SAVE_S, dsrc(id=s3['id'], value_fields=[{'name': 'cost', 'path': 'cost'}])).status_code, 409)
    check('add field keeps used one ok', post(A, SAVE_S, dsrc(id=s3['id'], value_fields=[{'name': 'sales', 'path': 'sales'}, {'name': 'cost', 'path': 'cost'}])).status_code, 200)
    check('other user delete source 404', B.delete(f"/live-source-delete/{s2['id']}").status_code, 404)
    ds_a.delete()
    r = js(A.get(f"/live-canvas/{cv['id']}"))
    src3 = [s for s in r.get('sources', []) if s['id'] == s3['id']]
    check('dataset deleted: source marked missing', (len(src3), src3[0]['dataset_missing'] if src3 else None), [(1, True)])
    check('dataset deleted: panels kept', len(r['canvas']['panels']), 2)

    # ---- canvas delete cascades, then source can go ----
    check('delete canvas ok', A.delete(f"/live-canvas-delete/{cv['id']}").status_code, 200)
    check('panels gone with canvas', LivePanel.objects.filter(canvas_id=cv['id']).count(), 0)
    check('canvas gone', A.get(f"/live-canvas/{cv['id']}").status_code, 404)
    check('delete free source ok', A.delete(f"/live-source-delete/{s2['id']}").status_code, 200)
    check('source gone', LiveSource.objects.filter(pk=s2['id']).exists(), False)
    check('delete unknown source 404', A.delete('/live-source-delete/999999999').status_code, 404)
    check('other source untouched', LiveSource.objects.filter(pk=s1['id']).exists(), True)

    # ---- caps ----
    LiveSource.objects.bulk_create([LiveSource(owner=U['c'], name=f'cap{i}', kind='sim',
                                               value_fields=[{'name': 'value', 'path': 'value'}]) for i in range(20)])
    check('21st source refused 409', post(Cc, SAVE_S, {'name': 'one too many', 'kind': 'sim'}).status_code, 409)
    check('editing at the cap still ok', post(Cc, SAVE_S, {'id': LiveSource.objects.filter(owner=U['c']).first().id, 'name': 'renamed at cap', 'kind': 'sim'}).status_code, 200)
    LiveCanvas.objects.bulk_create([LiveCanvas(owner=U['c'], title=f'c{i}') for i in range(30)])
    check('31st canvas refused 409', post(Cc, SAVE_C, {'title': 'one too many'}).status_code, 409)
    check('editing canvas at the cap ok', post(Cc, SAVE_C, {'id': LiveCanvas.objects.filter(owner=U['c']).first().id, 'title': 'renamed'}).status_code, 200)

    # ---- user delete cascades (panels protect sources, but both go together) ----
    post(B, SAVE_C, {'title': 'b canvas', 'panels': [panel(js(B.get('/live-sources'))['sources'][0]['id'])]})
    uid = U['b'].id
    U['b'].delete()
    check('user delete removes sources', LiveSource.objects.filter(owner_id=uid).count(), 0)
    check('user delete removes canvases + panels', (LiveCanvas.objects.filter(owner_id=uid).count(), LivePanel.objects.filter(canvas__owner_id=uid).count()), [(0, 0)])
finally:
    User.objects.filter(username__startswith='zz_test_lc').delete()

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f"\n{len(rows)} checks, {len(fails)} FAIL")

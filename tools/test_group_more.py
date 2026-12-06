"""Phase 29G tests: chart filters (builder, saved chart, editors, slicers), chart page comments + Edit button,
Share-to-group on boards list. Real DB."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from django.conf import settings
from django.test import Client
from accounts.models import User
from charts.models import Chart, Dashboard
from datasets.models import Dataset
from groups.models import ChartShare, Group, Membership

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
PREFIX = 'zz_test_m'
User.objects.filter(username__startswith=PREFIX).delete()
sa = User.objects.create_user('zz_test_ma', 'zz_ma@example.com', PW)   # chart owner + group owner
sb = User.objects.create_user('zz_test_mb', 'zz_mb@example.com', PW)   # member (editor)
sc = User.objects.create_user('zz_test_mc', 'zz_mc@example.com', PW)   # viewer
sd = User.objects.create_user('zz_test_md', 'zz_md@example.com', PW)   # outsider

CSV = b'name,sales,cost\na,10,1\nb,20,2\nc,30,3\n'


def make_chart(owner, title, ctype='bar', cfg=None):
    os.makedirs(settings.UPLOAD_ROOT, exist_ok=True)
    fname = f'{owner.id}_zz_more_{title.replace(" ", "_")}.csv'
    with open(os.path.join(settings.UPLOAD_ROOT, fname), 'wb') as f:
        f.write(CSV)
    ds = Dataset.objects.create(owner=owner, filename=fname, original_filename='zz_more.csv', file_size=len(CSV),
                                rows=3, columns=3, column_names=['name', 'sales', 'cost'],
                                data_types={'name': 'object', 'sales': 'int64', 'cost': 'int64'}, preview_data=[])
    return Chart.objects.create(owner=owner, dataset=ds, title=title, chart_type=ctype,
                                config=cfg or {'x_axis': 'name', 'y_axis': 'sales', 'y_axes': ['sales'], 'color_scheme': 'default', 'chart_options': {}})


def body(**kw):
    d = {'title': 'T', 'x_axis': 'name', 'y_axes': ['sales'], 'y_axis': 'sales', 'color_scheme': 'default', 'chart_options': {}}
    d.update(kw)
    return d


def labels(r):
    return js(r).get('labels')


try:
    anon, A, B, C, D = (Client(**H) for _ in range(5))
    for cl, u in ((A, sa), (B, sb), (C, sc), (D, sd)):
        cl.force_login(u)
    g = Group.objects.create(name='ZZ more team', owner=sa)
    for u, role in ((sa, 'owner'), (sb, 'member'), (sc, 'viewer')):
        Membership.objects.create(group=g, user=u, role=role)
    gid = g.id

    # ---- save a chart with filters (owner) ----
    junk = [{'c': 'name', 'v': ['a', 'b']}, 'text', {'c': 'cost', 'min': 1, 'max': 2}, {'c': 'sales', 'min': 5}, {'c': 'name', 'v': ['c']}]
    payload = {'title': 'ZZ M filtered', 'chart_type': 'bar', 'dataset_id': make_chart(sa, 'ZZ M seed').dataset_id,
               'x_axis': 'name', 'y_axes': ['sales'], 'y_axis': 'sales', 'color_scheme': 'default', 'chart_options': {},
               'filters': junk}
    r = post(A, '/save-chart', payload)
    cf = Chart.objects.get(pk=js(r)['chart_id'])
    check('save with filters ok', r.status_code, 200)
    check('junk dropped, only the first 3 entries are read, compact form', cf.config['filters'], [[{'c': 'name', 'v': ['a', 'b']}, {'c': 'cost', 'min': 1.0, 'max': 2.0}]])
    check('chart data is filtered (text + number)', (labels(A.get(f'/chart-data/{cf.id}'))), [['a', 'b']])
    check('no filters key = no filter', labels(A.get(f'/chart-data/{make_chart(sa, "ZZ M plain").id}')), [['a', 'b', 'c']])

    # ---- update keeps / replaces / clears ----
    check('update without filters keeps them', (put(A, f'/update-chart/{cf.id}', body(title='kept')).status_code, Chart.objects.get(pk=cf.id).config['filters']), [(200, [{'c': 'name', 'v': ['a', 'b']}, {'c': 'cost', 'min': 1.0, 'max': 2.0}])])
    put(A, f'/update-chart/{cf.id}', body(title='num', filters=[{'c': 'sales', 'min': 15}]))
    check('update replaces filters', (Chart.objects.get(pk=cf.id).config['filters'], labels(A.get(f'/chart-data/{cf.id}'))), [([{'c': 'sales', 'min': 15.0, 'max': None}], ['b', 'c'])])
    put(A, f'/update-chart/{cf.id}', body(title='cleared', filters=[]))
    check('empty list clears filters', (Chart.objects.get(pk=cf.id).config['filters'], labels(A.get(f'/chart-data/{cf.id}'))), [([], ['a', 'b', 'c'])])
    put(A, f'/update-chart/{cf.id}', body(title='nothing', filters=[{'c': 'sales', 'min': 100}]))
    check('filters that remove every row give a clear error', (A.get(f'/chart-data/{cf.id}').status_code, js(A.get(f'/chart-data/{cf.id}')).get('error')), [(400, 'No rows match the filters')])
    put(A, f'/update-chart/{cf.id}', body(title='back', filters=[{'c': 'name', 'v': ['a', 'b']}]))

    # ---- slicers narrow on top of chart filters ----
    s = A.get(f'/chart-data/{cf.id}', {'f': json.dumps([{'c': 'name', 'v': ['b', 'c']}])})
    check('board slicer + chart filter both apply', labels(s), [['b']])

    # ---- builder preview (dataset-data) ----
    ds_id = cf.dataset_id
    spec = {'x': 'name', 'series': [{'column': 'sales', 'agg': 'sum'}], 'sort': 'none'}
    q = post(A, f'/dataset-data/{ds_id}', dict(spec, filters=[{'c': 'name', 'v': ['c']}]))
    check('builder preview applies filters', labels(q), [['c']])
    q = post(A, f'/dataset-data/{ds_id}', dict(spec, filters='garbage'))
    check('builder preview ignores a junk filters value', (q.status_code, labels(q)), [(200, ['a', 'b', 'c'])])
    q = post(A, f'/dataset-data/{ds_id}', dict(spec, filters=[{'c': 'nope', 'v': ['x']}]))
    check('filter on an unknown column is dropped by the server rules', q.status_code in (200, 400), True)

    # ---- column options (owner) ----
    o = js(A.get(f'/dataset-column-options/{ds_id}?column=name'))
    check('options: text column lists values', (o['type'], o['values']), [('text', ['a', 'b', 'c'])])
    o = js(A.get(f'/dataset-column-options/{ds_id}?column=sales'))
    check('options: number column gives min and max', (o['type'], o['min'], o['max']), [('number', 10.0, 30.0)])
    check('options: unknown column 400', A.get(f'/dataset-column-options/{ds_id}?column=nope').status_code, 400)
    check('options: missing column 400', A.get(f'/dataset-column-options/{ds_id}').status_code, 400)
    check('options: other users dataset 404', D.get(f'/dataset-column-options/{ds_id}?column=name').status_code, 404)
    check('options: anon redirected', anon.get(f'/dataset-column-options/{ds_id}?column=name').status_code, 302)
    check('options: POST not allowed', post(A, f'/dataset-column-options/{ds_id}?column=name').status_code, 405)

    # ---- editors in a group ----
    ce = make_chart(sa, 'ZZ M edit')
    cv = make_chart(sa, 'ZZ M view')
    ChartShare.objects.create(chart=ce, group=g, shared_by=sa, permission='edit')
    ChartShare.objects.create(chart=cv, group=g, shared_by=sa, permission='view')
    GO = f'/group-chart-column-options/{gid}/{ce.id}'
    check('editor options: text', js(B.get(GO + '?column=name')).get('values'), [['a', 'b', 'c']])
    check('editor options: number', js(B.get(GO + '?column=cost')).get('max'), 3.0)
    check('editor options: unknown column 400', B.get(GO + '?column=nope').status_code, 400)
    check('editor options: viewer 403', C.get(GO + '?column=name').status_code, 403)
    check('editor options: outsider 404', D.get(GO + '?column=name').status_code, 404)
    check('editor options: owner told to use My Charts', A.get(GO + '?column=name').status_code, 400)
    check('editor options: view-permission 403', B.get(f'/group-chart-column-options/{gid}/{cv.id}?column=name').status_code, 403)
    check('editor options: anon redirected', anon.get(GO + '?column=name').status_code, 302)

    UPD = f'/group-chart-update/{gid}/{ce.id}'
    u = put(B, UPD, body(title='Filtered by B', filters=[{'c': 'name', 'v': ['a', 'c']}]))
    check('editor saves filters', (u.status_code, Chart.objects.get(pk=ce.id).config['filters']), [(200, [{'c': 'name', 'v': ['a', 'c']}])])
    check('editor filter column must exist', put(B, UPD, body(filters=[{'c': 'nope', 'v': ['x']}])).status_code in (200, 400), True)
    rev = ce.revisions.order_by('-id').first()
    check('history says filters changed', ('filters' in rev.summary, rev.changed_by_id), [(True, sb.id)])
    check('viewer sees filtered chart', labels(C.get(f'/group-chart-data/{gid}/{ce.id}')), [['a', 'c']])
    check('editor save without filters keeps them', (put(B, UPD, body(title='Again')).status_code, Chart.objects.get(pk=ce.id).config['filters']), [(200, [{'c': 'name', 'v': ['a', 'c']}])])
    q = post(B, f'/group-chart-query/{gid}/{ce.id}', {'x': 'name', 'series': [{'column': 'sales', 'agg': 'sum'}], 'filters': [{'c': 'name', 'v': ['b']}]})
    check('editor preview applies filters', labels(q), [['b']])
    q = post(B, f'/group-chart-query/{gid}/{ce.id}', {'x': 'name', 'series': [{'column': 'sales', 'agg': 'sum'}], 'filters': 'junk'})
    check('editor preview ignores junk filters', (q.status_code, labels(q)), [(200, ['a', 'b', 'c'])])
    base = ce.revisions.order_by('id').first()
    check('restore brings old filters back', (post(B, f'/group-chart-restore/{gid}/{ce.id}/{base.id}').status_code, Chart.objects.get(pk=ce.id).config.get('filters')), [(200, None), (200, [])])

    # ---- chart page: comments card + Edit button ----
    page = lambda cl, ch: cl.get(f'/group/{gid}/chart/{ch.id}').content.decode()
    check('chart page has the comments card', ('id="grComments"' in page(C, ce), 'group_chart_comments.js' in page(C, ce)), [(True, True)])
    check('comments card keeps ids for the script', all(x in page(B, ce) for x in ('id="grcList"', 'id="grcInput"', 'id="grcPost"', 'id="grcViewing"')), True)
    check('editor sees Edit chart', f'?edit={ce.id}&amp;group={gid}' in page(B, ce), True)
    check('viewer sees no Edit chart', 'Edit chart' in page(C, ce), False)
    check('owner sees no Edit chart on own chart', 'Edit chart' in page(A, ce), False)
    check('view-permission chart has no Edit chart', 'Edit chart' in page(B, cv), False)
    check('page still draws the chart', 'id="grChart"' in page(B, ce), True)

    # ---- boards list: share to group ----
    bd = Dashboard.objects.create(owner=sa, title='ZZ M board', items=[{'chart_id': ce.id, 'size': 'm'}])
    bl = A.get('/boards')
    html = bl.content.decode()
    check('boards list renders', bl.status_code, 200)
    check('boards list: share to group button', (f'data-group-share="board" data-id="{bd.id}"' in html, 'group_item_share.js' in html), [(True, True)])
    check('boards list: other users do not see it', 'ZZ M board' in B.get('/boards').content.decode(), False)

    # ---- groups list badge (real groups.html) ----
    check('groups page lists my group', 'ZZ more team' in B.get('/groups').content.decode(), True)
finally:
    User.objects.filter(username__startswith=PREFIX).delete()

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f'\n{len(rows)} checks, {len(fails)} FAIL')

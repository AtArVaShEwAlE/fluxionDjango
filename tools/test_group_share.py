"""Phase 29B tests: charts shared to groups (view / copy / edit), copy makes independent data. Real DB."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from django.conf import settings
from django.test import Client
from accounts.models import User
from charts.models import Chart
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


H = {'HTTP_HOST': 'localhost'}
PW = 'Tst-pass-12345'
PREFIX = 'zz_test_s'
User.objects.filter(username__startswith=PREFIX).delete()
sa = User.objects.create_user('zz_test_sa', 'zz_sa@example.com', PW)   # chart owner, group owner
sb = User.objects.create_user('zz_test_sb', 'zz_sb@example.com', PW)   # member
sc = User.objects.create_user('zz_test_sc', 'zz_sc@example.com', PW)   # viewer
sd = User.objects.create_user('zz_test_sd', 'zz_sd@example.com', PW)   # outsider
se = User.objects.create_user('zz_test_se', 'zz_se@example.com', PW)   # admin

CSV = b'name,sales,cost\na,10,1\nb,20,2\nc,30,3\n'


def make_chart(owner, title):
    os.makedirs(settings.UPLOAD_ROOT, exist_ok=True)
    fname = f'{owner.id}_zz_share_{title.replace(" ", "_")}.csv'
    with open(os.path.join(settings.UPLOAD_ROOT, fname), 'wb') as f:
        f.write(CSV)
    ds = Dataset.objects.create(owner=owner, filename=fname, original_filename='zz_share.csv', file_size=len(CSV),
                                rows=3, columns=3, column_names=['name', 'sales', 'cost'],
                                data_types={'name': 'object', 'sales': 'int64', 'cost': 'int64'}, preview_data=[])
    return Chart.objects.create(owner=owner, dataset=ds, title=title, chart_type='bar',
                                config={'x_axis': 'name', 'y_axis': 'sales', 'color_scheme': 'default', 'chart_options': {}})


try:
    anon, A, B, C, D, E = (Client(**H) for _ in range(6))
    for cl, u in ((A, sa), (B, sb), (C, sc), (D, sd), (E, se)):
        cl.force_login(u)

    g = Group.objects.create(name='ZZ share team', owner=sa)
    for u, role in ((sa, 'owner'), (sb, 'member'), (sc, 'viewer'), (se, 'admin')):
        Membership.objects.create(group=g, user=u, role=role)
    g2 = Group.objects.create(name='ZZ other team', owner=sd)
    Membership.objects.create(group=g2, user=sd, role='owner')

    ca = make_chart(sa, 'ZZ A chart')
    cb = make_chart(sb, 'ZZ B chart')
    cc = make_chart(sc, 'ZZ C chart')
    cd = make_chart(sd, 'ZZ D chart')

    # ---- anonymous ----
    check('anon options', anon.get(f'/chart-group-shares/{ca.id}').status_code, 302)
    check('anon share', post(anon, f'/share-chart-group/{ca.id}', {'group_id': g.id}).status_code, 302)
    check('anon group chart page', anon.get(f'/group/{g.id}/chart/{ca.id}').status_code, 302)
    check('anon group chart data', anon.get(f'/group-chart-data/{g.id}/{ca.id}').status_code, 302)

    # ---- options ----
    r = A.get(f'/chart-group-shares/{ca.id}')
    check('owner options 200', r.status_code, 200)
    check('options lists only my groups', [x['name'] for x in js(r).get('groups', [])], [['ZZ share team']])
    check('options not shared yet', js(r).get('groups', [{}])[0].get('permission'), None)
    check('other user options 404', B.get(f'/chart-group-shares/{ca.id}').status_code, 404)

    # ---- share rules ----
    check('share bad permission', post(A, f'/share-chart-group/{ca.id}', {'group_id': g.id, 'permission': 'root'}).status_code, 400)
    check('share non-str permission', post(A, f'/share-chart-group/{ca.id}', {'group_id': g.id, 'permission': ['view']}).status_code, 400)
    check('share no group', post(A, f'/share-chart-group/{ca.id}', {}).status_code, 400)
    check('share to group I am not in', post(A, f'/share-chart-group/{ca.id}', {'group_id': g2.id}).status_code, 404)
    check('share someone elses chart', post(B, f'/share-chart-group/{ca.id}', {'group_id': g.id}).status_code, 404)
    check('viewer cannot share', post(C, f'/share-chart-group/{cc.id}', {'group_id': g.id}).status_code, 403)
    check('bool group id refused', post(A, f'/share-chart-group/{ca.id}', {'group_id': True}).status_code, 400)
    check('invalid json', A.post(f'/share-chart-group/{ca.id}', 'x', content_type='application/json').status_code, 400)
    check('nothing shared yet', ChartShare.objects.filter(group=g).count(), 0)

    # not shared -> nobody sees it, not even members
    check('member sees unshared chart page', B.get(f'/group/{g.id}/chart/{ca.id}').status_code, 404)
    check('member gets unshared chart data', B.get(f'/group-chart-data/{g.id}/{ca.id}').status_code, 404)

    # ---- share as view (default) ----
    r = post(A, f'/share-chart-group/{ca.id}', {'group_id': g.id})
    check('share default ok', r.status_code, 200)
    check('default permission is view', js(r).get('permission'), 'view')
    check('share created flag', js(r).get('created'), True)
    check('one share row', ChartShare.objects.filter(chart=ca, group=g).count(), 1)
    share = ChartShare.objects.get(chart=ca, group=g)
    check('options shows permission', [x['permission'] for x in js(A.get(f'/chart-group-shares/{ca.id}')).get('groups', [])], [['view']])

    page = B.get(f'/group/{g.id}/chart/{ca.id}')
    check('member sees page', page.status_code, 200)
    check('page shows title', 'ZZ A chart' in page.content.decode(), True)
    check('view: no copy button', 'id="grCopyBtn"' in page.content.decode(), False)
    r = B.get(f'/group-chart-data/{g.id}/{ca.id}')
    check('member gets data', (r.status_code, js(r).get('success')), [(200, True)])
    check('viewer role sees page', C.get(f'/group/{g.id}/chart/{ca.id}').status_code, 200)
    check('admin sees page', E.get(f'/group/{g.id}/chart/{ca.id}').status_code, 200)
    check('owner sees own page', A.get(f'/group/{g.id}/chart/{ca.id}').status_code, 200)
    check('outsider page 404', D.get(f'/group/{g.id}/chart/{ca.id}').status_code, 404)
    check('outsider data 404', D.get(f'/group-chart-data/{g.id}/{ca.id}').status_code, 404)
    check('wrong group id 404', B.get(f'/group/{g2.id}/chart/{ca.id}').status_code, 404)
    check('member group page lists share', 'ZZ A chart' in B.get(f'/group/{g.id}').content.decode(), True)
    check('outsider group page 404', D.get(f'/group/{g.id}').status_code, 404)
    check('data has no raw rows', 'cost' not in json.dumps(js(B.get(f'/group-chart-data/{g.id}/{ca.id}'))), True)

    # ---- copy rules (view) ----
    check('copy with view refused', post(B, f'/group-chart-copy/{g.id}/{ca.id}').status_code, 403)
    check('copy count unchanged', Chart.objects.filter(owner=sb).count(), 1)

    # ---- edit permission saved, copy still refused ----
    r = post(A, f'/share-chart-group/{ca.id}', {'group_id': g.id, 'permission': 'edit'})
    check('update to edit', (r.status_code, js(r).get('created')), [(200, False)])
    check('still one share row', ChartShare.objects.filter(chart=ca, group=g).count(), 1)
    check('copy with edit refused', post(B, f'/group-chart-copy/{g.id}/{ca.id}').status_code, 403)

    # ---- copy permission ----
    check('update to copy', post(A, f'/share-chart-group/{ca.id}', {'group_id': g.id, 'permission': 'copy'}).status_code, 200)
    check('page shows copy button for member', 'id="grCopyBtn"' in B.get(f'/group/{g.id}/chart/{ca.id}').content.decode(), True)
    check('owner page has no copy button', 'id="grCopyBtn"' in A.get(f'/group/{g.id}/chart/{ca.id}').content.decode(), False)
    check('viewer page has no copy button', 'id="grCopyBtn"' in C.get(f'/group/{g.id}/chart/{ca.id}').content.decode(), False)
    check('viewer copy refused', post(C, f'/group-chart-copy/{g.id}/{ca.id}').status_code, 403)
    check('owner copy own chart refused', post(A, f'/group-chart-copy/{g.id}/{ca.id}').status_code, 400)
    check('outsider copy 404', post(D, f'/group-chart-copy/{g.id}/{ca.id}').status_code, 404)
    before_ds = Dataset.objects.filter(owner=sb).count()
    r = post(B, f'/group-chart-copy/{g.id}/{ca.id}')
    check('member copy ok', r.status_code, 200)
    mine = Chart.objects.filter(owner=sb, title='ZZ A chart (copy)').first()
    check('copy chart exists', mine is not None, True)
    if mine:
        check('copy owned by member', mine.owner_id, sb.id)
        check('copy has own dataset', mine.dataset_id != ca.dataset_id and mine.dataset.owner_id == sb.id, True)
        check('copy dataset file exists', os.path.exists(os.path.join(settings.UPLOAD_ROOT, mine.dataset.filename)), True)
        check('copy file name differs', mine.dataset.filename != ca.dataset.filename, True)
        check('copy config equal', mine.config, ca.config)
        check('dataset count +1', Dataset.objects.filter(owner=sb).count(), before_ds + 1)
        check('copy chart data works for member', js(B.get(f'/chart-data/{mine.id}')).get('success'), True)
        check('copy is not shared anywhere', ChartShare.objects.filter(chart=mine).count(), 0)
        check('owner does not see the copy', Chart.objects.filter(owner=sa, title='ZZ A chart (copy)').count(), 0)

    # ---- group page controls ----
    body = B.get(f'/group/{g.id}').content.decode()
    check('group page: member sees copy action', 'data-act="copy-chart"' in body, True)
    check('group page: member cannot remove others share', 'data-act="unshare-chart"' in body, False)
    check('group page: admin sees remove', 'data-act="unshare-chart"' in E.get(f'/group/{g.id}').content.decode(), True)
    check('group page: owner of chart sees remove', 'data-act="unshare-chart"' in A.get(f'/group/{g.id}').content.decode(), True)
    check('member cannot remove share', post(B, f'/group-share-remove/{g.id}/{share.id}').status_code, 403)
    check('outsider remove 404', post(D, f'/group-share-remove/{g.id}/{share.id}').status_code, 404)
    check('remove unknown share', post(A, f'/group-share-remove/{g.id}/99999999').status_code, 404)

    # ---- unshare ----
    check('unshare not shared group', post(A, f'/unshare-chart-group/{ca.id}', {'group_id': g2.id}).status_code, 404)
    check('unshare by non-owner', post(B, f'/unshare-chart-group/{ca.id}', {'group_id': g.id}).status_code, 404)
    check('owner unshares', post(A, f'/unshare-chart-group/{ca.id}', {'group_id': g.id}).status_code, 200)
    check('member page 404 after unshare', B.get(f'/group/{g.id}/chart/{ca.id}').status_code, 404)
    check('member data 404 after unshare', B.get(f'/group-chart-data/{g.id}/{ca.id}').status_code, 404)
    check('copy survives unshare (chart)', Chart.objects.filter(pk=mine.id).exists() if mine else True, True)
    check('copy survives unshare (data)', js(B.get(f'/chart-data/{mine.id}')).get('success') if mine else True, True)

    # admin removes a share
    post(A, f'/share-chart-group/{ca.id}', {'group_id': g.id, 'permission': 'view'})
    sh = ChartShare.objects.get(chart=ca, group=g)
    check('admin removes share', post(E, f'/group-share-remove/{g.id}/{sh.id}').status_code, 200)
    check('share gone', ChartShare.objects.filter(pk=sh.id).exists(), False)

    # ---- member shares own chart ----
    check('member shares own chart', post(B, f'/share-chart-group/{cb.id}', {'group_id': g.id, 'permission': 'view'}).status_code, 200)
    check('owner can open member chart', A.get(f'/group/{g.id}/chart/{cb.id}').status_code, 200)
    post(A, f'/share-chart-group/{ca.id}', {'group_id': g.id, 'permission': 'view'})
    check('member leaves', post(B, f'/leave-group/{g.id}').status_code, 200)
    check('leaving drops my shares', ChartShare.objects.filter(chart=cb).count(), 0)
    check('leaving keeps others shares', ChartShare.objects.filter(chart=ca).count(), 1)
    check('left member loses access', B.get(f'/group/{g.id}/chart/{ca.id}').status_code, 404)
    Membership.objects.create(group=g, user=sb, role='member')
    post(B, f'/share-chart-group/{cb.id}', {'group_id': g.id})
    check('admin removes member', E.delete(f'/group-member-remove/{g.id}/{sb.id}').status_code, 200)
    check('removed member shares dropped', ChartShare.objects.filter(chart=cb).count(), 0)

    # ---- chart delete and group delete cascade ----
    post(A, f'/share-chart-group/{ca.id}', {'group_id': g.id})
    ca_id = ca.id
    ca.delete()
    check('chart delete drops share', ChartShare.objects.filter(chart_id=ca_id).count(), 0)
    ce = make_chart(sa, 'ZZ E chart')
    post(A, f'/share-chart-group/{ce.id}', {'group_id': g.id})
    check('share before group delete', ChartShare.objects.filter(group=g).count(), 1)
    check('owner deletes group', A.delete(f'/delete-group/{g.id}').status_code, 200)
    check('group delete drops shares', ChartShare.objects.filter(chart=ce).count(), 0)
    check('group delete keeps chart', Chart.objects.filter(pk=ce.id).exists(), True)
finally:
    User.objects.filter(username__startswith=PREFIX).delete()

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f"\n{len(rows)} checks, {len(fails)} FAIL")
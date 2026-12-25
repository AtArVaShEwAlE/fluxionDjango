"""Two-user permission test. Owner A makes one of everything. Intruder B (no rights) and a visitor
call EVERY route with A's ids, and open every WebSocket. A's data must not be shown or changed."""
import asyncio, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from django.conf import settings
settings.ALLOWED_HOSTS = ['localhost']
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core import serializers
from django.test import Client
from django.urls import URLPattern, get_resolver
from channels.testing import WebsocketCommunicator

from accounts.models import User
from charts.board_models import Dashboard
from charts.models import Chart, Report, SavedPalette
from datasets.models import Dataset
from groups.models import (ChartComment, ChartRevision, ChartShare, Group, GroupBoard, GroupInvite, GroupLiveBoard,
                           GroupMedia, GroupMediaFolder, GroupMessage, GroupReport, Membership)
from streaming.models import LiveCanvas, LivePanel, LiveSource

MARK = 'ZZSECRET'
H = {'HTTP_HOST': 'localhost'}
results = {'n': 0, 'fail': 0}


def check(label, ok, detail=''):
    results['n'] += 1
    if not ok:
        results['fail'] += 1
        print('FAIL', label, detail)


def cleanup():
    users = User.objects.filter(username__startswith='zz_idor_')
    LivePanel.objects.filter(canvas__owner__in=users).delete()
    Group.objects.filter(owner__in=users).delete()
    users.delete()


def post(client, url, data):
    return client.post(url, json.dumps(data), content_type='application/json')


cleanup()
a, b, e = (User.objects.create_user(f'zz_idor_{n}', f'zz_idor_{n}@example.com', 'Tst-pass-12345') for n in 'abe')


def client(user=None):
    c = Client(raise_request_exception=False, **H)
    if user:
        c.force_login(user)
    return c


# ---- A makes one of everything ----
CSV = f'{MARK}name,sales\n{MARK}x,10\n{MARK}y,20\n'.encode()
A = client(a)
ds = Dataset.objects.get(pk=A.post('/upload', {'file': SimpleUploadedFile(f'{MARK}.csv', CSV)}).json()['data']['id'])
cols = ds.column_names
chart = Chart.objects.create(owner=a, dataset=ds, title=MARK, chart_type='bar',
                             config={'x_axis': cols[0], 'y_axis': 'sales', 'color_scheme': 'default', 'chart_options': {}})
report = Report.objects.create(owner=a, title=MARK, chart_ids=[chart.id])
board = Dashboard.objects.create(owner=a, title=MARK, items=[{'chart_id': chart.id, 'size': 'M'}])
palette = SavedPalette.objects.create(owner=a, name=MARK, colors=['#111111', '#222222'])
group = Group.objects.create(name=MARK, owner=a)
Membership.objects.create(group=group, user=a, role='owner')
invite = GroupInvite.objects.create(group=group, created_by=a, invited_user=e)
share = ChartShare.objects.create(group=group, chart=chart, permission='edit', shared_by=a)
g_report = GroupReport.objects.create(group=group, created_by=a, title=MARK, chart_ids=[chart.id])
g_board = GroupBoard.objects.create(group=group, created_by=a, title=MARK, items=[{'chart_id': chart.id, 'size': 'M'}])
rev = ChartRevision.objects.create(chart=chart, changed_by=a, title=MARK, chart_type='bar', config=chart.config)
comment = ChartComment.objects.create(group=group, chart=chart, author=a, body=MARK)
message = GroupMessage.objects.create(group=group, author=a, body=MARK)
media_folder = GroupMediaFolder.objects.create(group=group, name=MARK, created_by=a)
media_id = A.post(f'/group-media-upload/{group.id}',
                  {'file': SimpleUploadedFile(f'{MARK}.txt', MARK.encode())}).json()['item']['id']
source = LiveSource.objects.create(owner=a, name=MARK, kind='dataset', dataset=ds, label_path=cols[0],
                                   value_fields=[{'name': 'sales', 'path': 'sales'}])
canvas = LiveCanvas.objects.create(owner=a, title=MARK)
LivePanel.objects.create(canvas=canvas, source=source, field='sales', chart_type='bar', position=0,
                         grid_x=0, grid_y=0, grid_w=6, grid_h=4)
g_live = GroupLiveBoard.objects.create(group=group, canvas=canvas, created_by=a)

OBJECTS = [ds, chart, report, board, palette, group, invite, share, g_report, g_board, rev, comment, message,
           media_folder, GroupMedia.objects.get(pk=media_id), source, canvas, g_live]


def snapshot():
    out = []
    for obj in OBJECTS:
        row = type(obj).objects.filter(pk=obj.pk)
        out.append(serializers.serialize('json', row))
    out.append(Membership.objects.filter(group=group).count())
    for model in (ChartShare, GroupReport, GroupBoard, GroupLiveBoard, GroupMessage, GroupMedia, GroupMediaFolder,
                  ChartComment, GroupInvite):
        field = 'chart' if model is ChartShare else 'group'
        out.append(model.objects.filter(**{field: chart if model is ChartShare else group}).count())
    return out


# ---- route sweep ----
# routes with a secret token in the address are public on purpose


def routes(resolver=None, prefix=''):
    for p in (resolver or get_resolver()).url_patterns:
        if isinstance(p, URLPattern):
            yield prefix + str(p.pattern), p.name
        elif not str(p.pattern).startswith('admin'):
            yield from routes(p, prefix + str(p.pattern))


def fill(path, name, kind):
    item = {'report': g_report.id, 'board': g_board.id}[kind]
    if 'live' in name:
        item = g_live.id
    elif 'media' in name:
        item = media_id
    elif name.startswith('group_report'):
        item = g_report.id
    elif name.startswith('group_board'):
        item = g_board.id
    pk = {'report': report.id, 'board': board.id}[kind] if 'item_group' in name or name == 'item_group_options' \
        else {'report': g_report.id, 'board': g_board.id}[kind]
    values = {'dataset_id': ds.id, 'chart_id': chart.id, 'board_id': board.id, 'report_id': report.id,
              'group_id': group.id, 'user_id': a.id, 'invite_id': invite.id, 'share_id': share.id,
              'palette_id': palette.id, 'rev_id': rev.id, 'comment_id': comment.id, 'message_id': message.id,
              'item_id': item, 'folder_id': media_folder.id, 'canvas_id': canvas.id, 'source_id': source.id,
              'kind': kind, 'pk': pk}
    for key, value in values.items():
        for form in (f'<int:{key}>', f'<str:{key}>'):
            path = path.replace(form, str(value))
    return '/' + path


BODY = {'name': 'x', 'title': 'x', 'body': 'x', 'role': 'admin', 'permission': 'edit', 'group_id': group.id,
        'chart_type': 'bar', 'chart_ids': [chart.id], 'items': [{'chart_id': chart.id, 'size': 'M'}],
        'rename': {}, 'drop': [], 'folder_id': None, 'username': 'zz_idor_b', 'public': True, 'enabled': True,
        'x': 'sales', 'series': [{'column': 'sales'}], 'colors': ['#000000', '#ffffff'], 'panels': []}

# control: the owner really can read these, so a 'not shown' result below means something
for url in (f'/get-dataset/{ds.id}', f'/get-chart/{chart.id}', f'/get-report/{report.id}',
            f'/group-messages/{group.id}', f'/live-canvas/{canvas.id}'):
    r = A.get(url)
    check(f'owner can read {url}', r.status_code == 200 and MARK in r.content.decode(errors='replace'), r.status_code)

before = snapshot()
seen = set()
for path, name in routes():
    name = name or path
    if 'token' in path or path.startswith('^') or name == 'logout':
        continue
    for kind in ('report', 'board'):
        url = fill(path, name, kind)
        if url in seen:
            continue
        seen.add(url)
        if '<' in url:
            check(f'route has an unknown parameter, add it to fill(): {path}', False)
            continue
        for who, user in (('intruder', b), ('visitor', None)):
            for method in ('get', 'post', 'put', 'patch', 'delete'):
                c = client(user)
                if method == 'get':
                    r = c.get(url)
                else:
                    r = getattr(c, method)(url, json.dumps(BODY), content_type='application/json')
                body = b''.join(r.streaming_content) if r.streaming else r.content
                label = f'{who} {method.upper()} {url}'
                check(label + ' server error', r.status_code < 500, r.status_code)
                check(label + ' shows private data', not (r.status_code < 300 and MARK.encode() in body), r.status_code)
                now = snapshot()
                check(label + ' changed owner data', now == before)
                before = now

# ---- B's own requests that point at A's ids ----
B = client(b)
own_group = Group.objects.create(name='zz_idor_own', owner=b)
Membership.objects.create(group=own_group, user=b, role='owner')


def counts():
    return [m.objects.filter(owner=b).count() for m in (Dataset, Chart, Report, Dashboard, LiveSource, LiveCanvas)] + \
           [GroupReport.objects.filter(group=own_group).count(), GroupBoard.objects.filter(group=own_group).count()]


for label, url, data in (
        ('save chart on A dataset', '/save-chart', {'dataset_id': ds.id, 'chart_type': 'bar', 'x_axis': cols[0], 'y_axis': 'sales'}),
        ('report with A chart', '/save-report', {'chart_ids': [chart.id]}),
        ('board with A chart', '/save-board', {'title': 'x', 'items': [{'chart_id': chart.id, 'size': 'M'}]}),
        ('blend A datasets', '/blend', {'left': ds.id, 'right': ds.id, 'left_key': cols[0], 'right_key': cols[0]}),
        ('live source on A dataset', '/live-source-save', {'name': 'x', 'kind': 'dataset', 'dataset_id': ds.id,
                                                           'label_path': cols[0], 'value_fields': [{'name': 's', 'path': 'sales'}]}),
        ('canvas with A source', '/live-canvas-save', {'title': 'x', 'panels': [{'source_id': source.id, 'field': 'sales', 'chart_type': 'bar'}]}),
        ('group report with A chart', f'/group-item-save/{own_group.id}/report', {'chart_ids': [chart.id]}),
        ('group board with A chart', f'/group-item-save/{own_group.id}/board', {'items': [{'chart_id': chart.id, 'size': 'M'}]})):
    was = counts()
    r = post(B, url, data)
    check(f'intruder: {label}', 400 <= r.status_code < 500 and counts() == was, r.status_code)


# ---- WebSockets (real stack: origin check + session login) ----
from config.asgi import application


async def socket(path, cookie=None, origin=b'http://localhost'):
    headers = [(b'origin', origin), (b'host', b'localhost')]
    if cookie:
        headers.append((b'cookie', f'{settings.SESSION_COOKIE_NAME}={cookie}'.encode()))
    comm = WebsocketCommunicator(application, path, headers=headers)
    connected, _ = await comm.connect()
    return comm, connected


async def reply(comm, wanted):
    try:
        for _ in range(5):
            msg = await comm.receive_json_from(timeout=3)
            if msg.get('event') == wanted:
                return msg
    except asyncio.TimeoutError:
        pass
    return None


async def sockets(cookie_a, cookie_b):
    group_path = f'/ws/group/{group.id}/'
    for path in (group_path, '/ws/user/', '/ws/live/'):
        comm, ok = await socket(path)
        check(f'visitor socket {path} refused', not ok)
    comm, ok = await socket(group_path, cookie_b)
    check('intruder group socket refused', not ok)
    comm, ok = await socket(group_path, cookie_a)
    check('owner group socket accepted (control)', ok)
    await comm.disconnect()
    comm, ok = await socket(group_path, cookie_a, origin=b'http://evil.example')
    check('foreign origin refused', not ok)

    comm, ok = await socket('/ws/live/', cookie_b)
    check('intruder own live socket accepted', ok)
    for event, data, answer in (
            ('stream_from_dataset', {'session_id': 's', 'dataset_id': ds.id, 'x_column': cols[0], 'y_column': 'sales'}, 'error'),
            ('start_source', {'source_id': source.id}, 'source_error'),
            ('watch_board', {'group_id': group.id, 'item_id': g_live.id}, 'board_error')):
        await comm.send_json_to({'event': event, 'data': data})
        check(f'intruder {event} refused', await reply(comm, answer) is not None)
    await comm.disconnect()


try:
    ca, cb = client(a), client(b)
    asyncio.run(sockets(ca.cookies[settings.SESSION_COOKIE_NAME].value, cb.cookies[settings.SESSION_COOKIE_NAME].value))
finally:
    cleanup()

print(f"\n{results['n']} checks, {results['fail']} FAIL ({len(seen)} urls)")
sys.exit(1 if results['fail'] else 0)

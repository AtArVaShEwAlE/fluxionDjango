"""Four bot users use Fluxion with your workbook, and report what breaks. LOCAL ONLY.

    python tools/bot_users.py "C:\\path\\to\\workbook.xlsx"

Safe to run again: it deletes the four bot accounts (and what they own) first.
"""
import io, json, os, sys, warnings

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

import pandas as pd
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

if not settings.DEBUG:
    sys.exit('Stopped: run this on your own computer with DJANGO_DEBUG=1, never on the live site.')
settings.ALLOWED_HOSTS = ['*']
settings.EMAIL_BACKEND = 'django.core.mail.backends.dummy.EmailBackend'   # bots get no mail
warnings.simplefilter('ignore')

from charts.models import Chart
from charts.queries import spec_from_chart
from datasets.services import load_dataframe, run_query
from groups.models import GroupInvite

PASSWORD = 'Bot-Fluxion-2027!'
NAMES = ['bot_owner', 'bot_admin', 'bot_member', 'bot_viewer']
results = []


def step(who, what, response, expect=200):
    ok = response.status_code == expect
    try:
        data = response.json()
    except ValueError:
        data = {}
    ok = ok and (expect != 200 or data.get('success', True))
    results.append((ok, who, what, '' if ok else f'{response.status_code} {data.get("error", "")}'))
    return data


def post(client, url, body):
    return client.post(url, json.dumps(body), content_type='application/json')


def main(path):
    User = get_user_model()
    User.objects.filter(username__in=NAMES, email__endswith='@bots.local').delete()
    bots, users = {}, {}
    for name in NAMES:
        users[name] = User.objects.create_user(name, f'{name}@bots.local', PASSWORD)
        bots[name] = Client()
        bots[name].force_login(users[name])
    owner, admin, member, viewer = (bots[n] for n in NAMES)

    # 1. every data sheet becomes a dataset
    sheets = pd.read_excel(path, sheet_name=None)
    data_sheets = {n: d for n, d in sheets.items() if len(d) >= 20 and d.select_dtypes('number').shape[1]}
    sets = []
    for number, (title, frame) in enumerate(list(data_sheets.items())[:3]):
        upload = SimpleUploadedFile(f'{title}.csv', frame.to_csv(index=False).encode('utf-8'))
        data = step('bot_owner', f'upload {title}', owner.post('/upload', {'file': upload}))
        if data.get('success'):
            sets.append((title, data['data']['id'], frame))

    # 2. charts that fit the columns of each sheet
    charts = []
    for title, dataset_id, frame in sets:
        numbers = [c for c in frame.select_dtypes('number').columns if not str(c).lower().endswith('id') and str(c).lower() not in ('year', 'month', 'month_number')]
        words = [c for c in frame.columns if c not in numbers and 1 < frame[c].nunique() <= 25]
        dates = [c for c in frame.columns if 'date' in str(c).lower()]
        if not numbers or not words:
            continue
        y, x = numbers[0], words[0]
        plans = [('bar', {'x_axis': x, 'y_axes': [y]}), ('hbar', {'x_axis': x, 'y_axes': [y]}),
                 ('pie', {'label_column': x, 'value_column': y}), ('histogram', {'x_axis': y}),
                 ('scatter', {'x_axis': y, 'y_axes': [numbers[-1]]}), ('table', {'x_axis': x, 'y_axes': [y]})]
        if dates:
            plans += [('line', {'x_axis': dates[0], 'y_axes': [y]}),
                      ('area', {'x_axis': dates[0], 'y_axes': [y], 'chart_options': {'forecast': 6, 'unusual': True}})]
        for kind, config in plans:
            name = f'{title}: {kind} {y} by {config.get("x_axis") or x}'[:90]
            data = step('bot_owner', f'save chart {name}', post(owner, '/save-chart', dict(
                config, chart_type=kind, title=name, dataset_id=dataset_id)))
            if data.get('chart_id'):
                chart = Chart.objects.get(pk=data['chart_id'])
                try:   # a saved chart must also draw
                    run_query(load_dataframe(chart.dataset), spec_from_chart(chart.chart_type, chart.config))
                    charts.append(chart.id)
                except Exception as error:
                    results.append((False, 'bot_owner', f'draw chart {name}', str(error)[:120]))
    if not charts:
        return

    # 3. report, board, public link
    report = step('bot_owner', 'save report', post(owner, '/save-report', {'title': 'Bot report', 'chart_ids': charts[:4]}))
    board = step('bot_owner', 'save board', post(owner, '/save-board', {
        'title': 'Bot board', 'items': [{'chart_id': c, 'size': 'm'} for c in charts[:4]]}))
    link = step('bot_owner', 'public chart link', post(owner, f'/share-chart/{charts[0]}', {}))

    # 4. group: create, invite, accept, roles
    group = step('bot_owner', 'create group', post(owner, '/create-group', {'name': 'Bot team', 'description': 'Testing'}))
    gid = group.get('group_id')
    if not gid:
        return
    for name, role in [('bot_admin', 'admin'), ('bot_member', 'member'), ('bot_viewer', 'viewer')]:
        step('bot_owner', f'invite {name}', post(owner, f'/group-invite-user/{gid}', {'username': name, 'role': 'member'}))
        invite = GroupInvite.objects.filter(group_id=gid, invited_user=users[name]).first()
        if invite:
            step(name, 'accept invite', post(bots[name], f'/group-invite-accept/{invite.id}', {}))
        if role != 'member':
            step('bot_owner', f'make {name} {role}', post(owner, f'/group-member-role/{gid}/{users[name].id}', {'role': role}))

    # 5. share, talk, upload media
    for i, chart_id in enumerate(charts[:6]):
        step('bot_owner', f'share chart {chart_id} to group', post(owner, f'/share-chart-group/{chart_id}', {
            'group_id': gid, 'permission': ('view', 'copy', 'edit')[i % 3]}))
    for kind, data in [('report', report), ('board', board)]:
        item = data.get(f'{kind}_id') or data.get('id')
        if item:
            step('bot_owner', f'share {kind} to group', post(owner, f'/share-item-group/{kind}/{item}', {'group_id': gid}))
    for name, text in zip(NAMES, ['Charts are shared, please check.', 'Looks good. @bot_member see sales.',
                                  'On it.', 'I can view everything.']):
        step(name, 'chat message', post(bots[name], f'/group-message-send/{gid}', {'body': text}),
             403 if name == 'bot_viewer' else 200)   # viewers must not post
    for name in NAMES[1:3]:
        step(name, 'comment on chart', post(bots[name], f'/group-comment-add/{gid}/{charts[0]}', {'body': f'Comment from {name}'}))
    note = SimpleUploadedFile('note.png', bytes.fromhex(
        '89504e470d0a1a0a0000000d4948445200000001000000010806000000' '1f15c4890000000d49444154789c636060606000000005000' '1a5f645400000000049454e44ae426082'), 'image/png')
    step('bot_admin', 'upload group media', admin.post(f'/group-media-upload/{gid}', {'file': note}))

    # 6. pages open for every bot; permission rules hold
    for name, client in bots.items():
        for url in ['/dashboard', '/create-chart', '/my-charts', '/my-reports', '/my-boards', '/groups', f'/group/{gid}', '/live-data']:
            response = client.get(url, follow=True)
            if response.status_code >= 500 or (response.status_code == 404 and url in ('/dashboard', f'/group/{gid}')):
                results.append((False, name, f'open {url}', str(response.status_code)))
            else:
                results.append((True, name, f'open {url}', ''))
    denied = post(viewer, f'/share-chart/{charts[0]}', {})
    results.append((denied.status_code in (403, 404), 'bot_viewer', "cannot publish the owner's chart", str(denied.status_code)))


if __name__ == '__main__':
    if len(sys.argv) != 2 or not os.path.exists(sys.argv[1]):
        sys.exit('Usage: python tools/bot_users.py "path\\to\\workbook.xlsx"')
    main(sys.argv[1])
    failed = [r for r in results if not r[0]]
    for ok, who, what, why in failed:
        print(f'FAIL {who}: {what} -> {why}')
    print(f'\n{len(results) - len(failed)} OK, {len(failed)} FAIL')
    print(f'Log in as {", ".join(NAMES)}  password: {PASSWORD}')

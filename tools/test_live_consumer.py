"""Phase 31B tests: websocket events start_source / stop_source. Real DB, test users zz_test_lw* removed at the end."""
import asyncio, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from channels.testing import WebsocketCommunicator
from django.test.utils import override_settings

from accounts.models import User
from streaming.consumers import MAX_STREAMS, StreamConsumer
from streaming.models import LiveSource

rows = []


def check(label, got, expected):
    exp = expected if isinstance(expected, (list, tuple, set)) else [expected]
    ok = got in exp
    rows.append((('PASS' if ok else 'FAIL'), label, got, '/'.join(map(str, exp))))
    return ok


SIM = [{'name': 'value', 'path': 'value'}]


async def open_ws(user):
    comm = WebsocketCommunicator(StreamConsumer.as_asgi(), '/ws/live/')
    comm.scope['user'] = user
    ok, _ = await comm.connect()
    first = await comm.receive_json_from(timeout=3) if ok else None
    return comm, ok, first


async def send(comm, event, data=None):
    await comm.send_json_to({'event': event, 'data': data or {}})


async def collect(comm, until, timeout=4):
    """Read events until one named `until` shows up (or timeout). Returns list of (event, data)."""
    got = []
    try:
        async with asyncio.timeout(timeout):
            while True:
                msg = await comm.receive_json_from(timeout=timeout)
                got.append((msg['event'], msg['data']))
                if msg['event'] == until:
                    break
    except (asyncio.TimeoutError, TimeoutError):
        pass
    return got


def names(events):
    return [e for e, _ in events]


async def flow(a, b, own_sim, other_sim, own_api, own_ds, cap_ids):
    # ---- anonymous refused ----
    from django.contrib.auth.models import AnonymousUser
    anon = WebsocketCommunicator(StreamConsumer.as_asgi(), '/ws/live/')
    anon.scope['user'] = AnonymousUser()
    ok, _ = await anon.connect()
    check('anonymous refused', ok, False)

    comm, ok, first = await open_ws(a)
    check('logged in connects', (ok, first['event']), [(True, 'connection_response')])

    # ---- bad input ----
    for label, payload in {'missing id': {}, 'text id': {'source_id': 'abc'}, 'bool id': {'source_id': True}, 'float id': {'source_id': 1.5}}.items():
        await send(comm, 'start_source', payload)
        msg = await comm.receive_json_from(timeout=3)
        check('start refused: ' + label, (msg['event'], 'whole number' in msg['data']['message']), [('source_error', True)])
    await send(comm, 'stop_source', {'source_id': 'x'})
    msg = await comm.receive_json_from(timeout=3)
    check('stop refused: text id', msg['event'], 'source_error')

    # ---- ownership ----
    await send(comm, 'start_source', {'source_id': other_sim})
    msg = await comm.receive_json_from(timeout=3)
    check("other user's source refused", (msg['event'], msg['data']['message']), [('source_error', 'Source not found')])
    await send(comm, 'start_source', {'source_id': 999999999})
    msg = await comm.receive_json_from(timeout=3)
    check('unknown source refused', msg['data']['message'], 'Source not found')

    # ---- guard on api sources ----
    with override_settings(STREAM_ALLOW_PRIVATE_URLS=False):
        await send(comm, 'start_source', {'source_id': own_api})
        msg = await comm.receive_json_from(timeout=5)
        check('blocked api url refused', (msg['event'], msg['data']['message']), [('source_error', 'API URL is not allowed')])

    # ---- dataset source whose file is missing ----
    await send(comm, 'start_source', {'source_id': own_ds})
    msg = await comm.receive_json_from(timeout=5)
    check('dataset without data refused cleanly', msg['event'], 'source_error')

    # ---- sim source: start, points, stop ----
    await send(comm, 'start_source', {'source_id': own_sim})
    ev = await collect(comm, 'source_point', timeout=4)
    check('source_started + source_point arrive', ('source_started' in names(ev), 'source_point' in names(ev)), [(True, True)])
    point = [d for e, d in ev if e == 'source_point'][0]
    check('point carries source id and values', (point['source_id'], sorted(point['data']['v'].keys())), [(own_sim, ['value'])])
    await send(comm, 'stop_source', {'source_id': own_sim})
    ev = await collect(comm, 'source_stopped', timeout=3)
    check('source_stopped arrives', names(ev)[-1], 'source_stopped')
    await asyncio.sleep(0.3)
    while not await comm.receive_nothing(timeout=0.05):          # drain anything already queued
        await comm.receive_json_from(timeout=1)
    check('no points after stop', await comm.receive_nothing(timeout=1.5), True)

    # ---- restart works, restart while running replaces ----
    await send(comm, 'start_source', {'source_id': own_sim})
    await send(comm, 'start_source', {'source_id': own_sim})
    ev = await collect(comm, 'source_point', timeout=4)
    check('restart gives points again', 'source_point' in names(ev), True)
    await send(comm, 'stop_source', {'source_id': own_sim})
    await collect(comm, 'source_stopped', timeout=3)

    # ---- stop of something never started is fine ----
    await send(comm, 'stop_source', {'source_id': own_sim})
    ev = await collect(comm, 'source_stopped', timeout=3)
    check('stop when not running ok', names(ev)[-1], 'source_stopped')
    await comm.disconnect()

    # ---- stream cap per connection ----
    comm, ok, _ = await open_ws(a)
    errors = []
    for sid in cap_ids:
        await send(comm, 'start_source', {'source_id': sid})
    ev = await collect(comm, 'never', timeout=2.5)
    errors = [d for e, d in ev if e == 'error']
    check('cap: started exactly MAX_STREAMS', names(ev).count('source_started'), MAX_STREAMS)
    check('cap: extra start refused', (len(errors), 'Too many' in errors[0]['message'] if errors else None), [(1, True)])
    await comm.disconnect()

    # ---- other user cannot hear my source ----
    comm_a, _, _ = await open_ws(a)
    comm_b, _, _ = await open_ws(b)
    await send(comm_a, 'start_source', {'source_id': own_sim})
    ev = await collect(comm_a, 'source_point', timeout=4)
    check('owner hears own source', 'source_point' in names(ev), True)
    check('other user hears nothing', await comm_b.receive_nothing(timeout=1.5), True)
    await comm_a.disconnect()
    await comm_b.disconnect()


User.objects.filter(username__startswith='zz_test_lw').delete()
ua = User.objects.create_user('zz_test_lwa', 'zz_lwa@example.com', 'Tst-pass-12345')
ub = User.objects.create_user('zz_test_lwb', 'zz_lwb@example.com', 'Tst-pass-12345')
try:
    mk = lambda owner, name, **kw: LiveSource.objects.create(owner=owner, name=name, poll_seconds=1, **kw)
    own_sim = mk(ua, 'sim', kind='sim', value_fields=SIM).id
    other_sim = mk(ub, 'sim', kind='sim', value_fields=SIM).id
    own_api = mk(ua, 'api', kind='api', url='http://127.0.0.1:9/x', value_fields=[{'name': 'p', 'path': 'a'}]).id
    own_ds = mk(ua, 'ds', kind='dataset', dataset=None, value_fields=[{'name': 'p', 'path': 'a'}]).id   # dataset gone
    cap_ids = [mk(ua, f'cap{i}', kind='sim', value_fields=SIM).id for i in range(MAX_STREAMS + 1)]
    asyncio.run(flow(ua, ub, own_sim, other_sim, own_api, own_ds, cap_ids))
finally:
    User.objects.filter(username__startswith='zz_test_lw').delete()

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f"\n{len(rows)} checks, {len(fails)} FAIL")

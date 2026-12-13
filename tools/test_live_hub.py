"""Phase 31D tests: shared poller hub + watch_board / unwatch_board. Real DB, test users zz_test_lh* removed at the end."""
import asyncio, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator

from accounts.models import User
from groups.models import Group, GroupLiveBoard, Membership
from streaming.consumers import StreamConsumer
from streaming.hub import BACKLOG, SourceHub, hub
from streaming.models import LiveCanvas, LivePanel, LiveSource

rows = []


def check(label, got, expected):
    exp = expected if isinstance(expected, (list, tuple, set)) else [expected]
    ok = got in exp
    rows.append((('PASS' if ok else 'FAIL'), label, got, '/'.join(map(str, exp))))
    return ok


SIM = [{'name': 'value', 'path': 'value'}]


# ---------- hub alone ----------
async def hub_alone():
    h = SourceHub()
    layer = get_channel_layer()
    got = []
    await layer.group_add(h.group(1), 'probe')
    cfg = {'id': 1, 'kind': 'sim', 'poll_seconds': 0.01, 'fields': []}
    v1, v2 = object(), object()
    h.subscribe(1, v1, cfg, None, layer)
    check('first subscribe starts a poller', (h.running(1), h.viewer_count(1)), [(True, 1)])
    task = h.entries[1]['task']
    h.subscribe(1, v2, cfg, None, layer)
    check('second viewer shares the same task', (h.entries[1]['task'] is task, h.viewer_count(1)), [(True, 2)])
    await asyncio.sleep(0.25)
    for _ in range(3):
        msg = await layer.receive('probe')
        got.append(msg)
    check('points reach the channel group', [m['event'] for m in got], [['source_point'] * 3])
    seqs = [m['data']['seq'] for m in got]
    check('points are numbered in order', seqs, [sorted(seqs)])
    check('backlog keeps recent points', 1 <= len(h.recent(1)) <= BACKLOG, True)
    h.unsubscribe(1, v1)
    check('one viewer left: still running', (h.running(1), h.viewer_count(1)), [(True, 1)])
    h.unsubscribe(1, v1)
    check('unsubscribe twice is harmless', h.viewer_count(1), 1)
    h.unsubscribe(1, v2)
    await asyncio.sleep(0.05)
    check('last viewer left: poller stopped', (task.cancelled() or task.done(), 1 in h.entries), [(True, False)])
    check('unsubscribe of unknown source is harmless', h.unsubscribe(99, v1), None)

    # backlog is capped
    cfg2 = {'id': 2, 'kind': 'sim', 'poll_seconds': 0.0, 'fields': [], 'max_seconds': 0.3}
    h.subscribe(2, object(), cfg2, None, layer)
    await asyncio.sleep(0.5)
    check('finished source leaves the hub by itself', 2 in h.entries, False)

    # dataset source that ends
    cfg3 = {'id': 3, 'kind': 'dataset', 'poll_seconds': 0.01, 'fields': []}
    await layer.group_add(h.group(3), 'probe3')
    h.subscribe(3, object(), cfg3, [('a', {'v': 1.0}), ('b', {'v': 2.0})], layer)
    await asyncio.sleep(0.2)
    events = []
    for _ in range(3):
        events.append((await layer.receive('probe3'))['event'])
    check('dataset: 2 points then finished', events, [['source_point', 'source_point', 'source_finished']])
    check('entry removed after end', 3 in h.entries, False)


# ---------- websocket watch ----------
async def open_ws(user):
    comm = WebsocketCommunicator(StreamConsumer.as_asgi(), '/ws/live/')
    comm.scope['user'] = user
    ok, _ = await comm.connect()
    first = await comm.receive_json_from(timeout=3) if ok else None
    return comm, ok, first


async def send(comm, event, data=None):
    await comm.send_json_to({'event': event, 'data': data or {}})


async def collect(comm, until, timeout=4):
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


def names(ev):
    return [e for e, _ in ev]


async def watch_flow(ua, ub, uf, ud, gid, item_id, other_item, source_id):
    hub.entries.clear()
    cb, ok, first = await open_ws(ub)
    check('member connects', (ok, first['event']), [(True, 'connection_response')])

    # bad input
    for label, payload in {'missing ids': {}, 'text ids': {'group_id': 'x', 'item_id': 'y'}, 'bool ids': {'group_id': True, 'item_id': True}}.items():
        await send(cb, 'watch_board', payload)
        msg = await cb.receive_json_from(timeout=3)
        check('refused: ' + label, (msg['event'], 'whole numbers' in msg['data']['message']), [('board_error', True)])

    # outsider and wrong ids
    cd, _, _ = await open_ws(ud)
    await send(cd, 'watch_board', {'group_id': gid, 'item_id': item_id})
    msg = await cd.receive_json_from(timeout=3)
    check('non-member refused', (msg['event'], msg['data']['message']), [('board_error', 'Board not found')])
    await send(cb, 'watch_board', {'group_id': gid, 'item_id': 999999999})
    msg = await cb.receive_json_from(timeout=3)
    check('unknown board refused', msg['data']['message'], 'Board not found')
    await send(cb, 'watch_board', {'group_id': gid + 999, 'item_id': item_id})
    msg = await cb.receive_json_from(timeout=3)
    check('wrong group refused', msg['data']['message'], 'Board not found')
    await send(cb, 'watch_board', {'group_id': gid, 'item_id': other_item})
    msg = await cb.receive_json_from(timeout=3)
    check('board of another group refused', msg['data']['message'], 'Board not found')
    check('refusals started nothing', len(hub.entries), 0)
    await cd.disconnect()

    # member b watches
    await send(cb, 'watch_board', {'group_id': gid, 'item_id': item_id})
    ev = await collect(cb, 'source_point', timeout=4)
    check('watching + first point', ('board_watching' in names(ev), 'source_point' in names(ev)), [(True, True)])
    watching = [d for e, d in ev if e == 'board_watching'][0]
    check('watching lists the source', watching, {'item_id': item_id, 'sources': [source_id]})
    point = [d for e, d in ev if e == 'source_point'][0]
    check('point has source id, values and seq', (point['source_id'], sorted(point['data']['v']), isinstance(point.get('seq'), int)), [(source_id, ['value'], True)])
    check('one poller, one viewer', (len(hub.entries), hub.viewer_count(source_id)), [(1, 1)])

    # member f joins later: backlog at once, same single poller
    cf, _, _ = await open_ws(uf)
    await send(cf, 'watch_board', {'group_id': gid, 'item_id': item_id})
    ev2 = await collect(cf, 'board_watching', timeout=3)
    pts = [d for e, d in ev2 if e == 'source_point']
    check('late viewer gets backlog before live points', len(pts) >= 1, True)
    check('still ONE poller for two viewers', (len(hub.entries), hub.viewer_count(source_id)), [(1, 2)])
    check('backlog seqs ascend', [p['seq'] for p in pts], [sorted(p['seq'] for p in pts)])

    # both get the next live point
    live_b = await collect(cb, 'source_point', timeout=4)
    live_f = await collect(cf, 'source_point', timeout=4)
    check('viewer b gets live points', 'source_point' in names(live_b), True)
    check('viewer f gets live points', 'source_point' in names(live_f), True)

    # unwatch
    await send(cf, 'unwatch_board', {})
    ev3 = await collect(cf, 'board_unwatched', timeout=3)
    check('unwatch confirmed', names(ev3)[-1], 'board_unwatched')
    check('one viewer left', hub.viewer_count(source_id), 1)
    await asyncio.sleep(0.2)
    while not await cf.receive_nothing(timeout=0.05):
        await cf.receive_json_from(timeout=1)
    check('unwatched viewer hears nothing more', await cf.receive_nothing(timeout=1.6), True)
    await cf.disconnect()

    # watching a second board replaces the first (no leak)
    await send(cb, 'watch_board', {'group_id': gid, 'item_id': item_id})
    await collect(cb, 'board_watching', timeout=3)
    check('re-watch does not double count', hub.viewer_count(source_id), 1)

    # disconnect cleans up
    await cb.disconnect()
    await asyncio.sleep(0.2)
    check('disconnect stops the poller', (len(hub.entries), hub.running(source_id)), [(0, False)])


User.objects.filter(username__startswith='zz_test_lh').delete()
U = {n: User.objects.create_user(f'zz_test_lh{n}', f'zz_lh{n}@example.com', 'Tst-pass-12345') for n in 'abdf'}
try:
    group = Group.objects.create(name='ZZ live hub', owner=U['a'])
    other = Group.objects.create(name='ZZ live hub 2', owner=U['a'])
    for n, role in (('a', 'owner'), ('b', 'viewer'), ('f', 'member')):
        Membership.objects.create(group=group, user=U[n], role=role)
    src = LiveSource.objects.create(owner=U['a'], name='hub sim', kind='sim', poll_seconds=1, value_fields=SIM)
    canvas = LiveCanvas.objects.create(owner=U['a'], title='Shared board')
    LivePanel.objects.create(canvas=canvas, source=src, field='value', chart_type='line')
    LivePanel.objects.create(canvas=canvas, source=src, field='value', chart_type='bar', position=1)
    item = GroupLiveBoard.objects.create(group=group, canvas=canvas, created_by=U['a'])
    item2 = GroupLiveBoard.objects.create(group=other, canvas=canvas, created_by=U['a'])
    asyncio.run(hub_alone())
    asyncio.run(watch_flow(U['a'], U['b'], U['f'], U['d'], group.id, item.id, item2.id, src.id))
finally:
    User.objects.filter(username__startswith='zz_test_lh').delete()

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f"\n{len(rows)} checks, {len(fails)} FAIL")

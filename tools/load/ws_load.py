"""WebSocket load: many live charts at once, 1 point per second each.
Usage: python tools/load/ws_load.py 100 30     (sockets, seconds)"""
import asyncio
import json
import sys
import time

from websockets.asyncio.client import connect

from common import HOST, sessions

COUNT = int(sys.argv[1]) if len(sys.argv) > 1 else 50
SECONDS = int(sys.argv[2]) if len(sys.argv) > 2 else 30
accounts = sessions()


async def one(n, result):
    cookie = f"sessionid={accounts[n % len(accounts)]['session']}"
    start = time.monotonic()
    try:
        async with connect(HOST.replace('http', 'ws', 1) + '/ws/live/', origin=HOST,
                           additional_headers={'Cookie': cookie}, open_timeout=20) as ws:
            result['connect'].append(time.monotonic() - start)
            await ws.send(json.dumps({'event': 'start_simulation',
                                      'data': {'session_id': f'load{n}', 'interval': 1000}}))
            end = time.monotonic() + SECONDS
            while (left := end - time.monotonic()) > 0:
                try:
                    message = json.loads(await asyncio.wait_for(ws.recv(), left))
                except asyncio.TimeoutError:
                    break
                if message.get('event') == 'new_data_point':
                    result['points'] += 1
    except Exception as error:
        result['errors'].append(type(error).__name__)


async def main():
    result = {'connect': [], 'points': 0, 'errors': []}
    await asyncio.gather(*(one(n, result) for n in range(COUNT)))
    times = sorted(result['connect']) or [0]
    print(f"sockets {len(result['connect'])}/{COUNT}, errors {len(result['errors'])} {sorted(set(result['errors']))}")
    print(f"connect median {times[len(times) // 2]:.2f}s, worst {times[-1]:.2f}s")
    print(f"points {result['points']} of about {COUNT * SECONDS} ({100 * result['points'] / (COUNT * SECONDS):.0f}%)")


asyncio.run(main())

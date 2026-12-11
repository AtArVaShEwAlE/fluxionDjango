"""Phase 31B tests: run_source (sim / api / dataset), no websocket and no database needed."""
import asyncio, http.server, json, logging, os, sys, threading
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from types import SimpleNamespace
from unittest import mock

import pandas as pd
from django.test.utils import override_settings

from streaming import runner
from streaming.runner import build_dataset_rows, run_source, to_finite_number

rows = []


def check(label, got, expected):
    exp = expected if isinstance(expected, (list, tuple, set)) else [expected]
    ok = got in exp
    rows.append((('PASS' if ok else 'FAIL'), label, got, '/'.join(map(str, exp))))
    return ok


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == '/multi':
            code, body = 200, {'a': {'p': '1.5', 'q': 'x', 'r': 7}, 't': 'T1'}
        elif self.path == '/nolabel':
            code, body = 200, {'a': {'p': 3}}
        elif self.path == '/nonum':
            code, body = 200, {'a': {'p': 'abc'}}
        else:
            code, body = 500, {'err': 1}
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
BASE = f'http://127.0.0.1:{server.server_address[1]}'
threading.Thread(target=server.serve_forever, daemon=True).start()


async def collect(cfg, rows_=None):
    events = []

    async def emit(event, data):
        events.append((event, data))
    await run_source(cfg, emit, rows_)
    return events


def names(events):
    return [e for e, _ in events]


def api_cfg(path, **kw):
    cfg = {'id': 7, 'kind': 'api', 'url': BASE + path, 'label_path': 't', 'poll_seconds': 0.001,
           'fields': [{'name': 'p', 'path': 'a.p'}, {'name': 'q', 'path': 'a.q'}, {'name': 'r', 'path': 'a.r'}]}
    cfg.update(kw)
    return cfg


try:
    # ---- helper ----
    for label, value, expected in [('int', 5, 5.0), ('numeric text', '2.5', 2.5), ('text', 'abc', None), ('none', None, None),
                                   ('bool', True, None), ('nan', float('nan'), None), ('inf', float('inf'), None), ('empty', '', None)]:
        check('to_finite_number ' + label, to_finite_number(value), expected)

    # ---- sim ----
    ev = asyncio.run(collect({'id': 1, 'kind': 'sim', 'poll_seconds': 0.01, 'max_seconds': 0.2, 'fields': []}))
    pts = [d for e, d in ev if e == 'source_point']
    check('sim emits several points', len(pts) >= 5, True)
    check('sim point shape', (set(pts[0].keys()), set(pts[0]['data'].keys()), set(pts[0]['data']['v'].keys())),
          [({'source_id', 'data'}, {'label', 'ts', 'v'}, {'value'})])
    check('sim values in range', all(10 <= p['data']['v']['value'] <= 100 for p in pts), True)
    check('sim labels count up', [p['data']['label'] for p in pts[:2]], [['Point 1', 'Point 2']])
    check('sim ends with finished/time limit', ev[-1], [('source_finished', {'source_id': 1, 'reason': 'time limit'})])

    # ---- api ----
    with override_settings(STREAM_ALLOW_PRIVATE_URLS=True):
        ev = asyncio.run(collect(api_cfg('/multi', max_seconds=0.1)))
        pts = [d['data'] for e, d in ev if e == 'source_point']
        check('api points arrive', len(pts) >= 3, True)
        check('multi field: numeric text ok, text field left out', pts[0]['v'], [{'p': 1.5, 'r': 7.0}])
        check('api label from label_path', pts[0]['label'], 'T1')
        check('api ends with time limit', ev[-1][1].get('reason'), 'time limit')
        check('no errors on good api', 'source_error' in names(ev), False)

        ev = asyncio.run(collect(api_cfg('/nolabel', max_seconds=0.05, label_path='t')))
        pts = [d['data'] for e, d in ev if e == 'source_point']
        check('missing label -> time of day', (len(pts[0]['label']), pts[0]['label'][2]), [(8, ':')])

        ev = asyncio.run(collect(api_cfg('/nonum')))
        check('no numeric value -> 10 errors then stop', (names(ev).count('source_error'), names(ev).count('source_point'), ev[-1][1].get('reason')),
              [(10, 0, 'too many errors')])

        ev = asyncio.run(collect(api_cfg('/boom')))
        check('http 500 -> 10 errors then stop', (names(ev).count('source_error'), ev[-1][1].get('reason')), [(10, 'too many errors')])
        check('error message is text, short', all(isinstance(d['message'], str) and len(d['message']) <= 200 for e, d in ev if e == 'source_error'), True)

    with override_settings(STREAM_ALLOW_PRIVATE_URLS=False):
        ev = asyncio.run(collect(api_cfg('/multi')))
        check('guard applies inside runner', (names(ev).count('source_point'), ev[0][1]['message'], ev[-1][1].get('reason')),
              [(0, 'This address is not allowed', 'too many errors')])

    # ---- one error in the middle does not stop the source ----
    seq = [{'a': {'p': 1}}, ValueError('boom'), {'a': {'p': 2}}]

    def flaky(url):
        item = seq.pop(0) if len(seq) > 1 else seq[0]   # last answer repeats
        if isinstance(item, Exception):
            raise item
        return item
    with mock.patch.object(runner, 'fetch_json', flaky):
        cfg = {'id': 3, 'kind': 'api', 'url': 'http://x', 'label_path': '', 'poll_seconds': 0.001, 'max_seconds': 0.05,
               'fields': [{'name': 'p', 'path': 'a.p'}]}
        ev = asyncio.run(collect(dict(cfg)))
    check('error then recovery', names(ev)[:3], [['source_point', 'source_error', 'source_point']])

    # ---- unexpected bug is reported, not swallowed silently ----
    def bug(url):
        raise KeyError('bug')
    logging.disable(logging.CRITICAL)          # the error is on purpose, keep output clean
    with mock.patch.object(runner, 'fetch_json', bug):
        ev = asyncio.run(collect({'id': 4, 'kind': 'api', 'url': 'http://x', 'label_path': '', 'poll_seconds': 0.001,
                                  'fields': [{'name': 'p', 'path': 'a'}]}))
    logging.disable(logging.NOTSET)
    check('unexpected error -> error + finished/error', (names(ev), ev[-1][1].get('reason')), [(['source_error', 'source_finished'], 'error')])

    # ---- dataset ----
    prepared = [('Mon', {'sales': 1.0}), ('Tue', {'sales': 2.0}), ('Wed', {'sales': 3.0})]
    ev = asyncio.run(collect({'id': 5, 'kind': 'dataset', 'poll_seconds': 0.001, 'fields': []}, prepared))
    check('dataset points in order', [d['data']['label'] for e, d in ev if e == 'source_point'], [['Mon', 'Tue', 'Wed']])
    check('dataset ends with end of data', ev[-1][1].get('reason'), 'end of data')
    ev = asyncio.run(collect({'id': 5, 'kind': 'dataset', 'poll_seconds': 0.05, 'max_seconds': 0.06, 'fields': []}, prepared))
    check('dataset respects time limit', ev[-1][1].get('reason'), 'time limit')
    ev = asyncio.run(collect({'id': 5, 'kind': 'dataset', 'poll_seconds': 0.001, 'fields': []}, []))
    check('empty rows finish at once', names(ev), [['source_finished']])

    # ---- build_dataset_rows ----
    df = pd.DataFrame({'day': ['Mon', 'Tue', None, 'Thu', 'Fri'],
                       'sales': [10, 'x', None, 4.5, 7],
                       'cost': [1, 2, None, 'bad', 3]})
    fields = [{'name': 'sales', 'path': 'sales'}, {'name': 'cost', 'path': 'cost'}]
    with mock.patch.object(runner, 'load_dataframe', return_value=df):
        got = build_dataset_rows(SimpleNamespace(), 'day', fields)
        check('rows skip empty, keep partial', got, [[('Mon', {'sales': 10.0, 'cost': 1.0}), ('Tue', {'cost': 2.0}),
                                                      ('Thu', {'sales': 4.5}), ('Fri', {'sales': 7.0, 'cost': 3.0})]])
        got = build_dataset_rows(SimpleNamespace(), 'nope', [fields[0]])
        check('missing label column -> row number', [g[0] for g in got], [['1', '4', '5']])
        check('limit applied', len(build_dataset_rows(SimpleNamespace(), 'day', fields, limit=2)), 2)
        try:
            build_dataset_rows(SimpleNamespace(), 'day', [{'name': 'z', 'path': 'zzz'}])
            check('unknown columns refused', 'no error', 'ValueError')
        except ValueError:
            check('unknown columns refused', 'ValueError', 'ValueError')
        try:
            build_dataset_rows(SimpleNamespace(), 'day', [{'name': 'd', 'path': 'day'}])
            check('no numeric rows refused', 'no error', 'ValueError')
        except ValueError:
            check('no numeric rows refused', 'ValueError', 'ValueError')

    # ---- cancel: silent ----
    async def cancel_test():
        events = []

        async def emit(event, data):
            events.append(event)
        task = asyncio.create_task(run_source({'id': 9, 'kind': 'sim', 'poll_seconds': 0.01, 'fields': []}, emit))
        await asyncio.sleep(0.05)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return events, task.cancelled()
    events, was_cancelled = asyncio.run(cancel_test())
    check('cancel stops run', was_cancelled, True)
    check('cancel emits no finished', 'source_finished' in events, False)
finally:
    server.shutdown()

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f"\n{len(rows)} checks, {len(fails)} FAIL")

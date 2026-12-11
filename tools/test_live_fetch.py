"""Phase 31B tests: SSRF guard + safe fetch (services.py). No real internet needed: local server + mocked DNS."""
import http.server, json, os, socket, sys, threading
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from unittest import mock

import requests
from django.test.utils import override_settings

from streaming import services
from streaming.services import FetchError, fetch_json, is_allowed_api_url

rows = []


def check(label, got, expected):
    exp = expected if isinstance(expected, (list, tuple, set)) else [expected]
    ok = got in exp
    rows.append((('PASS' if ok else 'FAIL'), label, got, '/'.join(map(str, exp))))
    return ok


def err(fn, *args):
    try:
        fn(*args)
    except Exception as exc:
        return exc
    return None


# ---------- tiny local API ----------
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body=b'', headers=None, length=True):
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        if length:
            self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path
        if p == '/ok':
            self.send(200, json.dumps({'data': {'amount': '42.5'}, 'n': 1}).encode(), {'Content-Type': 'application/json'})
        elif p == '/text':
            self.send(200, b'hello')
        elif p == '/big':
            self.send(200, b'[' + b'1,' * 700000 + b'1]')
        elif p == '/big-nolength':
            self.send(200, b'[' + b'1,' * 700000 + b'1]', length=False)
        elif p == '/deep':
            self.send(200, b'[' * 100000 + b']' * 100000)
        elif p == '/404':
            self.send(404, b'nope')
        elif p == '/r1':
            self.send(302, b'', {'Location': '/ok'})
        elif p == '/loop':
            self.send(302, b'', {'Location': '/loop'})
        elif p == '/slow':
            self.send_response(200)
            self.send_header('Content-Length', '40')
            self.end_headers()
            import time
            try:
                for _ in range(40):
                    self.wfile.write(b' ')
                    self.wfile.flush()
                    time.sleep(0.05)
            except OSError:
                pass
        else:
            self.send(500, b'?')


server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
PORT = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = f'http://127.0.0.1:{PORT}'

REAL_GAI = socket.getaddrinfo


def fake_dns(*ips):
    """getaddrinfo that answers with the given IPs (one tuple each)."""
    def fake(host, port, *a, **k):
        out = []
        for ip in ips:
            fam = socket.AF_INET6 if ':' in ip else socket.AF_INET
            out.append((fam, socket.SOCK_STREAM, 6, '', (ip, port or 80) if fam == socket.AF_INET else (ip, port or 80, 0, 0)))
        return out
    return fake


try:
    # ---------- guard: production mode (private blocked) ----------
    with override_settings(STREAM_ALLOW_PRIVATE_URLS=False):
        blocked = ['127.0.0.1', '10.0.0.5', '172.16.0.1', '192.168.1.1', '169.254.169.254', '0.0.0.0',
                   '100.64.0.1', '224.0.0.1', '240.0.0.1', '::1', '::ffff:127.0.0.1', '::ffff:10.0.0.1',
                   'fe80::1', 'fc00::1']
        for ip in blocked:
            with mock.patch.object(socket, 'getaddrinfo', fake_dns(ip)):
                check(f'blocked {ip}', is_allowed_api_url('http://api.test/x'), False)
        for ip in ('93.184.216.34', '2606:4700:4700::1111'):
            with mock.patch.object(socket, 'getaddrinfo', fake_dns(ip)):
                check(f'allowed {ip}', is_allowed_api_url('https://api.test/x'), True)
        with mock.patch.object(socket, 'getaddrinfo', fake_dns('93.184.216.34', '10.0.0.5')):
            check('mixed public+private answers blocked', is_allowed_api_url('http://api.test/x'), False)
        with mock.patch.object(socket, 'getaddrinfo', fake_dns('10.0.0.5')):
            e = err(fetch_json, 'http://api.test/x')
            check('blocked fetch raises FetchError', isinstance(e, FetchError), True)
            check('blocked message hides the IP', '10.0.0.5' in str(e), False)
            check('FetchError is a RequestException', isinstance(e, requests.RequestException), True)
        with mock.patch.object(socket, 'getaddrinfo', side_effect=socket.gaierror('nope')):
            check('unresolvable host blocked', is_allowed_api_url('http://nowhere.test/x'), False)
        for label, url in {
            'ftp': 'ftp://example.com/x', 'file': 'file:///etc/passwd', 'no scheme': 'example.com/x',
            'no host': 'http://', 'creds': 'http://u:p@example.com/x', 'bad port': 'http://example.com:99999/x',
            'non-ascii host': 'http://exämple.com/x', 'empty': '', 'none': None, 'number': 5,
            'url 501 chars': 'http://example.com/' + 'a' * 490, 'javascript': 'javascript:alert(1)',
            'localhost': 'http://localhost/x', 'loopback ip': 'http://127.0.0.1:9/x', 'ipv6 loopback': 'http://[::1]/x',
            'decimal ip': 'http://2130706433/x', 'short ip': 'http://127.1/x', 'zero': 'http://0.0.0.0/x',
        }.items():
            check('real DNS blocked: ' + label, is_allowed_api_url(url), False)
        check('local server unreachable in production mode', isinstance(err(fetch_json, BASE + '/ok'), FetchError), True)

    # ---------- fetch: dev mode (private allowed) ----------
    with override_settings(STREAM_ALLOW_PRIVATE_URLS=True):
        check('private allowed in dev', is_allowed_api_url(BASE + '/ok'), True)
        check('dev still refuses ftp', is_allowed_api_url('ftp://127.0.0.1/x'), False)
        check('dev still refuses creds', is_allowed_api_url('http://u:p@127.0.0.1/x'), False)
        check('valid json', fetch_json(BASE + '/ok'), {'data': {'amount': '42.5'}, 'n': 1})
        e = err(fetch_json, BASE + '/text')
        check('not json -> FetchError', (isinstance(e, FetchError), 'JSON' in str(e)), [(True, True)])
        e = err(fetch_json, BASE + '/deep')
        check('deeply nested json -> FetchError (no crash)', isinstance(e, FetchError), True)
        e = err(fetch_json, BASE + '/big')
        check('big reply with length refused', (isinstance(e, FetchError), 'large' in str(e)), [(True, True)])
        e = err(fetch_json, BASE + '/big-nolength')
        check('big reply without length refused', (isinstance(e, FetchError), 'large' in str(e)), [(True, True)])
        e = err(fetch_json, BASE + '/404')
        check('http 404 -> RequestException', isinstance(e, requests.RequestException), True)
        with mock.patch.object(services, 'TOTAL_TIMEOUT', 0.4):
            e = err(fetch_json, BASE + '/slow')
        check('slow drip refused', (isinstance(e, FetchError), 'slow' in str(e)), [(True, True)])

        with mock.patch.object(services, '_check_url', wraps=services._check_url) as spy:
            check('redirect followed', fetch_json(BASE + '/r1'), {'data': {'amount': '42.5'}, 'n': 1})
            check('every hop validated (2 checks)', spy.call_count, 2)
        with mock.patch.object(services, '_check_url', wraps=services._check_url) as spy:
            e = err(fetch_json, BASE + '/loop')
            check('redirect loop stopped', (isinstance(e, FetchError), 'redirect' in str(e)), [(True, True)])
            check('loop validated per hop (4 checks)', spy.call_count, services.MAX_REDIRECTS + 1)

        # DNS pinning: host name resolves ONCE, connection goes to that IP
        calls = []

        def counting_dns(host, port, *a, **k):
            if host == 'pin.test':
                calls.append(host)
                return fake_dns('127.0.0.1')(host, port)
            return REAL_GAI(host, port, *a, **k)

        with mock.patch.object(socket, 'getaddrinfo', counting_dns):
            check('pinned fetch works (name only known to our check)', fetch_json(f'http://pin.test:{PORT}/ok'), {'data': {'amount': '42.5'}, 'n': 1})
        check('host resolved exactly once', len(calls), 1)
        check('pin cleared after fetch', getattr(services._pin, 'map', None), None)

        # env proxies must be ignored
        old = os.environ.get('HTTP_PROXY')
        os.environ['HTTP_PROXY'] = 'http://127.0.0.1:9'
        try:
            check('HTTP_PROXY ignored', fetch_json(BASE + '/ok'), {'data': {'amount': '42.5'}, 'n': 1})
        finally:
            if old is None:
                os.environ.pop('HTTP_PROXY', None)
            else:
                os.environ['HTTP_PROXY'] = old

    # old helper still works
    check('extract_json_value dotted', services.extract_json_value({'a': [{'b': 5}]}, 'a.0.b'), 5)
    check('extract_json_value missing', services.extract_json_value({'a': 1}, 'a.b'), None)
    check('extract_json_value empty path', services.extract_json_value({'a': 1}, ''), None)
finally:
    server.shutdown()

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f"\n{len(rows)} checks, {len(fails)} FAIL")

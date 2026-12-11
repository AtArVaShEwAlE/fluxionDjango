import ipaddress
import json
import socket
import threading
import time
from urllib.parse import urljoin, urlparse

import requests
import urllib3.util.connection as _u3conn
from django.conf import settings

MAX_RESPONSE_BYTES = 1_000_000     # bigger replies are refused (stops memory bombs)
MAX_REDIRECTS = 3
TOTAL_TIMEOUT = 8.0                # seconds for the whole fetch, stops slow-drip replies
CONNECT_READ_TIMEOUT = (3, 5)


class FetchError(requests.RequestException):
    """Any problem validating or fetching an API URL. Message is safe to show the user.
    Subclass of RequestException so older `except requests.RequestException` code still catches it."""


def extract_json_value(data, path):
    """Walk a dotted path like 'data.0.price' through dicts/lists."""
    if not path:
        return None
    value = data
    for key in path.split('.'):
        if isinstance(value, dict):
            value = value.get(key)
        elif isinstance(value, list) and key.isdigit():
            try:
                value = value[int(key)]
            except IndexError:
                return None
        else:
            return None
    return value


# ---------- DNS pinning ----------
# We resolve the host name ONCE, check the IP, then force the socket to connect to exactly that IP.
# Without this, requests would resolve again and a hostile DNS server could answer
# "public IP" for our check and "127.0.0.1" for the real connection (DNS rebinding).
_pin = threading.local()

if not getattr(_u3conn.create_connection, '_fluxion_pinned', False):
    _orig_create_connection = _u3conn.create_connection

    def _pinned_create_connection(address, *args, **kwargs):
        pinned = getattr(_pin, 'map', None)
        if pinned:
            host, port = address
            ip = pinned.get(str(host).rstrip('.').lower())
            if ip:
                address = (ip, port)
        return _orig_create_connection(address, *args, **kwargs)

    _pinned_create_connection._fluxion_pinned = True
    _u3conn.create_connection = _pinned_create_connection


def _is_public(ip):
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped                       # ::ffff:127.0.0.1 is really 127.0.0.1
    return ip.is_global and not (ip.is_multicast or ip.is_reserved)


def _check_url(url):
    """Validate + resolve ONCE. Returns (host, port, ip). Raises FetchError (generic message, no IPs leaked)."""
    if not isinstance(url, str) or not url or len(url) > 500:
        raise FetchError('URL is not valid')
    try:
        parsed = urlparse(url)
        host = parsed.hostname
        port = parsed.port
    except ValueError:
        raise FetchError('URL is not valid')
    if parsed.scheme not in ('http', 'https') or not host:
        raise FetchError('URL must start with http:// or https://')
    if parsed.username or parsed.password:
        raise FetchError('Do not put a user name or password in the URL')
    if not host.isascii():
        raise FetchError('Use the ASCII (punycode) form of the host name')
    port = port or (443 if parsed.scheme == 'https' else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError, OSError):
        raise FetchError('Host name could not be resolved')
    try:
        ips = [ipaddress.ip_address(info[4][0].split('%')[0]) for info in infos]
    except ValueError:
        raise FetchError('Host address is not valid')
    if not ips:
        raise FetchError('Host name could not be resolved')
    if not settings.STREAM_ALLOW_PRIVATE_URLS and not all(_is_public(ip) for ip in ips):
        raise FetchError('This address is not allowed')
    return host, port, str(ips[0])


def is_allowed_api_url(url):
    """True if the URL passes the SSRF guard right now. Blocking DNS lookup: call via asyncio.to_thread."""
    try:
        _check_url(url)
        return True
    except FetchError:
        return False


def fetch_json(url):
    """Blocking. Call via asyncio.to_thread.
    Every hop (first request and each redirect) is validated, resolved once and pinned.
    Env proxies ignored, reply size and total time capped. Raises FetchError / requests errors."""
    deadline = time.monotonic() + TOTAL_TIMEOUT
    with requests.Session() as session:
        session.trust_env = False                      # no HTTP_PROXY surprises, pin stays valid
        for _hop in range(MAX_REDIRECTS + 1):
            host, _port, ip = _check_url(url)
            _pin.map = {host.rstrip('.').lower(): ip}
            try:
                response = session.get(
                    url, timeout=CONNECT_READ_TIMEOUT, allow_redirects=False, stream=True,
                    headers={'Accept': 'application/json', 'User-Agent': 'Fluxion/1.0'})
            finally:
                _pin.map = None
            try:
                if response.is_redirect:
                    url = urljoin(url, response.headers.get('Location', ''))
                    continue
                response.raise_for_status()
                length = response.headers.get('Content-Length', '')
                if length.isdigit() and int(length) > MAX_RESPONSE_BYTES:
                    raise FetchError('Response is too large')
                chunks, size = [], 0
                for chunk in response.iter_content(65536):
                    size += len(chunk)
                    if size > MAX_RESPONSE_BYTES:
                        raise FetchError('Response is too large')
                    if time.monotonic() > deadline:
                        raise FetchError('API is too slow')
                    chunks.append(chunk)
                try:
                    return json.loads(b''.join(chunks))
                except (ValueError, RecursionError):
                    raise FetchError('Response is not valid JSON')
            finally:
                response.close()
        raise FetchError('Too many redirects')

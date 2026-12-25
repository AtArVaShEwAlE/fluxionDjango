"""Import one table from a public PostgreSQL or MySQL server. The password is used once, never saved."""
import csv
import io
import ipaddress
import json
import logging
import socket
import ssl
from datetime import datetime

import certifi

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from core.limits import limit
from .models import Dataset
from .sheets import _cache, _store

logger = logging.getLogger(__name__)
MAX_ROWS = 200_000
PORTS = {'postgresql': 5432, 'mysql': 3306}


def public_address(host, port):
    """One IP address for the host. Refuses local and private networks."""
    try:
        found = {item[4][0] for item in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
    except (OSError, UnicodeError):
        raise ValueError('The host name was not found.')
    addresses = [ipaddress.ip_address(a) for a in found]
    if not addresses or not all(a.is_global and not a.is_multicast for a in addresses):
        raise ValueError('Local and private network addresses are not permitted.')
    return str(addresses[0])   # connect to this address, so DNS cannot change it after the check


def connect(kind, host, port, database, user, password):
    address = public_address(host, port)
    verify = settings.DB_IMPORT_VERIFY_TLS
    if kind == 'postgresql':
        import psycopg
        tls = {'sslmode': 'verify-full', 'sslrootcert': certifi.where()} if verify else {'sslmode': 'require'}
        return psycopg.connect(host=host, hostaddr=address, port=port, dbname=database, user=user,
                               password=password, connect_timeout=10,
                               options='-c statement_timeout=30000 -c default_transaction_read_only=on', **tls)

    import pymysql
    from pymysql.constants import CLIENT

    class TLSOnly(pymysql.connections.Connection):
        def _request_authentication(self):   # PyMySQL continues without TLS if the server has none
            if not self.server_capabilities & CLIENT.SSL:
                raise ssl.SSLError('The server does not offer TLS.')
            super()._request_authentication()

    tls = {'ssl_ca': certifi.where(), 'ssl_verify_cert': True, 'ssl_verify_identity': True} if verify \
        else {'ssl': {'check_hostname': False}}
    conn = TLSOnly(host=host, port=port, database=database, user=user, password=password, connect_timeout=10,
                   read_timeout=30, charset='utf8mb4', defer_connect=True, **tls)
    sock = socket.create_connection((address, port), timeout=10)   # checked address; TLS checks the name
    sock.settimeout(None)
    conn.connect(sock)
    with conn.cursor() as cursor:
        cursor.execute('SET SESSION TRANSACTION READ ONLY')
    return conn


def list_tables(cursor, kind):
    schema = "table_schema NOT IN ('pg_catalog', 'information_schema')" if kind == 'postgresql' \
        else 'table_schema = DATABASE()'
    cursor.execute(f'SELECT table_schema, table_name FROM information_schema.tables WHERE {schema} ORDER BY 1, 2')
    return {f'{s}.{t}': (s, t) for s, t in cursor.fetchall()}


def quoted(kind, name):
    mark = '"' if kind == 'postgresql' else '`'
    return mark + name.replace(mark, mark * 2) + mark


def read_table(cursor, kind, schema, table):
    cursor.execute(f'SELECT * FROM {quoted(kind, schema)}.{quoted(kind, table)} LIMIT {MAX_ROWS + 1}')
    text = io.StringIO()
    writer = csv.writer(text)
    writer.writerow([column[0] for column in cursor.description])
    count = 0
    while rows := cursor.fetchmany(2000):
        writer.writerows(rows)
        count += len(rows)
        if count > MAX_ROWS or text.tell() > settings.MAX_UPLOAD_SIZE:
            raise ValueError('The table is too large. The limit is 200,000 rows and 16 MB.')
    body = text.getvalue().encode('utf-8')
    if len(body) > settings.MAX_UPLOAD_SIZE:
        raise ValueError('The table is larger than 16 MB.')
    return body


@login_required
@require_POST
@limit('database', 20)
def database_import(request):
    """Without 'table': return the table names. With 'table': import it."""
    try:
        data = json.loads(request.body)
        kind = data['kind']
        default_port = PORTS[kind]
        port = int(data.get('port') or default_port)
        if not 1 <= port <= 65535:
            raise ValueError('The port is not correct.')
        if port not in settings.DB_IMPORT_PORTS:
            return JsonResponse({'error': f'Port {port} is not permitted.'}, status=400)
        login = [str(data[k]).strip() for k in ('host', 'database', 'user')]
        password = str(data['password'])
        table = str(data.get('table') or '')
    except (KeyError, TypeError, ValueError):
        return JsonResponse({'error': 'Complete all the connection fields.'}, status=400)
    if not all(login):
        return JsonResponse({'error': 'Complete all the connection fields.'}, status=400)

    try:
        conn = connect(kind, login[0], port, login[1], login[2], password)
        try:
            with conn.cursor() as cursor:
                tables = list_tables(cursor, kind)
                if not table:
                    return JsonResponse({'tables': list(tables)})
                if table not in tables:   # only a name from the server's own list reaches the SQL
                    raise ValueError('Table not found.')
                body = read_table(cursor, kind, *tables[table])
        finally:
            conn.close()
        stored = f'{request.user.id}_{datetime.now():%Y%m%d_%H%M%S_%f}_db.csv'
        df, info = _store(body, stored)
    except ValueError as error:
        return JsonResponse({'error': str(error)}, status=400)
    except Exception as error:   # driver errors can contain the login: log only the type
        logger.warning('Database import failed: %s', type(error).__name__)
        return JsonResponse({'error': 'Could not read the database. Check the fields, TLS and permissions.'}, status=400)

    dataset = Dataset.objects.create(owner=request.user, filename=stored,
                                     original_filename=f'{tables[table][1]}.csv'[:255],
                                     file_size=len(body), **info)
    _cache(dataset, df)
    return JsonResponse({'id': dataset.id, 'rows': dataset.rows})

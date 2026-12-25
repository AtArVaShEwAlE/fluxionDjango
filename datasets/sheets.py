"""Import a Google Sheet (link sharing on) as a CSV dataset, and refresh it later."""
import io
import json
import logging
import os
import re
import urllib.request
from datetime import datetime
from urllib.parse import urlparse

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods, require_POST

from core.limits import limit
from .models import Dataset
from .safety import check_shape
from .services import analyze_dataframe, clean_dataframe, delete_cache, read_dataframe, save_cache

logger = logging.getLogger(__name__)
SHEET_URL = re.compile(r'^https://docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]{20,100})(?:[/?#]|$)')


def export_url(url):
    """The CSV address is built here, so the server never opens an address the user typed."""
    match = SHEET_URL.match(url or '')
    if not match:
        raise ValueError('Paste a link that starts with https://docs.google.com/spreadsheets/d/')
    tab = re.search(r'[?#&]gid=(\d+)', url)
    return (f'https://docs.google.com/spreadsheets/d/{match[1]}/export?format=csv'
            + (f'&gid={tab[1]}' if tab else ''))


def allowed_host(url):
    parts = urlparse(url)
    host = parts.hostname or ''
    return parts.scheme == 'https' and (host == 'docs.google.com' or host.endswith('.googleusercontent.com'))


class GoogleOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed_host(newurl):   # a private sheet sends you to the sign-in page
            raise ValueError('Set the sheet to "Anyone with the link can view".')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_csv(url):
    try:
        with urllib.request.build_opener(GoogleOnly).open(export_url(url), timeout=15) as response:
            kind = response.headers.get_content_type()
            body = response.read(settings.MAX_UPLOAD_SIZE + 1)
    except OSError:
        raise ValueError('Google did not send the sheet. Check the link and the sharing setting.')
    if kind != 'text/csv':
        raise ValueError('Set the sheet to "Anyone with the link can view".')
    if len(body) > settings.MAX_UPLOAD_SIZE:
        raise ValueError('The sheet is larger than 16 MB.')
    return body


def _store(body, filename):
    """Write the CSV and check it. An old file is replaced only when the new one is good."""
    os.makedirs(settings.UPLOAD_ROOT, exist_ok=True)
    path = os.path.join(settings.UPLOAD_ROOT, filename)
    temp = path + '.new'
    with open(temp, 'wb') as out:
        out.write(body)
    try:
        df = read_dataframe(temp, 'csv')
        if df.empty:
            raise ValueError('The sheet is empty.')
        info = analyze_dataframe(df)
    except Exception:
        os.remove(temp)
        logger.exception('Could not read an imported table')
        raise ValueError('Could not read the data. Check that it has a header row and data rows.')
    try:
        check_shape(df)
    except ValueError:
        os.remove(temp)
        raise
    os.replace(temp, path)
    return df, info


def _cache(dataset, df):
    delete_cache(dataset)
    try:
        save_cache(dataset, clean_dataframe(df))
    except Exception:
        logger.exception('Could not write cache for dataset %s', dataset.pk)


@login_required
@require_http_methods(['GET', 'POST'])
@limit('sheets', 20)
def sheets(request):
    mine = Dataset.objects.filter(owner=request.user).exclude(source_url='')
    if request.method == 'GET':
        return JsonResponse({'sheets': [{'id': d.id, 'name': d.original_filename, 'rows': d.rows} for d in mine]})
    try:
        data = json.loads(request.body)
        url = data['url'].strip()[:500]
        name = str(data.get('name') or '').strip()[:100] or 'Google Sheet'
        stored = f'{request.user.id}_{datetime.now():%Y%m%d_%H%M%S_%f}_sheet.csv'
        body = fetch_csv(url)
        df, info = _store(body, stored)
    except (KeyError, TypeError, AttributeError, json.JSONDecodeError):
        return JsonResponse({'error': 'Send a sheet link.'}, status=400)
    except ValueError as error:
        return JsonResponse({'error': str(error)}, status=400)
    dataset = Dataset.objects.create(owner=request.user, filename=stored, original_filename=f'{name}.csv',
                                     file_size=len(body), source_url=url, **info)
    _cache(dataset, df)
    return JsonResponse({'id': dataset.id})


@login_required
@require_POST
@limit('refresh-sheet', 30)
def refresh_sheet(request, dataset_id):
    dataset = Dataset.objects.filter(owner=request.user, pk=dataset_id).exclude(source_url='').first()
    if not dataset:
        return JsonResponse({'error': 'Sheet not found.'}, status=404)
    try:
        body = fetch_csv(dataset.source_url)
        df, info = _store(body, dataset.filename)
    except ValueError as error:
        return JsonResponse({'error': str(error)}, status=400)
    for key, value in info.items():
        setattr(dataset, key, value)
    dataset.file_size = len(body)
    dataset.save()
    _cache(dataset, df)
    return JsonResponse({'id': dataset.id, 'rows': dataset.rows})

"""Data health: find common problems in a file and make a clean copy.
The original dataset is never changed, so 'undo' is: delete the copy."""
import json
import logging
import re
from datetime import datetime

import pandas as pd
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from core.limits import limit
from .models import Dataset
from .services import load_dataframe
from .sheets import _cache, _store

logger = logging.getLogger(__name__)

ISO = re.compile(r'^\d{4}[-/]\d{1,2}[-/]\d{1,2}$')
LOCAL = re.compile(r'^(\d{1,2})([-/.])(\d{1,2})\2\d{4}$')
WORDY = re.compile(r'^(\d{1,2}[ -][A-Za-z]{3,9}[ -]\d{4}|[A-Za-z]{3,9} \d{1,2},? \d{4})$')
NUMBER = re.compile(r'^[₹$]?\s*-?(\d+|\d{1,3}(,\d{2,3})+)(\.\d+)?$')


def _text(series):
    """Only the cells that are text."""
    return series[series.map(lambda v: isinstance(v, str)).astype(bool)].astype(str)


def fix_spaces(s):
    return s.map(lambda v: ' '.join(v.split()) if isinstance(v, str) else v)


def fix_case(s):
    """'pune', 'PUNE' and 'Pune' become the spelling used most."""
    text = _text(s)
    if text.nunique() > 200:
        return s
    best = text.groupby(text.str.lower()).agg(lambda g: g.value_counts().index[0])
    return s.map(lambda v: best.get(v.lower(), v) if isinstance(v, str) else v)


def fix_numbers(s):
    """'1,200' stored as text becomes 1200. All cells must be numbers."""
    text = _text(s).str.strip()
    if text.empty or len(text) != s.notna().sum() or not text.str.match(NUMBER).all():
        return s
    if text.str.match(r'^0\d').any():      # 007 is a code, not a number
        return s
    return pd.to_numeric(s.str.replace(r'[₹$,\s]', '', regex=True), errors='coerce')


def fix_dates(s):
    """Mixed date styles become YYYY-MM-DD. Only if every cell can be read."""
    text = _text(s).str.strip()
    if text.empty or len(text) != s.notna().sum():
        return s
    styles = {'iso' if ISO.match(v) else 'local' if LOCAL.match(v) else 'word' if WORDY.match(v) else None
              for v in text}
    if None in styles or styles == {'iso'}:
        return s
    parts = [LOCAL.match(v) for v in text if LOCAL.match(v)]
    day_first = any(int(m[1]) > 12 for m in parts)
    month_first = any(int(m[3]) > 12 for m in parts)
    if day_first and month_first:
        return s                           # cannot know which is the day
    out = s.copy()
    for i, v in text.items():
        parsed = pd.to_datetime(v, dayfirst=bool(LOCAL.match(v)) and not month_first, errors='coerce')
        if pd.isna(parsed):
            return s
        out[i] = parsed.strftime('%Y-%m-%d')
    return out


# order matters: spaces first, so that the other checks see clean text
FIXES = [('spaces', fix_spaces, 'Extra spaces'), ('case', fix_case, 'Same word, different capitals'),
         ('numbers', fix_numbers, 'Numbers stored as text'), ('dates', fix_dates, 'Mixed date formats')]


def _changed(before, after):
    if before.dtype != after.dtype:
        return int(before.notna().sum())
    return int(((before != after) & before.notna()).sum())


def check(df):
    """-> (score 0-100, issues). Each issue with an id can be fixed."""
    issues, work = [], df.copy()
    for kind, fix, label in FIXES:
        for col in work.columns:
            after = fix(work[col])
            n = _changed(work[col], after)
            if n:
                issues.append({'id': f'{kind}:{col}', 'text': f'{label} in {col}', 'count': n, 'on': True})
                work[col] = after
    empty = [c for c in work.columns if work[c].isna().all()]
    for col in empty:
        issues.append({'id': f'drop:{col}', 'text': f'Column {col} is empty', 'count': len(work), 'on': True})
    repeats = int(work.duplicated().sum())
    if repeats:
        # off by default: two equal sales can both be real
        issues.append({'id': 'duplicates', 'text': 'Repeated rows', 'count': repeats, 'on': False})
    for col in work.columns:
        n = int(work[col].isna().sum())
        if n and col not in empty:
            issues.append({'id': None, 'text': f'Missing values in {col} (not filled)', 'count': n, 'on': False})
    rows = max(len(df), 1)
    score = 100 - sum(min(25, max(2, round(100 * i['count'] / rows))) for i in issues)
    return max(score, 0), issues


def clean(df, chosen):
    """Apply only the chosen issue ids."""
    work = df.copy()
    for kind, fix, _ in FIXES:
        for col in work.columns:
            if f'{kind}:{col}' in chosen:
                work[col] = fix(work[col])
    work = work.drop(columns=[c for c in work.columns if f'drop:{c}' in chosen])
    if 'duplicates' in chosen:
        work = work.drop_duplicates()
    return work


@login_required
@require_http_methods(['GET', 'POST'])
@limit('data_health', 60)
def health(request, dataset_id):
    source = Dataset.objects.filter(pk=dataset_id, owner=request.user).first()
    if source is None:
        return JsonResponse({'success': False, 'error': 'Dataset not found.'}, status=404)
    try:
        df = load_dataframe(source)
        if request.method == 'GET':
            score, issues = check(df)
            return JsonResponse({'success': True, 'score': score, 'issues': issues, 'rows': len(df)})
        chosen = {str(i) for i in json.loads(request.body)['fixes']}
        if not chosen:
            raise ValueError('Select at least one fix.')
        body = clean(df, chosen).to_csv(index=False).encode('utf-8')
        if len(body) > settings.MAX_UPLOAD_SIZE:
            raise ValueError('The result is larger than 16 MB.')
        name = source.original_filename.rsplit('.', 1)[0][:90] + ' clean.csv'
        stored = f'{request.user.id}_{datetime.now():%Y%m%d_%H%M%S_%f}_clean.csv'
        new_df, info = _store(body, stored)
    except (KeyError, TypeError, json.JSONDecodeError):
        return JsonResponse({'success': False, 'error': 'Invalid request.'}, status=400)
    except (ValueError, OSError) as error:
        return JsonResponse({'success': False, 'error': str(error)}, status=400)
    dataset = Dataset.objects.create(owner=request.user, filename=stored, original_filename=name,
                                     file_size=len(body), **info)
    _cache(dataset, new_df)
    return JsonResponse({'success': True, 'id': dataset.id, 'name': name})

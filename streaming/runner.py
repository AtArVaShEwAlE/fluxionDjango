"""Phase 31B: runs ONE live source and hands every point to emit(event, data).
No websocket code here, so the same runner can later feed group viewers (31D) or be tested alone."""
import asyncio
import logging
import math
import random
import time

import pandas as pd
import requests

from datasets.services import load_dataframe

from .services import extract_json_value, fetch_json

logger = logging.getLogger(__name__)

SOURCE_MAX_SECONDS = 3600        # hard cap for one run
MAX_CONSECUTIVE_ERRORS = 10      # api source stops after this many failed polls in a row
MAX_DATASET_ROWS = 5000
MAX_LABEL_CHARS = 60


def to_finite_number(value):
    """API value -> float, or None if missing, not numeric, NaN or inf. Never invents data."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def build_dataset_rows(dataset, label_column, fields, limit=MAX_DATASET_ROWS):
    """[(label, {field_name: number})] from the cached dataset. Blocking (pandas): call via asyncio.to_thread.
    Missing / non-numeric cells are left out of the row, never turned into 0."""
    df = load_dataframe(dataset).head(limit)
    numeric = {f['name']: pd.to_numeric(df[f['path']], errors='coerce')
               for f in fields if f['path'] in df.columns}
    if not numeric:
        raise ValueError('The dataset columns of this source were not found')
    labels = df[label_column] if label_column in df.columns else None
    rows = []
    for i in range(len(df)):
        values = {}
        for name, series in numeric.items():
            number = series.iloc[i]
            if math.isfinite(number):
                values[name] = float(number)
        if not values:
            continue
        label = '' if labels is None else labels.iloc[i]
        label = str(i + 1) if (pd.isna(label) or label == '') else str(label)
        rows.append((label[:MAX_LABEL_CHARS], values))
    if not rows:
        raise ValueError('This dataset has no numeric rows for the chosen fields')
    return rows


async def run_source(cfg, emit, rows=None):
    """cfg = {'id', 'kind': sim|api|dataset, 'url', 'label_path', 'fields': [{'name','path'}],
              'poll_seconds', optional 'max_seconds'}
    rows = prepared by build_dataset_rows (dataset kind only).
    emit(event, data) is an async callable. Events: source_point, source_error, source_finished.
    Ends by itself with source_finished. When cancelled it emits nothing (the caller says 'stopped')."""
    sid = cfg['id']
    interval = max(0.0, float(cfg['poll_seconds']))
    deadline = time.monotonic() + cfg.get('max_seconds', SOURCE_MAX_SECONDS)

    async def point(label, values):
        await emit('source_point', {'source_id': sid, 'data': {
            'label': label, 'ts': time.strftime('%H:%M:%S'), 'v': values}})

    async def error(message):
        await emit('source_error', {'source_id': sid, 'message': str(message)[:200]})

    async def finish(reason):
        await emit('source_finished', {'source_id': sid, 'reason': reason})

    kind = cfg['kind']

    if kind == 'sim':
        count = 0
        while time.monotonic() < deadline:
            count += 1
            await point(f'Point {count}', {'value': random.randint(10, 100)})
            await asyncio.sleep(interval)
        return await finish('time limit')

    if kind == 'dataset':
        for label, values in rows or []:
            if time.monotonic() >= deadline:
                return await finish('time limit')
            await point(label, values)
            await asyncio.sleep(interval)
        return await finish('end of data')

    failures = 0                                           # kind == 'api'
    while time.monotonic() < deadline:
        try:
            data = await asyncio.to_thread(fetch_json, cfg['url'])
            values = {}
            for field in cfg['fields']:
                number = to_finite_number(extract_json_value(data, field['path']))
                if number is not None:
                    values[field['name']] = number
            if not values:
                raise ValueError('No numeric value at the field paths; point skipped')
            label = extract_json_value(data, cfg.get('label_path'))
            label = time.strftime('%H:%M:%S') if label is None or label == '' else str(label)
            await point(label[:MAX_LABEL_CHARS], values)
            failures = 0
        except asyncio.CancelledError:
            raise
        except (requests.RequestException, ValueError) as exc:
            failures += 1
            await error(exc)
            if failures >= MAX_CONSECUTIVE_ERRORS:
                return await finish('too many errors')
        except Exception:
            logger.exception('Unexpected error in live source %s', sid)
            await error('Internal error')
            return await finish('error')
        await asyncio.sleep(interval)
    await finish('time limit')

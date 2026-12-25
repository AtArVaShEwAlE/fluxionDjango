import asyncio
import logging
import math
import random
import re
import time

import pandas as pd
import requests
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from datasets.models import Dataset
from datasets.services import load_dataframe

from .hub import hub
from .models import LiveSource
from .runner import build_dataset_rows, run_source
from .services import extract_json_value, fetch_json, is_allowed_api_url

logger = logging.getLogger(__name__)

SIMULATION_SECONDS = 120
API_STREAM_SECONDS = 180
API_MAX_REQUESTS = 60
MIN_INTERVAL_MS = 100
MAX_INTERVAL_MS = 60_000
MAX_STREAMS = 8      # old live page uses 1-2, a canvas up to 6 sources
MAX_STREAM_ROWS = 5000 

def to_finite_number(value):
    """API value -> float, or None if missing, not numeric, NaN or inf. Never invents data."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def to_row_number(value):
    """Row number from the browser: whole number >= 1, else None (= open end)."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 1 else None


class StreamConsumer(AsyncJsonWebsocketConsumer):
    """One instance per browser connection. Messages both ways: {"event": str, "data": dict}."""

    EVENT_HANDLERS = {
        'join_live_session': 'on_join',
        'leave_live_session': 'on_leave',
        'start_simulation': 'on_start_simulation',
        'stream_from_dataset': 'on_stream_from_dataset',
        'stream_from_api': 'on_stream_from_api',
        'test_api_endpoint': 'on_test_api',
        'stop_stream': 'on_stop_stream',
        'start_source': 'on_start_source',      # Phase 31B: saved LiveSource (canvas)
        'stop_source': 'on_stop_source',
        'watch_board': 'on_watch_board',        # Phase 31D: a group member watches a shared live board
        'unwatch_board': 'on_unwatch_board',
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.tasks = {}      # session_id -> running asyncio.Task
        self.joined = set()  # channel-layer group names this connection joined
        self.watching = set()  # source ids this connection watches through the shared hub (31D)

    # ---------- connection lifecycle ----------

    async def connect(self):
        user = self.scope['user']
        if not user.is_authenticated:
            await self.close()          # rejected before accept -> HTTP 403
            return
        self.user = user
        await self.accept()
        await self.emit('connection_response', {'status': 'connected'})

    async def disconnect(self, code):
        await self.stop_watching()
        for task in list(self.tasks.values()):
            task.cancel()
        self.tasks.clear()
        for group in list(self.joined):
            await self.channel_layer.group_discard(group, self.channel_name)
        self.joined.clear()

    async def receive_json(self, content, **kwargs):
        if not isinstance(content, dict):
            return
        event = content.get('event')
        data = content.get('data')
        if not isinstance(data, dict):
            data = {}
        method = self.EVENT_HANDLERS.get(event)
        if method is None:
            await self.emit('error', {'message': f'Unknown event: {event}'})
            return
        try:
            await getattr(self, method)(data)
        except Exception as exc:
            logger.exception('Error handling %s', event)
            await self.emit('error', {'message': 'The request could not be processed.'})

    # ---------- helpers ----------

    async def emit(self, event, data):
        await self.send_json({'event': event, 'data': data})

    def group_name(self, session_id):
        safe = re.sub(r'[^A-Za-z0-9_.-]', '_', str(session_id))[:60]
        return f'live_{self.user.id}_{safe}'     # per-user: nobody can join another user's session

    async def ensure_joined(self, session_id):
        group = self.group_name(session_id)
        if group not in self.joined:
            await self.channel_layer.group_add(group, self.channel_name)
            self.joined.add(group)

    async def broadcast(self, session_id, event, data):
        await self.channel_layer.group_send(
            self.group_name(session_id),
            {'type': 'stream.message', 'event': event, 'data': data},
        )

    async def stream_message(self, message):
        """Receives group_send messages (type 'stream.message') and forwards to the browser."""
        await self.emit(message['event'], message['data'])

    async def valid_session(self, session_id):
        if session_id is None or session_id == '':
            await self.emit('error', {'message': 'session_id is required'})
            return False
        return True

    @staticmethod
    def clean_interval(value, default):
        try:
            value = int(value)
        except (TypeError, ValueError):
            value = default
        return max(MIN_INTERVAL_MS, min(value, MAX_INTERVAL_MS))

    async def launch(self, session_id, make_coro):
        """Start a background stream for this session (replaces a running one)."""
        key = str(session_id)
        if key not in self.tasks and len(self.tasks) >= MAX_STREAMS:
            await self.emit('error', {'message': f'Too many active streams (max {MAX_STREAMS})'})
            return False
        old = self.tasks.pop(key, None)
        if old:
            old.cancel()
        await self.ensure_joined(session_id)
        task = asyncio.create_task(make_coro())
        self.tasks[key] = task
        task.add_done_callback(lambda t, k=key: self.tasks.get(k) is t and self.tasks.pop(k, None))
        return True

    # ---------- event handlers (same names/payloads as Flask-SocketIO) ----------

    async def on_join(self, data):
        session_id = data.get('session_id')
        if not await self.valid_session(session_id):
            return
        await self.ensure_joined(session_id)
        await self.emit('joined_session', {'session_id': session_id})

    async def on_leave(self, data):
        session_id = data.get('session_id')
        group = self.group_name(session_id)
        if group in self.joined:
            await self.channel_layer.group_discard(group, self.channel_name)
            self.joined.discard(group)
        await self.emit('left_session', {'session_id': session_id})

    async def on_start_simulation(self, data):
        session_id = data.get('session_id')
        if not await self.valid_session(session_id):
            return
        interval = self.clean_interval(data.get('interval'), 1000)
        if await self.launch(session_id, lambda: self.simulate(session_id, interval)):
            await self.emit('simulation_started', {'session_id': session_id})

    async def on_stream_from_dataset(self, data):
        session_id = data.get('session_id')
        if not await self.valid_session(session_id):
            return
        x_column, y_column = data.get('x_column'), data.get('y_column')
        rows, error = await self.get_dataset_rows(
            data.get('dataset_id'), x_column, y_column,
            to_row_number(data.get('row_from')), to_row_number(data.get('row_to')))
        if rows is None:
            await self.emit('error', {'message': error})
            return
        interval = self.clean_interval(data.get('interval'), 1000)
        started = await self.launch(
            session_id, lambda: self.stream_rows(session_id, rows, interval))
        if started:
            await self.emit('dataset_stream_started', {'session_id': session_id})

    async def on_stream_from_api(self, data):
        session_id = data.get('session_id')
        if not await self.valid_session(session_id):
            return
        api_url = data.get('api_url')
        if not await asyncio.to_thread(is_allowed_api_url, api_url):
            await self.emit('error', {'message': 'API URL is not allowed'})
            return
        interval = self.clean_interval(data.get('interval'), 2000)
        value_path = data.get('value_path') or 'value'
        label_path = data.get('label_path') or 'label'
        await self.launch(
            session_id, lambda: self.poll_api(session_id, api_url, interval, value_path, label_path))

    async def on_test_api(self, data):
        api_url = data.get('api_url')
        if not await asyncio.to_thread(is_allowed_api_url, api_url):
            await self.emit('api_test_failed', {'message': 'API URL is not allowed'})
            return
        try:
            api_data = await asyncio.to_thread(fetch_json, api_url)
            await self.emit('api_test_success',
                            {'message': 'API endpoint is working!', 'sample_data': api_data})
        except requests.RequestException as exc:
            await self.emit('api_test_failed', {'message': f'API request failed: {exc}'})
        except Exception as exc:
            await self.emit('api_test_failed', {'message': 'The API test failed.'})

    async def on_stop_stream(self, data):
        session_id = data.get('session_id')
        task = self.tasks.pop(str(session_id), None)
        if task:
            task.cancel()        # Flask only *announced* the stop; this really stops it
        await self.emit('stream_stopped', {'session_id': session_id})

    # ---------- Phase 31B: saved sources (canvas) ----------

    @staticmethod
    def source_session(source_id):
        return f'src_{source_id}'

    async def source_problem(self, source_id, message):
        await self.emit('source_error', {'source_id': source_id, 'message': message})

    @database_sync_to_async
    def get_source_cfg(self, source_id):
        """Own source only. Returns (cfg, None) or (None, error message)."""
        source = (LiveSource.objects.filter(pk=source_id, owner=self.user)
                  .select_related('dataset').first())
        if source is None:
            return None, 'Source not found'
        if source.kind == 'dataset' and source.dataset is None:
            return None, 'The dataset of this source was deleted'
        return {
            'id': source.id, 'kind': source.kind, 'url': source.url, 'label_path': source.label_path,
            'fields': source.value_fields, 'poll_seconds': source.poll_seconds, 'dataset': source.dataset,
        }, None

    async def on_start_source(self, data):
        source_id = data.get('source_id')
        if isinstance(source_id, bool) or not isinstance(source_id, int):
            await self.source_problem(None, 'source_id must be a whole number')
            return
        cfg, error = await self.get_source_cfg(source_id)
        if cfg is None:
            await self.source_problem(source_id, error)
            return
        dataset = cfg.pop('dataset')
        rows = None
        if cfg['kind'] == 'api':
            if not await asyncio.to_thread(is_allowed_api_url, cfg['url']):
                await self.source_problem(source_id, 'API URL is not allowed')
                return
        elif cfg['kind'] == 'dataset':
            try:
                rows = await asyncio.to_thread(build_dataset_rows, dataset, cfg['label_path'], cfg['fields'])
            except ValueError as exc:
                await self.source_problem(source_id, str(exc))
                return
            except Exception:
                logger.exception('Could not load dataset for source %s', source_id)
                await self.source_problem(source_id, 'Dataset file could not be loaded')
                return

        session = self.source_session(source_id)

        async def emit_to_group(event, payload):
            await self.broadcast(session, event, payload)

        if await self.launch(session, lambda: run_source(cfg, emit_to_group, rows)):
            await self.emit('source_started', {'source_id': source_id})

    async def on_stop_source(self, data):
        source_id = data.get('source_id')
        if isinstance(source_id, bool) or not isinstance(source_id, int):
            await self.source_problem(None, 'source_id must be a whole number')
            return
        session = self.source_session(source_id)
        task = self.tasks.pop(session, None)
        if task:
            task.cancel()
        group = self.group_name(session)
        if group in self.joined:
            await self.channel_layer.group_discard(group, self.channel_name)
            self.joined.discard(group)
        await self.emit('source_stopped', {'source_id': source_id})

    # ---------- Phase 31D: watch a live board shared to a group ----------

    @database_sync_to_async
    def get_watch_plan(self, group_id, item_id):
        """Members only. {source_id: cfg} for every source of the shared board, or (None, error)."""
        from groups import services
        from groups.models import GroupLiveBoard
        if services.get_membership(self.user, group_id) is None:
            return None, 'Board not found'
        item = GroupLiveBoard.objects.filter(pk=item_id, group_id=group_id).select_related('canvas').first()
        if item is None:
            return None, 'Board not found'
        plan = {}
        for panel in item.canvas.panels.select_related('source__dataset'):
            source = panel.source
            if source.id in plan:
                continue
            plan[source.id] = {
                'id': source.id, 'kind': source.kind, 'url': source.url, 'label_path': source.label_path,
                'fields': source.value_fields, 'poll_seconds': source.poll_seconds, 'dataset': source.dataset,
            }
        return plan, None

    async def stop_watching(self):
        for source_id in list(self.watching):
            hub.unsubscribe(source_id, self)
            group = hub.group(source_id)
            if group in self.joined:
                await self.channel_layer.group_discard(group, self.channel_name)
                self.joined.discard(group)
        self.watching.clear()

    async def on_watch_board(self, data):
        group_id, item_id = data.get('group_id'), data.get('item_id')
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (group_id, item_id)):
            await self.emit('board_error', {'message': 'group_id and item_id must be whole numbers'})
            return
        await self.stop_watching()                       # one board per connection
        plan, error = await self.get_watch_plan(group_id, item_id)
        if plan is None:
            await self.emit('board_error', {'message': error})
            return
        started = []
        for source_id, cfg in plan.items():
            dataset = cfg.pop('dataset')
            rows = None
            if not hub.running(source_id):               # the first viewer prepares the data
                if cfg['kind'] == 'api' and not await asyncio.to_thread(is_allowed_api_url, cfg['url']):
                    await self.source_problem(source_id, 'API URL is not allowed')
                    continue
                if cfg['kind'] == 'dataset':
                    try:
                        rows = await asyncio.to_thread(build_dataset_rows, dataset, cfg['label_path'], cfg['fields'])
                    except ValueError as exc:
                        await self.source_problem(source_id, str(exc))
                        continue
                    except Exception:
                        logger.exception('Could not load dataset for shared source %s', source_id)
                        await self.source_problem(source_id, 'Dataset file could not be loaded')
                        continue
            group = hub.group(source_id)
            await self.channel_layer.group_add(group, self.channel_name)
            self.joined.add(group)
            hub.subscribe(source_id, self, cfg, rows, self.channel_layer)
            self.watching.add(source_id)
            for point in hub.recent(source_id):          # recent history for a late viewer
                await self.emit('source_point', {'source_id': source_id, 'data': point['data'], 'seq': point['seq']})
            started.append(source_id)
        await self.emit('board_watching', {'item_id': item_id, 'sources': started})

    async def on_unwatch_board(self, data):
        await self.stop_watching()
        await self.emit('board_unwatched', {})

    # ---------- background streams ----------

    @database_sync_to_async
    def get_dataset_rows(self, dataset_id, x_column, y_column, row_from=None, row_to=None):
        """(x, y) pairs from the full cached dataset, up to MAX_STREAM_ROWS.
        Returns (pairs, None) or (None, error message).
        Runs in a worker thread, so pandas never blocks the event loop."""
        try:
            dataset = Dataset.objects.get(pk=dataset_id, owner=self.user)
        except (Dataset.DoesNotExist, ValueError, TypeError):
            return None, 'Dataset not found or unauthorized'
        try:
            df = load_dataframe(dataset)
        except Exception:
            logger.exception('Could not load dataset %s for streaming', dataset_id)
            return None, 'Dataset file could not be loaded'

        for col in (x_column, y_column):
            if not isinstance(col, str) or col not in df.columns:
                return None, f'Unknown column: {col}'

        if row_from and row_to and row_to < row_from:
            return None, 'Rows: "to" must be at least "from"'
        df = df.iloc[(row_from or 1) - 1:row_to]      # 1-based, inclusive; row_index below counts from this slice
        if df.empty:
            return None, 'No rows in that range'
        xs = df[x_column].head(MAX_STREAM_ROWS)
        ys = pd.to_numeric(df[y_column].head(MAX_STREAM_ROWS), errors='coerce')
        pairs = []
        for x, y in zip(xs, ys):
            if not math.isfinite(y):      # NaN / inf would break JSON in the browser
                continue                   # skip missing values instead of faking 0
            pairs.append(('' if pd.isna(x) else str(x), float(y)))
        if not pairs:
            return None, f"Column '{y_column}' has no numeric values"
        return pairs, None

    async def simulate(self, session_id, interval_ms):
        start = time.monotonic()
        count = 0
        while time.monotonic() - start < SIMULATION_SECONDS:
            count += 1
            point = {
                'timestamp': time.strftime('%H:%M:%S'),
                'value': random.randint(10, 100),
                'label': f'Point {count}',
            }
            await self.broadcast(session_id, 'new_data_point', {'data': point, 'session_id': session_id})
            await asyncio.sleep(interval_ms / 1000)
        await self.broadcast(session_id, 'stream_finished', {'session_id': session_id})

    async def stream_rows(self, session_id, rows, interval_ms):
        try:
            for index, (x_value, y_value) in enumerate(rows):
                point = {'timestamp': x_value, 'value': y_value,
                         'label': x_value, 'row_index': index}
                await self.broadcast(session_id, 'new_data_point', {'data': point, 'session_id': session_id})
                await asyncio.sleep(interval_ms / 1000)
            await self.broadcast(session_id, 'stream_finished', {'session_id': session_id})
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception('Error streaming dataset')
            await self.broadcast(session_id, 'error',
                                 {'message': 'Error streaming dataset.', 'session_id': session_id})

    async def poll_api(self, session_id, api_url, interval_ms, value_path, label_path):
        start = time.monotonic()
        made = 0
        while time.monotonic() - start < API_STREAM_SECONDS and made < API_MAX_REQUESTS:
            made += 1   # every request counts toward the cap, even failed or unusable ones
            try:
                api_data = await asyncio.to_thread(fetch_json, api_url)
                value = to_finite_number(extract_json_value(api_data, value_path))
                if value is None:
                    await self.broadcast(session_id, 'api_error', {
                        'message': f"No numeric value at '{value_path}' in the API reply; point skipped",
                        'session_id': session_id})
                else:
                    label = extract_json_value(api_data, label_path)   # Flask used value_path here (bug)
                    timestamp = time.strftime('%H:%M:%S')
                    point = {
                        'timestamp': timestamp,
                        'value': value,
                        'label': timestamp if label is None or label == '' else str(label),
                    }
                    await self.broadcast(session_id, 'new_data_point', {'data': point, 'session_id': session_id})
            except asyncio.CancelledError:
                raise
            except requests.RequestException as exc:
                await self.broadcast(session_id, 'api_error',
                                     {'message': f'API error: {exc}', 'session_id': session_id})
            except Exception as exc:
                logger.exception('Error in API streaming')
                await self.broadcast(session_id, 'error',
                                     {'message': 'API streaming stopped.', 'session_id': session_id})
                return
            await asyncio.sleep(interval_ms / 1000)
        await self.broadcast(session_id, 'stream_finished', {'session_id': session_id})

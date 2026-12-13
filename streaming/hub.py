"""Phase 31D: ONE shared poller per live source, however many group members watch it.
The first viewer starts run_source(); later viewers just join its channel group. When the last viewer
leaves, the poller stops. A short backlog lets a late viewer see recent points at once.
Lives in the event loop of the server process (same as the websocket consumers)."""
import asyncio
import logging
from collections import deque

from .runner import run_source

logger = logging.getLogger(__name__)

BACKLOG = 60            # recent points kept per source for late viewers


class SourceHub:
    def __init__(self):
        self.entries = {}       # source_id -> {'task', 'viewers', 'recent', 'seq'}

    @staticmethod
    def group(source_id):
        return f'hub_src_{source_id}'

    def running(self, source_id):
        entry = self.entries.get(source_id)
        return bool(entry and entry['task'] is not None and not entry['task'].done())

    def viewer_count(self, source_id):
        entry = self.entries.get(source_id)
        return len(entry['viewers']) if entry else 0

    def recent(self, source_id):
        entry = self.entries.get(source_id)
        return list(entry['recent']) if entry else []

    def subscribe(self, source_id, viewer, cfg, rows, channel_layer):
        """Must be called inside the running event loop. Starts the poller if nobody is watching yet."""
        entry = self.entries.get(source_id)
        if entry is not None:
            entry['viewers'].add(viewer)
            return
        entry = {'task': None, 'viewers': {viewer}, 'recent': deque(maxlen=BACKLOG), 'seq': 0}
        group = self.group(source_id)

        async def emit(event, data):
            if event == 'source_point':
                entry['seq'] += 1
                data['seq'] = entry['seq']          # lets the browser drop a point it already has
                entry['recent'].append(data)
            await channel_layer.group_send(group, {'type': 'stream.message', 'event': event, 'data': data})

        async def go():
            try:
                await run_source(cfg, emit, rows)
            finally:
                if self.entries.get(source_id) is entry:
                    del self.entries[source_id]

        entry['task'] = asyncio.get_running_loop().create_task(go())
        self.entries[source_id] = entry

    def unsubscribe(self, source_id, viewer):
        entry = self.entries.get(source_id)
        if entry is None:
            return
        entry['viewers'].discard(viewer)
        if not entry['viewers']:
            del self.entries[source_id]
            if entry['task'] is not None:
                entry['task'].cancel()


hub = SourceHub()

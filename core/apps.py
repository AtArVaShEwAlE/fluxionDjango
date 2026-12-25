import atexit

from django.apps import AppConfig
from django.db import connections


def close_pools():
    """Stop database pool threads before Python exits."""
    for conn in connections.all():
        close = getattr(conn, 'close_pool', None)
        if close:
            close()


class CoreConfig(AppConfig):
    name = 'core'

    def ready(self):
        atexit.register(close_pools)
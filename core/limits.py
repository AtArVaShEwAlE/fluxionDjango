"""Small request limits, counted in the Django cache."""
from functools import wraps

from django.core.cache import cache
from django.http import JsonResponse


def count(key, window):
    """Add 1 to a counter that lives for `window` seconds. Returns the new count."""
    cache.add(key, 0, window)
    try:
        return cache.incr(key)
    except ValueError:   # the counter expired between add and incr
        cache.set(key, 1, window)
        return 1


def limit(name, times, window=600):
    """At most `times` POSTs per user in `window` seconds. Put it below login_required."""
    def wrap(view):
        @wraps(view)
        def inner(request, *args, **kwargs):
            if request.method == 'POST' and count(f'limit:{name}:{request.user.id}', window) > times:
                return JsonResponse({'success': False, 'error': 'Too many requests. Wait a few minutes.'},
                                    status=429)
            return view(request, *args, **kwargs)
        return inner
    return wrap

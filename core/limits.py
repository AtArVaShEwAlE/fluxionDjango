"""Small request limits, counted in the Django cache."""
import logging
from functools import wraps

from django.conf import settings
from django.core.cache import cache
from django.http import JsonResponse


security_log = logging.getLogger('fluxion.security')


def client_ip(request):
    """The visitor's address. Behind TRUSTED_PROXIES proxies it is that many entries from the right
    of X-Forwarded-For; entries further left are written by the visitor and are not trusted."""
    hops = settings.TRUSTED_PROXIES
    if hops:
        chain = [part.strip() for part in request.META.get('HTTP_X_FORWARDED_FOR', '').split(',') if part.strip()]
        if len(chain) >= hops:
            return chain[-hops]
    return request.META.get('REMOTE_ADDR', '?')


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
                security_log.warning('Rate limit %s: user %s', name, request.user.id)
                return JsonResponse({'success': False, 'error': 'Too many requests. Wait a few minutes.'},
                                    status=429)
            return view(request, *args, **kwargs)
        return inner
    return wrap

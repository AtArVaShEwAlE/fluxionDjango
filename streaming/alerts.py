"""Email the signed-in person when a live value crosses their limit. The open live page asks for it."""
import json
import logging
import math

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.mail import send_mail
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from core.limits import limit

logger = logging.getLogger(__name__)


@login_required
@require_POST
@limit('live_alert', 6, 3600)
def live_alert(request):
    try:
        data = json.loads(request.body)
        value, edge = float(data['value']), float(data['limit'])
        if not (math.isfinite(value) and math.isfinite(edge)) or data['rule'] not in ('above', 'below'):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        return JsonResponse({'success': False, 'error': 'Invalid request.'}, status=400)
    if not request.user.email:
        return JsonResponse({'success': False, 'error': 'Your account has no email address.'}, status=400)
    body = f'A live value is {data["rule"]} your limit.\n\nValue: {value:g}\nLimit: {edge:g}\n'
    try:
        send_mail('Fluxion live alert', body, settings.DEFAULT_FROM_EMAIL, [request.user.email])
    except Exception:
        logger.exception('Live alert mail failed')
        return JsonResponse({'success': False, 'error': 'Could not send the email.'}, status=502)
    return JsonResponse({'success': True})

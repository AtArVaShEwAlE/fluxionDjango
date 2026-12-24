"""Saved colour palettes: list, save and delete. Each user sees only their own."""
import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from .models import SavedPalette
from .options import HEX_COLOR, MAX_COLORS

MAX_PALETTES = 20


def _error(message, status=400):
    return JsonResponse({'error': message}, status=status)


@login_required
@require_http_methods(['GET', 'POST'])
def palettes(request):
    mine = SavedPalette.objects.filter(owner=request.user)
    if request.method == 'GET':
        return JsonResponse({'palettes': [p.to_dict() for p in mine]})

    try:
        data = json.loads(request.body)
        name = data['name'].strip()
        colors = data['colors']
    except (ValueError, KeyError, TypeError, AttributeError):
        return _error('Send a name and a list of colours.')
    if not name or len(name) > 40:
        return _error('Type a name with 1 to 40 characters.')
    if (not isinstance(colors, list) or not 1 <= len(colors) <= MAX_COLORS
            or not all(isinstance(c, str) and HEX_COLOR.match(c) for c in colors)):
        return _error(f'Use 1 to {MAX_COLORS} colours.')
    if not mine.filter(name=name).exists() and mine.count() >= MAX_PALETTES:
        return _error(f'You can save {MAX_PALETTES} palettes. Delete one first.')

    # the same name replaces the old palette
    palette, _ = SavedPalette.objects.update_or_create(
        owner=request.user, name=name, defaults={'colors': colors})
    return JsonResponse({'palette': palette.to_dict()})


@login_required
@require_http_methods(['DELETE'])
def delete_palette(request, palette_id):
    deleted, _ = SavedPalette.objects.filter(owner=request.user, pk=palette_id).delete()
    if not deleted:
        return _error('Palette not found.', 404)
    return JsonResponse({'ok': True})

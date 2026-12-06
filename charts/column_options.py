"""Values a filter can pick from, for the chart builder (Phase 29G). Owner only, one column at a time."""
import logging

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from datasets.filters import column_options
from datasets.models import Dataset
from datasets.services import load_dataframe

logger = logging.getLogger(__name__)


@login_required
@require_GET
def dataset_column_options(request, dataset_id):
    dataset = Dataset.objects.filter(pk=dataset_id, owner=request.user).first()
    if dataset is None:
        return JsonResponse({'success': False, 'error': 'Not found'}, status=404)
    col = request.GET.get('column', '')
    if col not in set(dataset.column_names or []):
        return JsonResponse({'success': False, 'error': 'Unknown column'}, status=400)
    try:
        return JsonResponse({'success': True, **column_options(load_dataframe(dataset), col)})
    except FileNotFoundError:
        return JsonResponse({'success': False, 'error': 'Dataset file is missing'}, status=404)
    except Exception as e:
        logger.exception('Error reading column options for dataset %s', dataset_id)
        return JsonResponse({'success': False, 'error': f'Error reading data: {e}'}, status=500)

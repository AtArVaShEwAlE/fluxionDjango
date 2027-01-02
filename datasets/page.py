"""One page for one dataset: health, trend, why, ask, data."""
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render

from .models import Dataset
from .services import load_dataframe
from .suggest import NOT_ADDITIVE, profile


@login_required
def dataset_page(request, dataset_id):
    dataset = get_object_or_404(Dataset, pk=dataset_id, owner=request.user)
    context = {'dataset': dataset, 'head': [], 'rows': [], 'examples': [], 'broken': False}
    try:
        df = load_dataframe(dataset)
        context['head'] = [str(c) for c in df.columns]
        context['rows'] = df.head(20).astype(object).where(df.head(20).notna(), '').values.tolist()
        _, nums, cats = profile(df)
        number = max((n for n in nums if not NOT_ADDITIVE.search(str(n))),
                     key=lambda n: abs(float(nums[n].sum())), default=None)
        if number is not None:
            context['examples'] = [f'total {number} by {c}' for c in list(cats)[:3]]
    except (ValueError, OSError):
        context['broken'] = True
    return render(request, 'dataset.html', context)

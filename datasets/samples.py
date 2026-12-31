"""Ready-made and random datasets, so a new person can try charts and forecasts without a file."""
import math
import random
from datetime import date, datetime, timedelta

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from core.limits import limit
from .models import Dataset
from .sheets import _cache, _store


def sample_csv():
    """Three years of daily shop sales: slow growth, a yearly season, two odd days."""
    noise = random.Random(7)   # same file every time
    lines = ['Date,Sales,Orders']
    for i in range(1095):
        day = date(2024, 1, 1) + timedelta(days=i)
        sales = 200 + i * 0.15 + 50 * math.sin(day.timetuple().tm_yday / 365 * 2 * math.pi) + noise.randint(-15, 15)
        if i in (400, 820):
            sales *= 3
        lines.append(f'{day},{round(sales)},{round(sales / 12)}')
    return ('\n'.join(lines) + '\n').encode('utf-8')


# name, first column, second column, starting level, units of the first per one of the second
THEMES = [('shop sales', 'Sales', 'Orders', 250, 12), ('website visits', 'Visits', 'Signups', 900, 40),
          ('gym attendance', 'Visits', 'New members', 120, 25), ('cafe revenue', 'Revenue', 'Customers', 400, 6),
          ('app downloads', 'Downloads', 'Reviews', 600, 30)]


def random_csv():
    """Two or three years of daily values: new theme, growth, season and surprises every time."""
    name, first, second, level, per = random.choice(THEMES)
    days = random.choice((730, 912, 1095))
    growth = random.uniform(-0.1, 0.35) * level / 365
    swing = random.uniform(0.05, 0.3) * level
    shift = random.uniform(0, 2 * math.pi)
    weekend = random.uniform(0.8, 1.4)
    odd = set(random.sample(range(days), 3))
    start = date(2024, 1, 1)
    lines = [f'Date,{first},{second}']
    for i in range(days):
        day = start + timedelta(days=i)
        value = level + i * growth + swing * math.sin(i / 365 * 2 * math.pi + shift) + random.gauss(0, level * 0.05)
        if day.weekday() >= 5:
            value *= weekend
        if i in odd:
            value *= random.uniform(2, 4)
        value = max(value, 0)
        lines.append(f'{day},{round(value)},{round(value / per)}')
    return f'Random {name}.csv', ('\n'.join(lines) + '\n').encode('utf-8')


@login_required
@require_POST
@limit('sample', 10)
def add_sample(request):
    if request.GET.get('kind') == 'random':
        title, body = random_csv()
    else:
        title, body = 'Sample shop sales.csv', sample_csv()
    stored = f'{request.user.id}_{datetime.now():%Y%m%d_%H%M%S_%f}_sample.csv'
    df, info = _store(body, stored)
    dataset = Dataset.objects.create(owner=request.user, filename=stored, original_filename=title,
                                     file_size=len(body), **info)
    _cache(dataset, df)
    return JsonResponse({'success': True, 'id': dataset.id})

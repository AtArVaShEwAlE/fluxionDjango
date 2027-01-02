import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
os.environ.setdefault('DJANGO_DEBUG', '1')
import django
django.setup()
import pandas as pd
from charts.ask import check_spec

df = pd.DataFrame({'Region': ['West', 'East', 'West'], 'Sales': [1, 2, 3], 'Price': [5, 6, 7]})
good = {'chart_type': 'bar', 'x': 'Region', 'y': 'Sales', 'filters': [{'column': 'Region', 'values': ['west']}]}
fails = 0


def rejected(**change):
    try:
        check_spec({**good, **change}, df)
    except ValueError:
        return True
    return False


for name, ok in (('good spec passes, value case fixed', check_spec(good, df)[3] == [{'c': 'Region', 'v': ['West']}]),
                 ('unknown column rejected', rejected(x='Password')),
                 ('unknown chart rejected', rejected(chart_type='script')),
                 ('text as number rejected', rejected(y='Region')),
                 ('sum of price rejected', rejected(y='Price')),
                 ('unknown filter value rejected', rejected(filters=[{'column': 'Region', 'values': ['Mars']}])),
                 ('wrong types rejected', rejected(x=['Region'])),
                 ('model error shown', rejected(error='no'))):
    fails += not ok
    print('OK  ' if ok else 'FAIL', name)
print(f'{fails} FAIL')
sys.exit(1 if fails else 0)

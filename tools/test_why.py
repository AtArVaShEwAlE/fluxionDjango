import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
os.environ.setdefault('DJANGO_DEBUG', '1')
import django
django.setup()
import pandas as pd
from datasets.why import explain

days = pd.date_range('2025-01-01', '2025-04-10')
df = pd.DataFrame([(d, r, 100 if not (d.month == 3 and r == 'West') else 20) for d in days for r in ('East', 'West')],
                  columns=['Date', 'Region', 'Sales'])
r = explain(df)
fails = 0
for name, ok in (('skips half month', r['after'] == '2025-03' and r['before'] == '2025-02'),
                 ('total change', r['change'] == r['new'] - r['old']),
                 ('West is the cause', r['drivers'][0]['groups'][0]['name'] == 'West'),
                 ('two parts add up', abs(r['rows_effect'] + r['average_effect'] - r['change']) < 1e-6)):
    fails += not ok
    print('OK  ' if ok else 'FAIL', name)
try:
    explain(df.drop(columns='Date'))
    fails += 1
except ValueError:
    print('OK   no date gives a clear message')
print(f'{fails} FAIL')
sys.exit(1 if fails else 0)

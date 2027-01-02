import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
os.environ.setdefault('DJANGO_DEBUG', '1')
import django
django.setup()
import numpy as np
import pandas as pd
from charts.auto_board import plan

rng = np.random.default_rng(3)
df = pd.DataFrame({'Date': pd.date_range('2025-01-01', periods=150).strftime('%Y-%m-%d'),
                   'Region': rng.choice(list('NSEW'), 150), 'Sales': rng.integers(1, 99, 150)})
out = plan(df)
fails = 0
for name, ok in (('has KPI card by month', out[0][1] == 'sparkline' and out[0][5] == 'month'),
                 ('has at most 4 main charts', 0 < sum(p[4] == 'm' for p in out) <= 4),
                 ('empty file gives no plan', plan(pd.DataFrame({'a': []})) == [])):
    fails += not ok
    print('OK  ' if ok else 'FAIL', name)
print(f'{fails} FAIL')
sys.exit(1 if fails else 0)

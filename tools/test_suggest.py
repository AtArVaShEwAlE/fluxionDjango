import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
import pandas as pd
from datasets.suggest import suggest

fails = 0
def check(name, ok):
    global fails
    fails += not ok
    print('OK  ' if ok else 'FAIL', name)

rng = np.random.default_rng(3)
n = 200
x = rng.uniform(10, 100, n)
df = pd.DataFrame({'Order ID': range(n), 'Date': pd.date_range('2025-01-01', periods=n).strftime('%Y-%m-%d'),
                   'Region': rng.choice(['N', 'S', 'E', 'W'], n), 'Ads': x, 'Sales': x * 5 + rng.normal(0, 8, n)})
out = suggest(df)
types = [i['type'] for i in out]
check('date gives line', 'line' in types)
check('linked numbers give scatter first', types[0] == 'scatter')
check('ID column not used', all('Order ID' not in [i['x'], *i['ys']] for i in out))
check('sorted by score', [i['score'] for i in out] == sorted([i['score'] for i in out], reverse=True))
prices = pd.DataFrame({'City': ['A', 'B', 'C'] * 30, 'Price': np.tile([10, 50, 90], 30) + rng.normal(0, 2, 90)})
types = [i['type'] for i in suggest(prices)]
check('price by group gives box plot, no sum charts', 'boxplot' in types and not {'bar', 'pie'} & set(types))
check('empty frame is safe', suggest(pd.DataFrame({'a': []})) == [])
print(f'{fails} FAIL')
sys.exit(1 if fails else 0)

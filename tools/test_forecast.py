import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from datasets.forecast import forecast

fails = 0
def check(name, ok):
    global fails
    fails += not ok
    print('OK  ' if ok else 'FAIL', name)

def refuses(values):
    try:
        forecast(values, 3)
    except ValueError:
        return True
    return False

line = forecast([10 + 2 * i for i in range(24)], 3)
check('straight line continues', line['method'] == 'trend' and line['values'] == [58.0, 60.0, 62.0])

pattern = [0, 5, 9, 4, 0, -3, -6, -2, 1, 6, 12, 20]
seasonal = [100 + i + pattern[i % 12] for i in range(48)]
res = forecast(seasonal, 12, season=12)
check('season found', res['method'] == 'trend + season' and res['error_pct'] < 0.5)
check('flat data stays flat', forecast([7] * 12, 4)['values'] == [7.0] * 4)
check('no negative sales', min(forecast([50 - 5 * i for i in range(11)], 5)['low']) >= 0)
noisy = forecast([10, 14, 9, 15, 11, 13, 8, 16, 10, 14, 12, 15], 6)
check('range holds value', all(a <= b <= c for a, b, c in zip(noisy['low'], noisy['values'], noisy['high'])))
check('periods limited to half the data', len(forecast(list(range(10)), 99)['values']) == 5)
check('too few points refused', refuses([1, 2, 3]))
check('gaps refused', refuses([1, 2, float('nan'), 4, 5, 6, 7, 8]))
import pandas as pd
from datasets.forecast_series import run_forecast

days = pd.date_range('2024-01-01', '2026-06-10')
frame = pd.DataFrame({'Date': days.strftime('%Y-%m-%d'), 'Sales': [10] * len(days)})
out = run_forecast(frame, 'Date', {'forecast': 6, 'series': [{'column': 'Sales'}]})
check('daily data grouped by month', out['meta']['date_bucket'] == 'month')
check('half month left out', out['labels'][-7] == '2026-05')
check('six months ahead', out['labels'][-1] == '2026-11')
check('series line up', all(len(s['values']) == len(out['labels']) for s in out['series']))
print(f'{fails} FAIL')
sys.exit(1 if fails else 0)

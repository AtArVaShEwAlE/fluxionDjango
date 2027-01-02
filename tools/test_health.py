import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
os.environ.setdefault('DJANGO_DEBUG', '1')
import django
django.setup()
import pandas as pd
from datasets.health import check, clean

df = pd.DataFrame({'City': ['Pune', ' pune', 'Pune', 'PUNE '], 'Amount': ['1,200', '300', '1,200', '50'],
                   'Date': ['2025-01-05', '13/01/2025', '2025-01-05', '5 Feb 2025'], 'Code': ['007', '008', '007', '009']})
score, issues = check(df)
ids = {i['id'] for i in issues}
out = clean(df, ids)
fails = 0
for name, ok in (('finds problems', score < 100),
                 ('one city spelling', set(out.City) == {'Pune'}),
                 ('text became numbers', out.Amount.sum() == 1550),
                 ('dates are ISO, day first', list(out.Date)[1] == '2025-01-13'),
                 ('codes keep zeros', list(out.Code)[0] == '007'),
                 ('repeated row removed', len(out) == 3),
                 ('original not changed', df.City[1] == ' pune'),
                 ('nothing chosen changes nothing', clean(df, set()).equals(df))):
    fails += not ok
    print('OK  ' if ok else 'FAIL', name)
print(f'{fails} FAIL')
sys.exit(1 if fails else 0)

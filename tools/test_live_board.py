"""Phase 31C tests: /live-board page (server side). JS logic is covered by the browser check in the notes."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from django.conf import settings
from django.test import Client
from accounts.models import User
from datasets.models import Dataset

rows = []


def check(label, got, expected):
    exp = expected if isinstance(expected, (list, tuple, set)) else [expected]
    ok = got in exp
    rows.append((('PASS' if ok else 'FAIL'), label, got, '/'.join(map(str, exp))))
    return ok


H = {'HTTP_HOST': 'localhost'}
User.objects.filter(username__startswith='zz_test_lb').delete()
ua = User.objects.create_user('zz_test_lba', 'zz_lba@example.com', 'Tst-pass-12345')
ub = User.objects.create_user('zz_test_lbb', 'zz_lbb@example.com', 'Tst-pass-12345')
uc = User.objects.create_user('zz_test_lbc', 'zz_lbc@example.com', 'Tst-pass-12345')
try:
    Dataset.objects.create(owner=ua, filename='zz_lb_a.csv', original_filename='mine-sales.csv', file_size=1,
                           rows=1, columns=2, column_names=['day', 'sales'])
    Dataset.objects.create(owner=ua, filename='zz_lb_x.csv', original_filename='</script><b>x', file_size=1,
                           rows=1, columns=1, column_names=['a<b'])
    Dataset.objects.create(owner=ub, filename='zz_lb_b.csv', original_filename='secret-of-b.csv', file_size=1,
                           rows=1, columns=1, column_names=['hidden_col'])

    check('anon redirected', Client(**H).get('/live-board').status_code, 302)
    a = Client(**H); a.force_login(ua)
    r = a.get('/live-board')
    body = r.content.decode()
    check('page ok', r.status_code, 200)
    check('has grid + builder ids', all(i in body for i in ('id="lbGrid"', 'id="lbSave"', 'id="lbPAdd"', 'id="lbSForm"')), True)
    check('has export controls', all(i in body for i in ('id="lbExportFmt"', 'id="lbExportBtn"', 'id="lbExportMsg"')), True)
    check('export formats offered', all(('value="%s"' % f) in body for f in ('png', 'jpeg', 'pdf', 'gif', 'video')), True)
    check('has share button + script', ('id="lbShare"' in body, 'live_board_share.js' in body), [(True, True)])
    check('loads export scripts', all(n in body for n in ('live_board_export.js', 'live_record.js', 'chart_anim_export.js')), True)
    check('has csrf token input', 'name="csrfmiddlewaretoken"' in body, True)
    check('loads board js + css', ('live_board.js' in body, 'live_board.css' in body, 'live_socket.js' in body, 'live_charts.js' in body), [(True, True, True, True)])
    check('own dataset listed', 'mine-sales.csv' in body, True)
    check('own columns listed', 'sales' in body, True)
    check("other user's dataset not leaked", ('secret-of-b' in body, 'hidden_col' in body), [(False, False)])
    check('markup in dataset name is escaped', ('</script><b>x' in body, 'a<b' in body), [(False, False)])
    check('page ok for user without datasets', (lambda c: (c.force_login(uc), c.get('/live-board').status_code)[1])(Client(**H)), 200)
    check('old live page still ok', a.get('/live-data').status_code, 200)
    for rel in ('static/js/live_board.js', 'static/js/live_board_export.js', 'static/js/live_board_share.js', 'static/js/group_live_board.js', 'static/js/group_live_boards.js', 'static/js/live_record.js', 'static/js/chart_anim_export.js', 'static/css/live_board.css'):
        check('file exists: ' + rel, os.path.exists(os.path.join(settings.BASE_DIR, rel)), True)
finally:
    User.objects.filter(username__startswith='zz_test_lb').delete()

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f"\n{len(rows)} checks, {len(fails)} FAIL")

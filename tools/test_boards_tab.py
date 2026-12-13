"""Phase 31: Boards page 'Live boards' tab (server side). The tab itself is built by static/js/boards_live.js."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from django.conf import settings
from django.test import Client
from django.urls import reverse
from accounts.models import User
from streaming.models import LiveCanvas, LivePanel, LiveSource

rows = []


def check(label, got, expected):
    exp = expected if isinstance(expected, (list, tuple, set)) else [expected]
    ok = got in exp
    rows.append((('PASS' if ok else 'FAIL'), label, got, '/'.join(map(str, exp))))
    return ok


H = {'HTTP_HOST': 'localhost'}
User.objects.filter(username__startswith='zz_test_bt').delete()
ua = User.objects.create_user('zz_test_bta', 'zz_bta@example.com', 'Tst-pass-12345')
ub = User.objects.create_user('zz_test_btb', 'zz_btb@example.com', 'Tst-pass-12345')
try:
    url = reverse('boards')
    check('anon redirected', Client(**H).get(url).status_code, 302)
    a = Client(**H); a.force_login(ua)
    body = a.get(url).content.decode()
    check('boards page ok', a.get(url).status_code, 200)
    check('has both tabs', ('id="libTabs"' in body, 'data-tab="boards"' in body, 'data-tab="live"' in body), [(True, True, True)])
    check('has live pane + new live board button', ('id="tabLive"' in body, 'id="liveGrid"' in body, 'id="newLiveBtn"' in body), [(True, True, True)])
    check('old boards content still there', ('id="newBoardBtn"' in body, 'id="tabBoards"' in body), [(True, True)])
    check('loads live tab + share scripts', ('boards_live.js' in body, 'live_board_share.js' in body, 'boards.js' in body), [(True, True, True)])
    check('new board button still points to create board', reverse('create_board') in body, True)
    for rel in ('static/js/boards_live.js', 'static/js/boards.js', 'static/js/live_board_share.js', 'static/css/boards.css'):
        check('file exists: ' + rel, os.path.exists(os.path.join(settings.BASE_DIR, rel)), True)

    # what the tab loads: only my live boards, with the numbers the cards show
    src = LiveSource.objects.create(owner=ua, name='s', kind='sim', poll_seconds=3, value_fields=[{'name': 'value', 'path': 'value'}])
    mine = LiveCanvas.objects.create(owner=ua, title='Mine')
    LivePanel.objects.create(canvas=mine, source=src, field='value', chart_type='line')
    LivePanel.objects.create(canvas=mine, source=src, field='value', chart_type='bar', position=1)
    LiveCanvas.objects.create(owner=ub, title='Not mine')
    data = a.get('/live-canvases').json()
    check('list has only mine', [(c['title'], c['panels_count']) for c in data['canvases']], [[('Mine', 2)]])
    check('list rows have what the card needs', sorted(data['canvases'][0].keys()), [['id', 'panels_count', 'title', 'updated_at']])
    check('card thumbnails: panels of a board', [(p['chart_type'], p['w']) for p in a.get(f'/live-canvas/{mine.id}').json()['canvas']['panels']], [[('line', 6), ('bar', 6)]])
    check('Run link target page opens', a.get(f'/live-board?canvas={mine.id}&run=1').status_code, 200)
    check("deleting another user's board is refused", a.delete(f'/live-canvas-delete/{LiveCanvas.objects.get(title="Not mine").id}').status_code, 404)
    check('delete my board', a.delete(f'/live-canvas-delete/{mine.id}').status_code, 200)
    check('list empty after delete', a.get('/live-canvases').json()['canvases'], [[]])
finally:
    User.objects.filter(username__startswith='zz_test_bt').delete()

w = max(len(r[1]) for r in rows)
for res, label, got, exp in rows:
    if res == 'FAIL':
        print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f"\n{len(rows)} checks, {len(fails)} FAIL")

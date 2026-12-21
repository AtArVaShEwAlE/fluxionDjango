import os, re, sys
from unittest import mock
from urllib.parse import urlparse
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from django.conf import settings
from django.core.cache import cache
from django.core.mail import EmailMessage
from django.test import Client
from accounts.models import User

rows = []


def check(label, got, expected):
    exp = expected if isinstance(expected, (list, tuple, set)) else [expected]
    ok = got in exp
    rows.append((('PASS' if ok else 'FAIL'), label, got, '/'.join(map(str, exp))))
    return ok


H = {'HTTP_HOST': 'localhost'}
PW = 'Tst-pass-12345'
NEW = 'Tst-new-pass-98765'
sent = []


def fake_send(self, fail_silently=False):   # collects mails, sends nothing, works with any mail backend
    sent.append(self)
    return 1


User.objects.filter(username__startswith='zz_test_').delete()
u1 = User.objects.create_user('zz_test_pr1', 'zz_pr1@example.com', PW)
u2 = User.objects.create_user('zz_test_pr2', 'zz_pr2@example.com', PW, is_active=False)
u3 = User.objects.create_user('zz_test_pr3', 'zz_pr3@example.com', PW)
u3.set_unusable_password()
u3.save()

try:
    with mock.patch.object(EmailMessage, 'send', fake_send):
        anon = Client(**H)

        # ---- pages ----
        check('GET /forgot-password', anon.get('/forgot-password').status_code, 200)
        check('request page has email field', 'name="email"' in anon.get('/forgot-password').content.decode(), True)
        check('GET /forgot-password/sent', anon.get('/forgot-password/sent').status_code, 200)
        check('GET /reset-password/done', anon.get('/reset-password/done').status_code, 200)
        check('login page links to forgot password', '/forgot-password' in anon.get('/login').content.decode(), True)
        check('reset link valid at most 1 day', settings.PASSWORD_RESET_TIMEOUT <= 86400, True)
        r = anon.get('/reset-password/abc/def')
        check('bad link: page shows', r.status_code, 200)
        check('bad link: says it does not work', 'does not work' in r.content.decode(), True)

        # ---- request: same answer for known and unknown email ----
        cache.clear(); sent.clear()
        r1 = Client(**H).post('/forgot-password', {'email': 'nobody-zz@example.com'})
        check('unknown email: redirect', r1.status_code, 302)
        check('unknown email: no mail', len(sent), 0)
        r2 = Client(**H).post('/forgot-password', {'email': 'zz_pr1@example.com'})
        check('known email: redirect', r2.status_code, 302)
        check('known email: same target as unknown', r2['Location'], r1['Location'])
        check('known email: target is the sent page', r2['Location'].endswith('/forgot-password/sent'), True)
        check('known email: 1 mail', len(sent), 1)
        m = sent[0] if sent else None
        check('mail goes to the account email', (m.to if m else None) == ['zz_pr1@example.com'], True)
        check('mail subject', m.subject if m else '', 'Reset your Fluxion password')
        body = m.body if m else ''
        check('mail names the username', 'zz_test_pr1' in body, True)
        link = re.search(r'https?://\S+/reset-password/\S+', body)
        check('mail has a reset link', bool(link), True)

        # ---- accounts that get no mail ----
        sent.clear()
        Client(**H).post('/forgot-password', {'email': 'zz_pr2@example.com'})
        check('inactive user: no mail', len(sent), 0)
        Client(**H).post('/forgot-password', {'email': 'zz_pr3@example.com'})
        check('unusable password: no mail', len(sent), 0)
        Client(**H).post('/forgot-password', {'email': 'ZZ_PR1@EXAMPLE.COM'})
        check('email in capitals works', len(sent), 1)
        cache.clear()   # the 5 posts above used up this IP's limit
        r = Client(**H).post('/forgot-password', {'email': 'not-an-email'})
        check('bad email format stays on the page', r.status_code, 200)

        # ---- the link ----
        if link:
            path = urlparse(link.group(0)).path
            C = Client(**H)
            r = C.get(path)
            check('link redirects to the set-password page', r.status_code == 302 and r['Location'].endswith('/set-password'), True)
            setpath = r['Location']
            page = C.get(setpath)
            check('set-password page', page.status_code, 200)
            check('set-password page has both fields', all(f'name="{n}"' in page.content.decode() for n in ('new_password1', 'new_password2')), True)
            r = C.post(setpath, {'new_password1': NEW, 'new_password2': NEW + 'x'})
            check('different passwords stay on the page', r.status_code, 200)
            r = C.post(setpath, {'new_password1': NEW, 'new_password2': NEW})
            check('new password: redirect', r.status_code, 302)
            check('new password: goes to done page', r['Location'].endswith('/reset-password/done'), True)
            check('login with the new password', Client(**H).login(username='zz_test_pr1', password=NEW), True)
            check('old password no longer works', Client(**H).login(username='zz_test_pr1', password=PW), False)
            r = Client(**H).get(path, follow=True)
            check('used link shows the page', r.status_code, 200)
            check('used link: says it does not work', 'does not work' in r.content.decode(), True)

        # ---- limits ----
        cache.clear(); sent.clear()
        c = Client(**H)
        codes = [c.post('/forgot-password', {'email': f'nobody{i}-zz@example.com'}).status_code for i in range(6)]
        check('5 requests from one IP pass', codes[:5] == [302] * 5, True)
        check('6th request from the same IP is blocked', codes[5], 429)
        cache.clear(); sent.clear()
        for _ in range(4):
            Client(**H).post('/forgot-password', {'email': 'zz_pr1@example.com'})
        check('4th mail to one email is not sent', len(sent), 3)
        r = Client(**H).post('/forgot-password', {'email': 'zz_pr1@example.com'})
        check('limit hides itself: still the sent page', r['Location'].endswith('/forgot-password/sent'), True)
finally:
    cache.clear()
    User.objects.filter(username__startswith='zz_test_').delete()

w = max(len(r[1]) for r in rows)
print(f"{'RES':<5} {'ROUTE/CHECK':<{w}} GOT  EXPECTED")
for res, label, got, exp in rows:
    print(f'{res:<5} {label:<{w}} {got}  {exp}')
fails = [r for r in rows if r[0] == 'FAIL']
print(f"\n{len(rows)} checks, {len(fails)} FAIL")

import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_DEBUG', '1')
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()
from django.conf import settings
from django.test import Client

settings.ALLOWED_HOSTS = ['testserver']
c, fails = Client(), 0


def check(name, ok):
    global fails
    fails += not ok
    print('PASS' if ok else 'FAIL', name)


for url in ['/', '/about', '/faq', '/contact', '/login', '/signup', '/privacy', '/terms']:
    h = c.get(url).content.decode()
    check(url, h.count('name="description"') == 1 and 'rel="canonical"' in h
          and 'og-image' in h and 'noindex' not in h)
check('reset page noindex', 'noindex' in c.get('/forgot-password').content.decode())
r = c.get('/robots.txt')
check('robots', r.status_code == 200 and b'Disallow: /admin/' in r.content and b'/shared' not in r.content)
r = c.get('/sitemap.xml')
check('sitemap', r.status_code == 200 and r.content.count(b'<loc>') == 8)
check('favicon', c.get('/favicon.ico').status_code == 302)
from django.test import RequestFactory
from core import error_views
rq = RequestFactory().get('/x')
for fn, code in [(error_views.forbidden, 403), (error_views.page_not_found, 404), (error_views.server_error, 500)]:
    r = fn(rq)
    check(f'error {code}', r.status_code == code and b'Go Home' in r.content)
settings.UMAMI_WEBSITE_ID = 'test-id'
check('analytics public', 'test-id' in c.get('/').content.decode())
check('analytics not on reset', 'test-id' not in c.get('/forgot-password').content.decode())
print(fails, 'FAIL')

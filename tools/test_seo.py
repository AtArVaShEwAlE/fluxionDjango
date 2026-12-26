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


for url in ['/', '/about', '/faq', '/contact', '/login', '/signup']:
    h = c.get(url).content.decode()
    check(url, h.count('name="description"') == 1 and 'rel="canonical"' in h
          and 'og-image' in h and 'noindex' not in h)
check('reset page noindex', 'noindex' in c.get('/forgot-password').content.decode())
r = c.get('/robots.txt')
check('robots', r.status_code == 200 and b'Disallow: /admin/' in r.content and b'/shared' not in r.content)
r = c.get('/sitemap.xml')
check('sitemap', r.status_code == 200 and r.content.count(b'<loc>') == 6)
check('favicon', c.get('/favicon.ico').status_code == 302)
print(fails, 'FAIL')

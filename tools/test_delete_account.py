# Account deletion. Uses an in-memory SQLite database: your data is not touched.
import os, shutil, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_DEBUG', '1')
os.environ.setdefault('FLUXION_DB_PASSWORD', 'unused')
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
from django.conf import settings
settings.DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
settings.UPLOAD_ROOT = tempfile.mkdtemp()
import django
django.setup()
from django.core.management import call_command
from django.test import Client

call_command('migrate', verbosity=0)
settings.ALLOWED_HOSTS = ['testserver']
from django.core.files.uploadedfile import SimpleUploadedFile
from accounts.models import User
from datasets.models import Dataset, StoredFile
from datasets.services import load_dataframe
fails = 0


def check(name, ok):
    global fails
    fails += not ok
    print('PASS' if ok else 'FAIL', name)


def wipe():
    shutil.rmtree(settings.UPLOAD_ROOT, ignore_errors=True)


from groups.models import Group

c = Client()
u = User.objects.create_user('t', 't@x.test', 'pw-12345')
c.force_login(u)
c.post('/upload', {'file': SimpleUploadedFile('a.csv', b'city,sales\nPune,10\n')})
c.post('/delete-account', {'password': 'no'})
check('wrong password keeps account', User.objects.filter(username='t').exists())
c.post('/create-group', {'name': 'g'}, content_type='application/json')
g = Group.objects.get()
other = User.objects.create_user('o', 'o@x.test', 'x')
g.memberships.create(user=other)
c.post('/delete-account', {'password': 'pw-12345'})
check('owner of shared group is blocked', User.objects.filter(username='t').exists())
g.memberships.filter(user=other).delete()
check('profile has button', b'delete-account' in c.get('/profile').content)
r = c.post('/delete-account', {'password': 'pw-12345'})
check('account deleted', r.status_code == 302 and not User.objects.filter(username='t').exists())
check('data and files deleted', not Dataset.objects.exists() and not StoredFile.objects.exists() and not Group.objects.exists())
check('logged out', c.get('/profile').status_code == 302)
wipe()
print(fails, 'FAIL')

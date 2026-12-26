# Uploads must survive a wiped disk. Uses an in-memory SQLite database: your data is not touched.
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


c = Client()
c.force_login(User.objects.create_user('t', password='x'))
c.post('/upload', {'file': SimpleUploadedFile('a.csv', b'city,sales\nPune,10\nNashik,20\n')})
ds = Dataset.objects.get()
check('upload stored', StoredFile.objects.count() >= 1)
wipe()
check('data after wipe', load_dataframe(ds)['sales'].sum() == 30)
wipe()
r = c.get(f'/download-dataset/{ds.pk}')
check('download after wipe', r.status_code == 200 and b'Nashik' in r.content)
ds.delete()
check('delete removes copies', StoredFile.objects.count() == 0)

c.post('/create-group', {'name': 'g'}, content_type='application/json')
from groups.models import Group, GroupMedia
g = Group.objects.first()
check('group created', g is not None)
if g:
    png = b'\x89PNG\r\n\x1a\n' + b'0' * 100
    r = c.post(f'/group-media-upload/{g.pk}', {'file': SimpleUploadedFile('p.png', png)})
    item = GroupMedia.objects.first()
    check('media upload', item is not None)
    if item:
        wipe()
        r = c.get(f'/group-media-file/{g.pk}/{item.pk}')
        check('media after wipe', r.status_code == 200 and b''.join(r.streaming_content) == png)
        item.delete()
        check('media copy removed', StoredFile.objects.count() == 0)
wipe()
print(fails, 'FAIL')

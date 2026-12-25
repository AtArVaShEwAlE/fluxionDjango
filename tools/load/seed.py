"""Make (or with --clean, remove) load-test users, each with a 20,000 row dataset and one chart.
Writes their session ids to sessions.json, so the load test does not use the login page."""
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

from accounts.models import User
from charts.models import Chart
from datasets.models import Dataset

FILE = os.path.join(os.path.dirname(__file__), 'sessions.json')
USERS = 20

User.objects.filter(username__startswith='zz_load_').delete()
if os.path.exists(FILE):
    os.remove(FILE)
if '--clean' in sys.argv:
    sys.exit('Load-test data removed.')

settings.ALLOWED_HOSTS = ['testserver']
random.seed(1)
CSV = ('region,sales,cost\n' + ''.join(
    f'{random.choice("NSEW")},{random.randint(1, 999)},{random.randint(1, 500)}\n' for _ in range(20_000))).encode()
out = []
for n in range(USERS):
    user = User.objects.create_user(f'zz_load_{n}', f'zz_load_{n}@example.com', os.urandom(16).hex())
    client = Client()
    client.force_login(user)
    reply = client.post('/upload', {'file': SimpleUploadedFile('load.csv', CSV)}, secure=True)
    dataset = Dataset.objects.get(pk=reply.json()['data']['id'])
    chart = Chart.objects.create(owner=user, dataset=dataset, title='load', chart_type='bar',
                                 config={'x_axis': 'region', 'y_axis': 'sales', 'color_scheme': 'default',
                                         'chart_options': {}})
    out.append({'session': client.cookies[settings.SESSION_COOKIE_NAME].value,
                'dataset': dataset.id, 'chart': chart.id})
with open(FILE, 'w') as handle:
    json.dump(out, handle)
print(f'{USERS} users ready.')

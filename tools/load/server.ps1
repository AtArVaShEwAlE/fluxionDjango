# Production-like local server for load tests (DEBUG off). Run from the project folder.
# Usage: tools\load\server.ps1 seed | serve | clean
param([string]$step = 'serve')
$env:DJANGO_DEBUG = '0'
$env:DJANGO_SECRET_KEY = 'local-load-test-only-0123456789-abcdefghijklmnopqrstuvwxyz'
$env:DJANGO_ALLOWED_HOSTS = '127.0.0.1,localhost'
if ($step -eq 'seed') { python manage.py collectstatic --noinput -v 0; python tools\load\seed.py }
elseif ($step -eq 'clean') { python tools\load\seed.py --clean }
else { daphne -b 127.0.0.1 -p 8000 --access-log NUL config.asgi:application }

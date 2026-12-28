# Fluxion

Turn a CSV or Excel file into charts, reports and live boards, then share them with a link.

**Live demo:** https://fluxion-svm8.onrender.com
(free hosting: the first visit can take about a minute while the server wakes up)

## Features

- **Data sources:** CSV/Excel upload, Google Sheets, database import, dataset blending and cleaning
- **Charts:** 30 chart types and widgets, custom colour palettes, PDF and image export
- **Reports and boards:** combine charts into reports and dashboards with slicers
- **Live data:** streaming charts and live boards over WebSockets
- **Sharing:** public links for charts, reports and boards
- **Groups:** shared workspaces with chat, comments, media and presence
- **Accounts:** sign up, password reset by email, self-serve account deletion

## Tech stack

| Layer | Used |
|---|---|
| Backend | Python, Django 6, Django Channels, Daphne (ASGI) |
| Data | PostgreSQL, pandas, NumPy |
| Frontend | Django templates, JavaScript, CSS, Chart.js |
| Hosting | Render (web service and PostgreSQL), Brevo SMTP, WhiteNoise |

## Engineering notes

- **Uploads on an ephemeral disk:** the host wipes local files on restart. A compressed copy of each
  upload is kept in PostgreSQL and restored to disk when it is next read (`datasets/filestore.py`).
- **Safe account deletion:** it is blocked while the user owns a group that has other members.
- **Privacy:** private pages are `noindex` by default, and public pages opt in.

## Run locally (Windows PowerShell)

Needs Python 3.13 and PostgreSQL with a database `fluxion` and a user `fluxion_user`.

```powershell
git clone https://github.com/AtArVaShEwAlE/fluxionDjango
cd fluxionDjango
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
$env:DJANGO_DEBUG="1"
$env:FLUXION_DB_PASSWORD="<your database password>"
python manage.py migrate
python manage.py runserver
```

## Tests

```powershell
python tools\test_filestore.py
python tools\test_delete_account.py
python tools\test_seo.py
```

## Author

Atharva · [GitHub](https://github.com/AtArVaShEwAlE)

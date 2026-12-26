from django.http import HttpResponse
from django.templatetags.static import static
from django.shortcuts import redirect
from django.urls import reverse

# Public pages only. Never add share-token links here.
PUBLIC_PAGES = ['landing', 'about', 'faq', 'contact', 'signup', 'login', 'privacy', 'terms']

# Private app prefixes. Shared pages stay crawlable so link previews work;
# their noindex tag keeps them out of search.
PRIVATE_PREFIXES = [
    'admin/', 'dashboard', 'profile', 'change-password', 'reset-password', 'forgot-password',
    'upload', 'dataset', 'database-import', 'sheets', 'blend', 'clean-dataset',
    'chart', 'create-', 'reports', 'boards', 'view-board', 'live-', 'group', 'join-group',
    'debug-routes',
]


def robots_txt(request):
    lines = ['User-agent: *']
    lines += [f'Disallow: /{p}' for p in PRIVATE_PREFIXES]
    lines.append(f'Sitemap: {request.build_absolute_uri(reverse("sitemap"))}')
    return HttpResponse('\n'.join(lines) + '\n', content_type='text/plain')


def sitemap_xml(request):
    urls = ''.join(f'<url><loc>{request.build_absolute_uri(reverse(n))}</loc></url>'
                   for n in PUBLIC_PAGES)
    xml = ('<?xml version="1.0" encoding="UTF-8"?>'
           f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>')
    return HttpResponse(xml, content_type='application/xml')


def favicon(request):
    return redirect(static('img/favicon.ico'))

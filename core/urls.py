from django.urls import path
from . import seo_views, views

urlpatterns = [
    path('', views.landing, name='landing'),
    path('robots.txt', seo_views.robots_txt, name='robots'),
    path('sitemap.xml', seo_views.sitemap_xml, name='sitemap'),
    path('favicon.ico', seo_views.favicon),
    path('about', views.about, name='about'),
    path('contact', views.contact, name='contact'),
    path('privacy', views.privacy, name='privacy'),
    path('terms', views.terms, name='terms'),
    path('faq', views.faq, name='faq'),
    path('debug-routes', views.debug_routes, name='debug_routes'),
]
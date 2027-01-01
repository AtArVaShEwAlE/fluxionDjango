from django.urls import path
from . import alerts, canvas_api, views
urlpatterns = [
    path('live-data', views.live_data, name='live_data'),
    path('live-alert', alerts.live_alert, name='live_alert'),
    path('live-board', views.live_board, name='live_board'),
    path('live-sources', canvas_api.live_sources, name='live_sources'),
    path('live-source-save', canvas_api.live_source_save, name='live_source_save'),
    path('live-source-delete/<int:source_id>', canvas_api.live_source_delete, name='live_source_delete'),
    path('live-canvases', canvas_api.live_canvases, name='live_canvases'),
    path('live-canvas/<int:canvas_id>', canvas_api.live_canvas, name='live_canvas'),
    path('live-canvas-save', canvas_api.live_canvas_save, name='live_canvas_save'),
    path('live-canvas-delete/<int:canvas_id>', canvas_api.live_canvas_delete, name='live_canvas_delete'),
]

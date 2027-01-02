from django.urls import path
from . import blend, compare, database, forecast_save, health, page, samples, why, sheets, views

urlpatterns = [
    path('dashboard', views.dashboard, name='dashboard'),
    path('upload', views.upload_file, name='upload'),
    path('sheets', sheets.sheets, name='sheets'),
    path('blend', blend.blend, name='blend'),
    path('compare', compare.compare, name='compare'),
    path('dataset-columns/<int:dataset_id>', compare.columns, name='dataset_columns'),
    path('dataset-trend/<int:dataset_id>', compare.trend, name='dataset_trend'),
    path('sample-dataset', samples.add_sample, name='add_sample'),
    path('dataset-forecast/<int:dataset_id>', forecast_save.save_forecast, name='save_forecast'),
    path('why-change/<int:dataset_id>', why.why_change, name='why_change'),
    path('data/<int:dataset_id>', page.dataset_page, name='dataset_page'),
    path('data-health/<int:dataset_id>', health.health, name='data_health'),
    path('database-import', database.database_import, name='database_import'),
    path('refresh-sheet/<int:dataset_id>', sheets.refresh_sheet, name='refresh_sheet'),
    path('clean-dataset/<int:dataset_id>', views.clean_dataset, name='clean_dataset'),
    path('download-dataset/<int:dataset_id>', views.download_dataset, name='download_dataset'),
    path('get-dataset-columns/<int:dataset_id>', views.get_dataset_columns, name='get_dataset_columns'),
    path('dataset-data/<int:dataset_id>', views.dataset_data, name='dataset_data'),
    path('chart-suggestions/<int:dataset_id>', views.chart_suggestions, name='chart_suggestions'),
    path('get-dataset/<int:dataset_id>', views.get_dataset, name='get_dataset'),
    path('dataset-rows/<int:dataset_id>', views.dataset_rows, name='dataset_rows'),
    path('delete-dataset/<int:dataset_id>', views.delete_dataset, name='delete_dataset'),
]
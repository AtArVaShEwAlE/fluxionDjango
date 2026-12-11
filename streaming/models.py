from django.conf import settings
from django.db import models


class LiveSource(models.Model):
    """One data feed (API endpoint, dataset or demo). Several panels can read ONE source."""
    KIND_CHOICES = [('api', 'API endpoint'), ('dataset', 'My dataset'), ('sim', 'Simulated demo')]

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name='live_sources')
    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    url = models.CharField(max_length=500, blank=True)               # kind=api
    dataset = models.ForeignKey('datasets.Dataset', null=True, blank=True,
                                on_delete=models.SET_NULL, related_name='+')   # kind=dataset
    label_path = models.CharField(max_length=200, blank=True)        # api: JSON path, dataset: column
    value_fields = models.JSONField(default=list)                    # [{"name": "price", "path": "data.amount"}]
    poll_seconds = models.PositiveIntegerField(default=3)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name', 'id']
        constraints = [models.UniqueConstraint(fields=['owner', 'name'], name='live_source_unique_name')]

    def to_dict(self, panels_count=None):
        ds = self.dataset
        return {
            'id': self.id,
            'name': self.name,
            'kind': self.kind,
            'url': self.url,
            'dataset_id': self.dataset_id,
            'dataset_name': ds.original_filename if ds else '',
            'dataset_missing': self.kind == 'dataset' and ds is None,
            'label_path': self.label_path,
            'value_fields': self.value_fields,
            'poll_seconds': self.poll_seconds,
            'panels_count': panels_count if panels_count is not None else self.panels.count(),
        }

    def __str__(self):
        return self.name


class LiveCanvas(models.Model):
    """A board of live panels on one big canvas."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name='live_canvases')
    title = models.CharField(max_length=120)
    config = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-id']

    def to_dict(self, panels=None):
        panels = list(self.panels.all()) if panels is None else panels
        return {
            'id': self.id,
            'title': self.title,
            'settings': self.config,
            'panels': [p.to_dict() for p in panels],
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat(),
        }

    def __str__(self):
        return self.title


class LivePanel(models.Model):
    """One chart on the canvas: reads ONE field of ONE source, own chart type, own grid tile."""
    canvas = models.ForeignKey(LiveCanvas, on_delete=models.CASCADE, related_name='panels')
    source = models.ForeignKey(LiveSource, on_delete=models.RESTRICT, related_name='panels')
    field = models.CharField(max_length=40)          # a name from source.value_fields
    chart_type = models.CharField(max_length=20)
    title = models.CharField(max_length=120, blank=True)
    scheme = models.CharField(max_length=20, default='default')
    max_points = models.PositiveSmallIntegerField(default=20)
    options = models.JSONField(default=dict, blank=True)
    grid_x = models.PositiveSmallIntegerField(default=0)
    grid_y = models.PositiveSmallIntegerField(default=0)
    grid_w = models.PositiveSmallIntegerField(default=6)
    grid_h = models.PositiveSmallIntegerField(default=4)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['position', 'id']

    def to_dict(self):
        return {
            'id': self.id,
            'source_id': self.source_id,
            'field': self.field,
            'chart_type': self.chart_type,
            'title': self.title,
            'scheme': self.scheme,
            'max_points': self.max_points,
            'options': self.options,
            'x': self.grid_x, 'y': self.grid_y, 'w': self.grid_w, 'h': self.grid_h,
        }

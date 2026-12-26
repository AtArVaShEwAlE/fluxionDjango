from django.conf import settings
from django.db import models
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
import os
from . import filestore
from .services import delete_cache

class Dataset(models.Model):
    """Uploaded file metadata. Raw file lives in UPLOAD_ROOT."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name='datasets')
    filename = models.CharField(max_length=255)            # unique stored name
    original_filename = models.CharField(max_length=255)
    file_size = models.IntegerField()                      # bytes
    rows = models.IntegerField()
    columns = models.IntegerField()
    column_names = models.JSONField(default=list)
    data_types = models.JSONField(default=dict)
    preview_data = models.JSONField(default=list)          # first 10 rows
    column_stats = models.JSONField(default=dict, blank=True)
    upload_date = models.DateTimeField(auto_now_add=True)
    source_url = models.CharField(max_length=500, blank=True, default='')   # Google Sheet link

    class Meta:
        ordering = ['-upload_date']

    def to_dict(self):
        return {
            'id': self.id,
            'filename': self.original_filename,
            'file_size': self.file_size,
            'rows': self.rows,
            'columns': self.columns,
            'column_names': self.column_names,
            'data_types': self.data_types,
            'preview': self.preview_data,
            'column_stats': self.column_stats or {},
            'upload_date': self.upload_date.isoformat(),
        }

    def __str__(self):
        return self.original_filename

@receiver(post_delete, sender=Dataset)
def remove_dataset_cache(sender, instance, **kwargs):
    delete_cache(instance)
    filestore.forget(os.path.join(settings.UPLOAD_ROOT, os.path.basename(instance.filename)))
    try:    # also remove the raw upload, so deletes leave no orphan file
        os.remove(os.path.join(settings.UPLOAD_ROOT, os.path.basename(instance.filename)))
    except OSError:
        pass

class StoredFile(models.Model):
    """Compressed copy of one file under UPLOAD_ROOT (see filestore.py)."""
    name = models.CharField(max_length=300, unique=True)
    digest = models.CharField(max_length=64)
    data = models.BinaryField()


@receiver(post_save, sender=Dataset)
def keep_dataset_file(sender, instance, **kwargs):
    filestore.save(os.path.join(settings.UPLOAD_ROOT, os.path.basename(instance.filename)))

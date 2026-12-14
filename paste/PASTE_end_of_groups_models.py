# ---- append to groups/models.py (needs: import os, from django.db.models.signals import post_delete, from django.dispatch import receiver) ----
class GroupMedia(models.Model):
    """A file a member uploaded to a group (Phase 31). Stored privately under UPLOAD_ROOT/group_media/<group id>/."""
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='media_files')
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name='group_media_uploaded')
    original_name = models.CharField(max_length=150)
    stored_name = models.CharField(max_length=40, unique=True)     # random, never the user's file name
    mime = models.CharField(max_length=60)                          # decided from the file's bytes, not trusted from the browser
    kind = models.CharField(max_length=10)                          # image | gif | video | pdf | other
    size = models.BigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [models.Index(fields=['group', '-created_at'])]

    def __str__(self):
        return self.original_name


@receiver(post_delete, sender=GroupMedia)
def remove_group_media_file(sender, instance, **kwargs):
    try:
        os.remove(os.path.join(settings.UPLOAD_ROOT, 'group_media', str(instance.group_id), os.path.basename(instance.stored_name)))
    except OSError:
        pass

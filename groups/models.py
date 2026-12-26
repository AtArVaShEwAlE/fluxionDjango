"""Group collaboration (Phase 29A): groups, members with roles, invites."""
import os
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from datasets import filestore
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone

ROLE_OWNER = 'owner'
ROLE_ADMIN = 'admin'
ROLE_MEMBER = 'member'
ROLE_VIEWER = 'viewer'
ROLE_CHOICES = [
    (ROLE_OWNER, 'Owner'),
    (ROLE_ADMIN, 'Admin'),
    (ROLE_MEMBER, 'Member'),
    (ROLE_VIEWER, 'Viewer'),
]
RANK = {ROLE_VIEWER: 0, ROLE_MEMBER: 1, ROLE_ADMIN: 2, ROLE_OWNER: 3}
INVITE_ROLES = (ROLE_VIEWER, ROLE_MEMBER, ROLE_ADMIN)   # nobody is invited as owner

MAX_NAME = 80
MAX_DESC = 200
MAX_MEMBERS = 50
MAX_OWNED = 20          # groups one user may own
MAX_OPEN_LINKS = 10     # active invite links per group
INVITE_DAYS = 7
LINK_MAX_USES = 10


def new_token():
    return secrets.token_urlsafe(32)


def default_expiry():
    return timezone.now() + timedelta(days=INVITE_DAYS)


class Group(models.Model):
    name = models.CharField(max_length=MAX_NAME)
    description = models.CharField(max_length=MAX_DESC, blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name='owned_groups')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class Membership(models.Model):
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='memberships')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name='group_memberships')
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default=ROLE_MEMBER)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['group', 'user'], name='uniq_group_member')]
        ordering = ['joined_at']

    def __str__(self):
        return f'{self.user_id} in {self.group_id} ({self.role})'


class GroupInvite(models.Model):
    """Link invite (invited_user empty, several uses) or personal invite (one use, accept/decline)."""
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='invites')
    token = models.CharField(max_length=64, unique=True, default=new_token)
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default=ROLE_MEMBER)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                   related_name='sent_group_invites')
    invited_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                     on_delete=models.CASCADE, related_name='group_invites')
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(default=default_expiry)
    max_uses = models.PositiveSmallIntegerField(default=LINK_MAX_USES)
    uses = models.PositiveSmallIntegerField(default=0)
    revoked = models.BooleanField(default=False)

    class Meta:
        ordering = ['-created_at']

    def is_usable(self):
        return (not self.revoked and self.uses < self.max_uses
                and self.expires_at > timezone.now())

    def __str__(self):
        return f'invite {self.pk} to {self.group_id}'


PERM_VIEW = 'view'
PERM_COPY = 'copy'
PERM_EDIT = 'edit'
PERM_CHOICES = [
    (PERM_VIEW, 'View only'),
    (PERM_COPY, 'Can make a copy'),
    (PERM_EDIT, 'Can edit the original'),
]
PERMS = (PERM_VIEW, PERM_COPY, PERM_EDIT)


class ChartShare(models.Model):
    """A chart shared to a group. The owner picks the permission per share (Phase 29B)."""
    chart = models.ForeignKey('charts.Chart', on_delete=models.CASCADE, related_name='group_shares')
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='chart_shares')
    permission = models.CharField(max_length=10, choices=PERM_CHOICES, default=PERM_VIEW)
    shared_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                  related_name='chart_shares_made')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['chart', 'group'], name='uniq_chart_group_share')]
        ordering = ['-updated_at']

    def __str__(self):
        return f'chart {self.chart_id} -> group {self.group_id} ({self.permission})'

class GroupReport(models.Model):
    """A report inside a group (Phase 29E).

    report set   -> shared by its owner; charts come from that report (owner's own charts).
    report empty -> made in the group by an owner or admin; chart_ids must be charts shared to THIS group.
    """
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='group_reports')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name='group_reports_made')
    report = models.ForeignKey('charts.Report', null=True, blank=True, on_delete=models.CASCADE,
                               related_name='group_shares')
    title = models.CharField(max_length=255, blank=True)
    chart_ids = models.JSONField(default=list)
    public_token = models.CharField(max_length=64, null=True, blank=True, unique=True)   # 29F: anyone-with-link view
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['group', 'report'], condition=models.Q(report__isnull=False),
                                               name='uniq_group_report_share')]
        ordering = ['-updated_at']

    def __str__(self):
        return f'report item {self.pk} in group {self.group_id}'


class GroupBoard(models.Model):
    """A board inside a group (Phase 29E). Same two sources as GroupReport."""
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='group_boards')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name='group_boards_made')
    board = models.ForeignKey('charts.Dashboard', null=True, blank=True, on_delete=models.CASCADE,
                              related_name='group_shares')
    title = models.CharField(max_length=255, blank=True)
    items = models.JSONField(default=list)          # [{chart_id, size}] for boards made in the group
    public_token = models.CharField(max_length=64, null=True, blank=True, unique=True)   # 29F: anyone-with-link view
    refresh_seconds = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['group', 'board'], condition=models.Q(board__isnull=False),
                                               name='uniq_group_board_share')]
        ordering = ['-updated_at']

    def __str__(self):
        return f'board item {self.pk} in group {self.group_id}'


class ChartRevision(models.Model):
    """One saved state of a chart (Phase 29C). Snapshot is the state AFTER the change; the first row of a
    chart is kind 'base' = the state before the first tracked change. Restore copies a snapshot back."""
    KINDS = [('base', 'Original'), ('edit', 'Edit'), ('restore', 'Restore')]
    chart = models.ForeignKey('charts.Chart', on_delete=models.CASCADE, related_name='revisions')
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name='chart_revisions')
    kind = models.CharField(max_length=10, choices=KINDS, default='edit')
    title = models.CharField(max_length=255)
    chart_type = models.CharField(max_length=50, blank=True)
    config = models.JSONField(default=dict)
    summary = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']

    def __str__(self):
        return f'revision {self.pk} of chart {self.chart_id}'


class ChartComment(models.Model):
    """A comment on a chart, inside one group (Phase 29D). Same chart in two groups = two threads."""
    chart = models.ForeignKey('charts.Chart', on_delete=models.CASCADE, related_name='group_comments')
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='chart_comments')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,on_delete=models.SET_NULL, related_name='chart_comments')
    edited_at = models.DateTimeField(null=True, blank=True)   # set when the author edits the text
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']
        indexes = [models.Index(fields=['group', 'chart', 'id'])]

    def __str__(self):
        return f'comment {self.pk} on chart {self.chart_id} in group {self.group_id}'


class GroupActivity(models.Model):
    """One line in a group's activity feed (Phase 29D). verb + label are rendered into text by activity.py."""
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='activity')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                              on_delete=models.SET_NULL, related_name='group_activity')
    verb = models.CharField(max_length=30)
    label = models.CharField(max_length=255, blank=True)
    extra = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']
        indexes = [models.Index(fields=['group', '-id'])]

    def __str__(self):
        return f'{self.verb} in group {self.group_id}'


class GroupPresence(models.Model):
    """Who is looking at the group right now (Phase 29D). One row per user and group, refreshed by a
    heartbeat; a row older than PRESENCE_TTL means offline. chart = the chart they have open, if any."""
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='presence')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='group_presence')
    chart = models.ForeignKey('charts.Chart', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    last_seen = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['group', 'user'], name='uniq_group_presence')]



class GroupReadState(models.Model):
    """How far a member has read the activity feed of a group (Phase 29F unread badges)."""
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='read_states')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='group_read_states')
    activity_seen_id = models.BigIntegerField(default=0)
    chat_seen_id = models.BigIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['group', 'user'], name='uniq_group_read_state')]


class ChartReadState(models.Model):
    """How far a member has read the comments of one chart in one group."""
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='chart_read_states')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='chart_read_states')
    chart = models.ForeignKey('charts.Chart', on_delete=models.CASCADE, related_name='+')
    seen_comment_id = models.BigIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['group', 'user', 'chart'], name='uniq_chart_read_state')]


class CommentMention(models.Model):
    """@username in a comment. read=False shows an @ badge until that chart's thread is opened."""
    comment = models.ForeignKey(ChartComment, on_delete=models.CASCADE, related_name='mentions')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='comment_mentions')
    read = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['comment', 'user'], name='uniq_comment_mention')]

class GroupMessage(models.Model):
    """One chat message in a group (Phase 30). Group-wide chat, polled like presence."""
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='chat_messages')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                               on_delete=models.SET_NULL, related_name='group_messages')
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
 
    class Meta:
        ordering = ['id']
        indexes = [models.Index(fields=['group', 'id'])]
 
    def __str__(self):
        return f'message {self.pk} in group {self.group_id}'

class GroupLiveBoard(models.Model):
    """A saved Live Board shared to a group (Phase 31D). View only: members watch it run."""
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='group_live_boards')
    canvas = models.ForeignKey('streaming.LiveCanvas', on_delete=models.CASCADE, related_name='group_shares')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name='group_live_boards_made')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['group', 'canvas'], name='uniq_group_live_board')]
        ordering = ['-created_at']

    def __str__(self):
        return f'live board {self.canvas_id} in group {self.group_id}'

# ---- append to groups/models.py (needs: import os, from django.db.models.signals import post_delete, from django.dispatch import receiver) ----
class GroupMediaFolder(models.Model):
    """A flat folder for a group's media files (no nesting). Deleting a folder never deletes files."""
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='media_folders')
    name = models.CharField(max_length=60)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name='group_media_folders_made')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        constraints = [models.UniqueConstraint(Lower('name'), 'group', name='uniq_group_media_folder_name')]

    def __str__(self):
        return self.name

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
    folder = models.ForeignKey('GroupMediaFolder', null=True, blank=True, on_delete=models.SET_NULL, related_name='files')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [models.Index(fields=['group', '-created_at'])]

    def __str__(self):
        return self.original_name


@receiver(post_delete, sender=GroupMedia)
def remove_group_media_file(sender, instance, **kwargs):
    filestore.forget(os.path.join(settings.UPLOAD_ROOT, 'group_media', str(instance.group_id), os.path.basename(instance.stored_name)))
    try:
        os.remove(os.path.join(settings.UPLOAD_ROOT, 'group_media', str(instance.group_id), os.path.basename(instance.stored_name)))
    except OSError:
        pass


@receiver(post_save, sender=GroupMedia)
def keep_group_media_file(sender, instance, **kwargs):
    filestore.save(os.path.join(settings.UPLOAD_ROOT, 'group_media', str(instance.group_id), os.path.basename(instance.stored_name)))

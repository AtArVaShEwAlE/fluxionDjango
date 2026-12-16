"""Group activity feed (Phase 29D). log() never raises: a failed log line must not break the real action."""
import logging

from django.db import transaction

from . import push
from .models import GroupActivity

logger = logging.getLogger(__name__)
KEEP = 500

# verb -> sentence (after the actor's name). {label} = chart / report / board / username, {extra} = detail.
VERBS = {
    'chart_shared': 'shared chart “{label}”',
    'chart_unshared': 'stopped sharing chart “{label}”',
    'chart_copied': 'made a copy of chart “{label}”',
    'chart_edited': 'edited chart “{label}” ({extra})',
    'chart_restored': 'restored an older version of chart “{label}”',
    'comment_added': 'commented on chart “{label}”',
    'report_shared': 'shared report “{label}”',
    'report_made': 'made report “{label}”',
    'board_shared': 'shared board “{label}”',
    'board_made': 'made board “{label}”',
    'item_removed': 'removed {extra} “{label}”',
    'member_joined': 'joined the group',
    'member_left': 'left the group',
    'member_removed': 'removed {label} from the group',
    'role_changed': 'made {label} {extra}',
    'public_on': 'turned on a public link for {extra} “{label}”',
    'public_off': 'turned off the public link for {extra} “{label}”',
    'live_shared': 'shared live board “{label}”',
    'live_unshared': 'stopped sharing live board “{label}”',
    'live_removed': 'removed live board “{label}”',
    'media_uploaded': 'uploaded file “{label}”',
    'media_deleted': 'deleted file “{label}”',
    'media_renamed': 'renamed file “{label}” to “{extra}”',
    'folder_made': 'made folder “{label}”',
    'folder_renamed': 'renamed folder “{label}” to “{extra}”',
    'folder_deleted': 'deleted folder “{label}”',
    'media_moved': 'moved file “{label}” to “{extra}”',
    'media_renamed': 'renamed file “{label}” to “{extra}”',
}


def log(group, actor, verb, label='', extra=''):
    """group may be a Group or its id."""
    try:
        gid = getattr(group, 'pk', group)
        with transaction.atomic():   # savepoint: a failed log line must not poison the caller's transaction
            GroupActivity.objects.create(group_id=gid, actor=actor, verb=verb[:30], label=(label or '')[:255],
                                         extra=(extra or '')[:255])
            if GroupActivity.objects.filter(group_id=gid).count() > KEEP + 100:
                old = list(GroupActivity.objects.filter(group_id=gid).values_list('id', flat=True)[KEEP:])
                GroupActivity.objects.filter(pk__in=old).delete()
        # B3: tell open group pages. After the commit, so a page that fetches at once sees the new row
        transaction.on_commit(lambda: push.notify(gid, 'activity.new', {}), robust=True)
    except Exception:   # pragma: no cover
        logger.exception('Could not write group activity')


def render(row):
    text = VERBS.get(row.verb, row.verb).format(label=row.label, extra=row.extra)
    return {'id': row.id, 'by': row.actor.username if row.actor_id else 'a former member', 'text': text,
            'at': row.created_at.isoformat()}

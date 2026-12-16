"""Email notifications for groups (Phase 33 B4).
Events: a group invite, an @mention in a chart comment, a chart / report / board / live board shared to a group.
Rules: never mail the actor, a blank address, or a user who turned mails off.
A failed send is logged and never breaks the request. Mail goes out after the database commit.
Plain text, short active sentences (ASD-STE100 style)."""
import logging
import re
from functools import wraps

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.db import transaction
from django.urls import reverse

from .models import Membership

logger = logging.getLogger(__name__)
MENTION_LIMIT = 10     # same limit as the mention code in discuss.py
EXCERPT = 300


def _line(text):
    """One line only. A new line in a subject would be a mail header attack."""
    return ' '.join(str(text).split())


def _name(user):
    return user.full_name or user.username


def _wanted(user, actor):
    if user is None or not (user.email or '').strip():
        return False
    if actor is not None and user.pk == actor.pk:
        return False
    return bool(getattr(user, 'email_notifications', True))


def _footer(request):
    return ['', 'You can turn these mails off on your profile page:',
            request.build_absolute_uri(reverse('profile'))]


def _deliver(items):
    for user, subject, body in items:
        try:
            send_mail(_line(subject), body, settings.DEFAULT_FROM_EMAIL, [user.email])
        except Exception:
            logger.warning('Mail failed: user %s, subject %r', user.pk, subject, exc_info=True)


def _queue(items):
    if items:
        transaction.on_commit(lambda: _deliver(items), robust=True)


def _safe(fn):
    """Nothing in here may break the request that called it."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception:
            logger.warning('Notification %s failed', fn.__name__, exc_info=True)
    return wrapper


def mention_ids(group, actor, text):
    """User ids of group members named with @username in text. Same rule as discuss.py."""
    names = {n.rstrip('.') for n in re.findall(r'(?<![\w@])@([\w.@+-]{1,150})', text)}
    if not names:
        return []
    return list(Membership.objects.filter(group=group, user__username__in=list(names)[:MENTION_LIMIT])
                .exclude(user=actor).values_list('user_id', flat=True))


@_safe
def invite_received(request, invite):
    user, actor, group = invite.invited_user, invite.created_by, invite.group
    if not _wanted(user, actor):
        return
    body = '\n'.join([
        f'Hello {_name(user)},', '',
        f'{actor.username} invited you to join the group "{group.name}" on Fluxion.',
        f'Your role in the group will be: {invite.role}.', '',
        'To accept or decline, open this link:',
        request.build_absolute_uri(reverse('groups')),
    ] + _footer(request))
    _queue([(user, f'{actor.username} invited you to the group "{group.name}"', body)])


@_safe
def mentioned(request, comment, user_ids):
    actor, chart, group = comment.author, comment.chart, comment.group
    users = get_user_model().objects.filter(pk__in=list(user_ids))
    url = request.build_absolute_uri(reverse('group_chart', args=[group.id, chart.id]))
    text = comment.body if len(comment.body) <= EXCERPT else comment.body[:EXCERPT] + '...'
    items = []
    for user in users:
        if not _wanted(user, actor):
            continue
        body = '\n'.join([
            f'Hello {_name(user)},', '',
            f'{actor.username} mentioned you in a comment on the chart "{chart.title}" in the group "{group.name}".', '',
            'The comment:', text, '',
            'To read it, open this link:', url,
        ] + _footer(request))
        items.append((user, f'{actor.username} mentioned you in the group "{group.name}"', body))
    _queue(items)


LABELS = {'chart': 'chart', 'report': 'report', 'board': 'board', 'live': 'live board'}
ROUTES = {'chart': 'group_chart', 'report': 'group_report', 'board': 'group_board', 'live': 'group_live_board'}


def _shared(request, kind, actor, group, title, target_id):
    """Mail every member except the actor: a chart, report, board or live board was shared to the group."""
    if actor is None:
        return
    label = LABELS[kind]
    url = request.build_absolute_uri(reverse(ROUTES[kind], args=[group.id, target_id]))
    subject = f'{actor.username} shared the {label} "{title}" in the group "{group.name}"'
    items = []
    for m in Membership.objects.filter(group=group).exclude(user=actor).select_related('user'):
        user = m.user
        if not _wanted(user, actor):
            continue
        body = '\n'.join([
            f'Hello {_name(user)},', '',
            f'{actor.username} shared the {label} "{title}" in the group "{group.name}".', '',
            'To see it, open this link:', url,
        ] + _footer(request))
        items.append((user, subject, body))
    _queue(items)


@_safe
def chart_shared(request, share):
    _shared(request, 'chart', share.shared_by, share.group, share.chart.title, share.chart_id)


@_safe
def item_shared(request, kind, row):
    """kind = 'report', 'board' or 'live'. row = the NEW GroupReport / GroupBoard / GroupLiveBoard (a shared one)."""
    title = {'report': lambda: row.report.title, 'board': lambda: row.board.title,
             'live': lambda: row.canvas.title}[kind]()
    _shared(request, kind, row.created_by, row.group, title, row.id)

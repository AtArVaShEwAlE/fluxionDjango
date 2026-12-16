import json
import logging

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from . import activity, group_items, live_boards, notify, push, services, unread
from .models import (INVITE_ROLES, LINK_MAX_USES, MAX_DESC, MAX_NAME, MAX_OPEN_LINKS, MAX_OWNED,
                     RANK, ROLE_OWNER, ChartShare, Group, GroupInvite, Membership)

logger = logging.getLogger(__name__)
User = get_user_model()


# ---------- helpers ----------

def _err(message, status=400):
    return JsonResponse({'success': False, 'error': message}, status=status)


def _body(request):
    try:
        data = json.loads(request.body or '{}')
    except ValueError:
        return None, _err('Invalid JSON')
    if not isinstance(data, dict):
        return None, _err('Invalid JSON')
    return data, None


def _text(value, limit):
    return value.strip()[:limit] if isinstance(value, str) else ''


def _member(request, group_id):
    """(membership, None) or (None, 404 response). Not a member = group does not exist for you."""
    m = services.get_membership(request.user, group_id)
    if m is None:
        return None, _err('Not found', 404)
    return m, None


def _active_invites(group):
    return group.invites.filter(revoked=False, expires_at__gt=timezone.now())


# ---------- pages ----------

@login_required
def groups_page(request):
    memberships = (Membership.objects.filter(user=request.user)
                   .select_related('group')
                   .annotate(member_count=Count('group__memberships'))
                   .order_by('group__name'))
    memberships = list(memberships)
    counts = unread.totals(request.user, memberships)
    for m in memberships:
        m.unread = counts.get(m.group_id, 0)
    pending = [i for i in GroupInvite.objects
               .filter(invited_user=request.user, revoked=False, expires_at__gt=timezone.now())
               .select_related('group', 'created_by') if i.is_usable()]
    return render(request, 'groups.html', {'memberships': memberships, 'pending': pending,
                                           'owned_count': request.user.owned_groups.count(),
                                           'max_owned': MAX_OWNED, 'unread': counts})


@login_required
def group_detail(request, group_id):
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        raise Http404
    group = mine.group
    my_role = mine.role
    rows = sorted(group.memberships.select_related('user'),
                  key=lambda m: (-RANK[m.role], m.user.username.lower()))
    members = []
    for m in rows:
        is_me = m.user_id == request.user.id
        members.append({
            'user_id': m.user_id,
            'username': m.user.username,
            'role': m.role,
            'joined': m.joined_at,
            'is_me': is_me,
            'roles': [r for r in INVITE_ROLES if services.can_set_role(my_role, m.role, r)] if not is_me else [],
            'can_remove': (not is_me) and services.can_remove(my_role, m.role),
            'can_transfer': my_role == ROLE_OWNER and not is_me,
        })
    ctx = {
        'group': group, 'my_role': my_role, 'members': members,
        'can_invite': services.can_invite(my_role),
        'can_edit': services.can_edit_group(my_role),
        'is_owner': my_role == ROLE_OWNER,
        'invite_roles': services.invite_roles_for(my_role),
        'links': [], 'personal': [],
    }
    ctx['shares'] = [{
        'id': sh.id, 'chart_id': sh.chart_id, 'title': sh.chart.title,
        'type': sh.chart.get_chart_type_display() or sh.chart.chart_type,
        'by': sh.shared_by.username, 'permission': sh.permission, 'has_thumb': sh.chart.has_thumb,
        'permission_label': sh.get_permission_display(),
        'can_copy': sh.permission == 'copy' and sh.shared_by_id != request.user.id and my_role != 'viewer',
        'can_remove': sh.shared_by_id == request.user.id or my_role in ('owner', 'admin'),
        'can_edit': sh.permission == 'edit' and sh.shared_by_id != request.user.id and my_role != 'viewer',
    } for sh in ChartShare.objects.filter(group=group).select_related('chart', 'shared_by')]
    ctx['item_sections'] = [{'kind': k, 'label': lab, 'rows': group_items.group_list(group, k, request.user, my_role)}
                            for k, lab in (('report', 'Reports'), ('board', 'Boards'))]
    ctx['can_build'] = my_role in group_items.BUILD_ROLES
    ctx['live_boards'] = live_boards.group_list(group, request.user, my_role)
    mine_all = list(Membership.objects.filter(user=request.user).select_related('group').order_by('group__name'))
    rail_unread = unread.totals(request.user, mine_all)
    ctx['rail'] = [{'id': m.group_id, 'name': m.group.name, 'current': m.group_id == group.id,
                    'unread': 0 if m.group_id == group.id else rail_unread.get(m.group_id, 0)} for m in mine_all]
    if ctx['can_invite']:
        for inv in _active_invites(group).select_related('invited_user'):
            if not inv.is_usable():
                continue
            inv.can_revoke = RANK[inv.role] < RANK[my_role]
            if inv.invited_user_id:
                ctx['personal'].append(inv)
            else:
                inv.url = request.build_absolute_uri(reverse('join_group', args=[inv.token]))
                ctx['links'].append(inv)
    return render(request, 'group_detail.html', ctx)


# ---------- group ----------

@login_required
@require_POST
def create_group(request):
    data, error = _body(request)
    if error:
        return error
    name = _text(data.get('name'), MAX_NAME)
    if not name:
        return _err('Give the group a name')
    if request.user.owned_groups.count() >= MAX_OWNED:
        return _err(f'You can own at most {MAX_OWNED} groups')
    with transaction.atomic():
        group = Group.objects.create(name=name, description=_text(data.get('description'), MAX_DESC),
                                     owner=request.user)
        Membership.objects.create(group=group, user=request.user, role=ROLE_OWNER)
    return JsonResponse({'success': True, 'group_id': group.id, 'url': reverse('group_detail', args=[group.id])})


@login_required
@require_POST
def update_group(request, group_id):
    mine, error = _member(request, group_id)
    if error:
        return error
    if not services.can_edit_group(mine.role):
        return _err('Only an owner or admin can do that', 403)
    data, error = _body(request)
    if error:
        return error
    group = mine.group
    if 'name' in data:
        name = _text(data['name'], MAX_NAME)
        if not name:
            return _err('Give the group a name')
        group.name = name
    if 'description' in data:
        group.description = _text(data['description'], MAX_DESC)
    group.save()
    return JsonResponse({'success': True})


@login_required
@require_http_methods(['DELETE'])
def delete_group(request, group_id):
    mine, error = _member(request, group_id)
    if error:
        return error
    if mine.role != ROLE_OWNER:
        return _err('Only the owner can delete the group', 403)
    mine.group.delete()
    push.kick(group_id)   # B3: close every open socket of this group
    return JsonResponse({'success': True})


@login_required
@require_POST
def leave_group(request, group_id):
    mine, error = _member(request, group_id)
    if error:
        return error
    if mine.role == ROLE_OWNER:
        return _err('Transfer ownership before you leave')
    ChartShare.objects.filter(group_id=mine.group_id, shared_by=request.user).delete()
    group_items.drop_shares(mine.group_id, request.user.id)
    activity.log(mine.group_id, request.user, 'member_left')
    mine.delete()
    push.kick(group_id, request.user.id)   # B3
    return JsonResponse({'success': True})


@login_required
@require_POST
def transfer_group(request, group_id):
    mine, error = _member(request, group_id)
    if error:
        return error
    if mine.role != ROLE_OWNER:
        return _err('Only the owner can transfer ownership', 403)
    data, error = _body(request)
    if error:
        return error
    try:
        target_id = int(data.get('user_id'))
    except (TypeError, ValueError):
        return _err('Pick a member')
    if target_id == request.user.id:
        return _err('You already own this group')
    target = Membership.objects.select_related('user').filter(group=mine.group, user_id=target_id).first()
    if target is None:
        return _err('That user is not a member', 404)
    services.transfer(mine.group, mine, target)
    return JsonResponse({'success': True})


# ---------- members ----------

@login_required
@require_POST
def member_role(request, group_id, user_id):
    mine, error = _member(request, group_id)
    if error:
        return error
    target = Membership.objects.filter(group=mine.group, user_id=user_id).first()
    if target is None or target.user_id == request.user.id:
        return _err('Not found', 404)
    data, error = _body(request)
    if error:
        return error
    new_role = data.get('role')
    if not isinstance(new_role, str) or not services.can_set_role(mine.role, target.role, new_role):
        return _err('You cannot set that role', 403)
    target.role = new_role
    target.save(update_fields=['role'])
    activity.log(mine.group_id, request.user, 'role_changed', target.user.username, f'a {new_role}')
    return JsonResponse({'success': True})


@login_required
@require_http_methods(['DELETE', 'POST'])
def member_remove(request, group_id, user_id):
    mine, error = _member(request, group_id)
    if error:
        return error
    target = Membership.objects.filter(group=mine.group, user_id=user_id).first()
    if target is None or target.user_id == request.user.id:
        return _err('Not found', 404)
    if not services.can_remove(mine.role, target.role):
        return _err('You cannot remove that member', 403)
    ChartShare.objects.filter(group=mine.group, shared_by_id=target.user_id).delete()
    group_items.drop_shares(mine.group_id, target.user_id)
    activity.log(mine.group_id, request.user, 'member_removed', target.user.username)
    target.delete()
    push.kick(group_id, user_id)   # B3: close that member's open sockets
    return JsonResponse({'success': True})


# ---------- invites ----------

def _invite_role(data, actor_role):
    role = data.get('role', 'member')
    if not isinstance(role, str) or role not in services.invite_roles_for(actor_role):
        return None
    return role


@login_required
@require_POST
def invite_link(request, group_id):
    mine, error = _member(request, group_id)
    if error:
        return error
    if not services.can_invite(mine.role):
        return _err('Only an owner or admin can invite', 403)
    data, error = _body(request)
    if error:
        return error
    role = _invite_role(data, mine.role)
    if role is None:
        return _err('You cannot invite with that role', 403)
    open_links = [i for i in _active_invites(mine.group).filter(invited_user__isnull=True) if i.is_usable()]
    if len(open_links) >= MAX_OPEN_LINKS:
        return _err(f'At most {MAX_OPEN_LINKS} active invite links. Revoke one first.')
    inv = GroupInvite.objects.create(group=mine.group, role=role, created_by=request.user,
                                     max_uses=LINK_MAX_USES)
    return JsonResponse({'success': True, 'invite_id': inv.id,
                         'url': request.build_absolute_uri(reverse('join_group', args=[inv.token]))})


@login_required
@require_POST
def invite_user(request, group_id):
    mine, error = _member(request, group_id)
    if error:
        return error
    if not services.can_invite(mine.role):
        return _err('Only an owner or admin can invite', 403)
    data, error = _body(request)
    if error:
        return error
    role = _invite_role(data, mine.role)
    if role is None:
        return _err('You cannot invite with that role', 403)
    username = _text(data.get('username'), 150)
    target = User.objects.filter(username__iexact=username).first() if username else None
    if target is None:
        return _err('No user with that username', 404)
    if Membership.objects.filter(group=mine.group, user=target).exists():
        return _err('That user is already in the group')
    if services.is_full(mine.group):
        return _err('This group is full')
    existing = [i for i in _active_invites(mine.group).filter(invited_user=target) if i.is_usable()]
    if existing:
        return JsonResponse({'success': True, 'message': 'Already invited'})
    invite = GroupInvite.objects.create(group=mine.group, role=role, created_by=request.user,
                               invited_user=target, max_uses=1)
    notify.invite_received(request, invite)
    return JsonResponse({'success': True, 'message': 'Invite sent'})


@login_required
@require_POST
def invite_revoke(request, group_id, invite_id):
    mine, error = _member(request, group_id)
    if error:
        return error
    if not services.can_invite(mine.role):
        return _err('Only an owner or admin can do that', 403)
    inv = GroupInvite.objects.filter(pk=invite_id, group=mine.group).first()
    if inv is None:
        return _err('Not found', 404)
    if RANK[inv.role] >= RANK[mine.role]:
        return _err('You cannot revoke that invite', 403)
    inv.revoked = True
    inv.save(update_fields=['revoked'])
    return JsonResponse({'success': True})


def _join(invite_id, user):
    """Use one invite. Returns (membership, error_text)."""
    with transaction.atomic():
        inv = GroupInvite.objects.select_for_update().select_related('group').filter(pk=invite_id).first()
        if inv is None or not inv.is_usable():
            return None, 'This invite is no longer valid'
        if inv.invited_user_id and inv.invited_user_id != user.id:
            return None, 'This invite is not for you'
        existing = Membership.objects.filter(group=inv.group, user=user).first()
        if existing:
            return existing, None
        if services.is_full(inv.group):
            return None, 'This group is full'
        m = Membership.objects.create(group=inv.group, user=user, role=inv.role)
        activity.log(inv.group, user, 'member_joined')
        inv.uses += 1
        inv.save(update_fields=['uses'])
        return m, None


@login_required
@require_POST
def invite_accept(request, invite_id):
    inv = GroupInvite.objects.filter(pk=invite_id, invited_user=request.user).first()
    if inv is None:
        return _err('Not found', 404)
    m, problem = _join(inv.id, request.user)
    if problem:
        return _err(problem)
    return JsonResponse({'success': True, 'url': reverse('group_detail', args=[m.group_id])})


@login_required
@require_POST
def invite_decline(request, invite_id):
    inv = GroupInvite.objects.filter(pk=invite_id, invited_user=request.user).first()
    if inv is None:
        return _err('Not found', 404)
    inv.revoked = True
    inv.save(update_fields=['revoked'])
    return JsonResponse({'success': True})


@login_required
@require_http_methods(['GET', 'POST'])
def join_group(request, token):
    inv = GroupInvite.objects.select_related('group', 'created_by').filter(token=token).first()
    invalid = (inv is None or not inv.is_usable()
               or (inv.invited_user_id and inv.invited_user_id != request.user.id))
    if invalid:
        if request.method == 'POST':
            return _err('This invite is no longer valid', 404)
        return render(request, 'error.html', {
            'error': 'Invite not valid',
            'message': 'This invite link has expired, was revoked, or is not for you.',
        }, status=404)
    if request.method == 'POST':
        m, problem = _join(inv.id, request.user)
        if problem:
            return _err(problem)
        return JsonResponse({'success': True, 'url': reverse('group_detail', args=[m.group_id])})
    if Membership.objects.filter(group=inv.group, user=request.user).exists():
        return redirect('group_detail', group_id=inv.group_id)
    return render(request, 'join_group.html', {
        'invite': inv, 'group': inv.group,
        'member_count': inv.group.memberships.count(),
    })

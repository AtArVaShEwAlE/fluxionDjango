from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from groups import group_items, push
from groups.models import ChartShare, Group, Membership


@login_required
@require_POST
def delete_account(request):
    user = request.user
    if not user.check_password(request.POST.get('password', '')):
        messages.error(request, 'Wrong password. Your account was not deleted.')
        return redirect('profile')

    # Deleting an owner deletes the group, so never do that to other members.
    shared = Group.objects.filter(
        pk__in=Membership.objects.filter(group__owner=user).exclude(user=user).values('group_id'))
    if shared:
        names = ', '.join(group.name for group in shared)
        messages.error(request, f'Transfer ownership or delete these groups first: {names}')
        return redirect('profile')

    group_ids = list(Membership.objects.filter(user=user).values_list('group_id', flat=True))
    with transaction.atomic():
        for group_id in group_ids:
            ChartShare.objects.filter(group_id=group_id, shared_by=user).delete()
            group_items.drop_shares(group_id, user.id)
        logout(request)
        user.delete()
    for group_id in group_ids:
        push.kick(group_id, user.id)
    messages.success(request, 'Your account and data were deleted.')
    return redirect('landing')

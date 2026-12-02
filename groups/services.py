"""Permission rules for groups. Pure checks, no request objects."""
from django.db import transaction

from .models import INVITE_ROLES, MAX_MEMBERS, RANK, ROLE_ADMIN, ROLE_OWNER, Membership


def get_membership(user, group_id):
    return Membership.objects.select_related('group').filter(group_id=group_id, user=user).first()


def can_invite(role):
    return role in (ROLE_OWNER, ROLE_ADMIN)


def can_edit_group(role):
    return role in (ROLE_OWNER, ROLE_ADMIN)


def can_set_role(actor, target, new):
    """Actor must outrank both the target's current role and the new role. Nobody is made owner here."""
    if new not in INVITE_ROLES or target == ROLE_OWNER:
        return False
    return RANK[actor] > RANK[target] and RANK[actor] > RANK[new]


def can_remove(actor, target):
    return target != ROLE_OWNER and RANK[actor] > RANK[target]


def invite_roles_for(actor):
    """Roles this actor may put on an invite (strictly below their own)."""
    return [r for r in INVITE_ROLES if RANK[r] < RANK[actor]]


def is_full(group):
    return group.memberships.count() >= MAX_MEMBERS


def transfer(group, old_owner, new_owner):
    """old_owner / new_owner are Membership rows of the same group."""
    with transaction.atomic():
        new_owner.role = ROLE_OWNER
        new_owner.save(update_fields=['role'])
        old_owner.role = ROLE_ADMIN
        old_owner.save(update_fields=['role'])
        group.owner = new_owner.user
        group.save(update_fields=['owner'])

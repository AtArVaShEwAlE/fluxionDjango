"""Group media folders (Phase 32). Flat folders (no nesting). Deleting a folder never deletes files: they go back to
'All files'. Same role rules as the files: viewers cannot make folders, the folder's creator or an admin / owner can
rename or delete it, the uploader or an admin / owner can move a file."""
import json
import re

from django.contrib.auth.decorators import login_required
from django.db import IntegrityError
from django.db.models import Count
from django.db.models.functions import Lower
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from . import activity, services
from .media import MANAGE_ROLES, UPLOAD_ROLES, _err, _item, _row
from .models import GroupMediaFolder

MAX_FOLDERS = 30
MAX_NAME = 60
_CONTROL = re.compile(r'[\x00-\x1f\x7f]')
_SPACES = re.compile(r'\s+')
_DUP = 'A folder with that name already exists'


def _clean(raw):
    """(name, error). Control characters removed, spaces collapsed, 1 to 60 characters."""
    if not isinstance(raw, str):
        return None, 'Type a folder name'
    name = _SPACES.sub(' ', _CONTROL.sub('', raw)).strip()
    if not name:
        return None, 'Type a folder name'
    if len(name) > MAX_NAME:
        return None, 'That name is too long (max %d characters)' % MAX_NAME
    return name, None


def _json(request):
    try:
        data = json.loads(request.body or '{}')
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _folder(group_id, folder_id):
    return GroupMediaFolder.objects.filter(pk=folder_id, group_id=group_id).select_related('created_by').first()


def _can_manage(folder, user, role):
    return folder.created_by_id == user.id or role in MANAGE_ROLES


def _row_of(folder, count, user, role):
    return {'id': folder.id, 'name': folder.name, 'count': count,
            'by': folder.created_by.username if folder.created_by_id else 'a former member',
            'can_manage': _can_manage(folder, user, role)}


def folder_rows(group_id, user, role):
    """Rows for the folder bar (used by the media list)."""
    rows = (GroupMediaFolder.objects.filter(group_id=group_id).select_related('created_by')
            .annotate(n=Count('files')).order_by(Lower('name')))
    return [_row_of(f, f.n, user, role) for f in rows]


def _taken(group_id, name, exclude_id=None):
    qs = GroupMediaFolder.objects.filter(group_id=group_id, name__iexact=name)
    return qs.exclude(pk=exclude_id).exists() if exclude_id else qs.exists()


@login_required
@require_POST
def folder_create(request, group_id):
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return _err('Not found', 404)
    if mine.role not in UPLOAD_ROLES:
        return _err('Viewers cannot make folders', 403)
    data = _json(request)
    if data is None:
        return _err('Invalid JSON')
    name, error = _clean(data.get('name'))
    if error:
        return _err(error)
    if GroupMediaFolder.objects.filter(group_id=group_id).count() >= MAX_FOLDERS:
        return _err('This group has reached its limit of %d folders' % MAX_FOLDERS, 409)
    if _taken(group_id, name):
        return _err(_DUP, 409)
    try:
        folder = GroupMediaFolder.objects.create(group=mine.group, name=name, created_by=request.user)
    except IntegrityError:                       # two requests at once: the database rule wins
        return _err(_DUP, 409)
    activity.log(mine.group, request.user, 'folder_made', name)
    return JsonResponse({'success': True, 'folder': _row_of(folder, 0, request.user, mine.role)})


@login_required
@require_POST
def folder_rename(request, group_id, folder_id):
    mine = services.get_membership(request.user, group_id)
    folder = _folder(group_id, folder_id) if mine else None
    if folder is None:
        return _err('Not found', 404)
    if not _can_manage(folder, request.user, mine.role):
        return _err('You cannot rename that folder', 403)
    data = _json(request)
    if data is None:
        return _err('Invalid JSON')
    name, error = _clean(data.get('name'))
    if error:
        return _err(error)
    if _taken(group_id, name, exclude_id=folder.id):
        return _err(_DUP, 409)
    old = folder.name
    if name != old:
        folder.name = name
        try:
            folder.save(update_fields=['name'])
        except IntegrityError:
            return _err(_DUP, 409)
        activity.log(group_id, request.user, 'folder_renamed', old, name)
    return JsonResponse({'success': True, 'folder': _row_of(folder, folder.files.count(), request.user, mine.role)})


@login_required
@require_POST
def folder_delete(request, group_id, folder_id):
    mine = services.get_membership(request.user, group_id)
    folder = _folder(group_id, folder_id) if mine else None
    if folder is None:
        return _err('Not found', 404)
    if not _can_manage(folder, request.user, mine.role):
        return _err('You cannot delete that folder', 403)
    name, moved = folder.name, folder.files.count()
    folder.delete()                              # SET_NULL: the files stay, back under "All files"
    activity.log(group_id, request.user, 'folder_deleted', name)
    return JsonResponse({'success': True, 'moved': moved})


@login_required
@require_POST
def media_move(request, group_id, item_id):
    mine, item = _item(request, group_id, item_id)
    if item is None:
        return _err('Not found', 404)
    if item.uploaded_by_id != request.user.id and mine.role not in MANAGE_ROLES:
        return _err('You cannot move that', 403)
    data = _json(request)
    if data is None:
        return _err('Invalid JSON')
    raw = data.get('folder_id')
    target = None
    if raw is not None:                          # null = back to "All files"
        if isinstance(raw, bool) or not isinstance(raw, int):
            return _err('Pick a folder')
        target = _folder(group_id, raw)
        if target is None:
            return _err('Folder not found', 404)
    if item.folder_id != (target.id if target else None):
        item.folder = target
        item.save(update_fields=['folder'])
        activity.log(group_id, request.user, 'media_moved', item.original_name, target.name if target else 'All files')
    return JsonResponse({'success': True, 'item': _row(item, request.user, mine.role)})

"""Group media (files members upload from their device). Private: only members can open or list a group's files.
The file type is decided from the file's first bytes, never from its name or the browser's claim, and
anything that is not a known-safe image / video / PDF is served as a download, so an uploaded .html or .svg can never run."""
import json
import os
import re
import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum
from django.http import FileResponse, JsonResponse, StreamingHttpResponse
from django.utils import timezone
from django.utils.http import content_disposition_header
from django.views.decorators.http import require_GET, require_POST

from datasets import filestore
from . import activity, services
from .models import GroupMedia, GroupMediaFolder

UPLOAD_ROLES = ('owner', 'admin', 'member')       # viewers can look, not upload
MANAGE_ROLES = ('owner', 'admin')                 # may delete anybody's file
MAX_LIST = 200
RATE_WINDOW_MINUTES = 10
RATE_MAX_UPLOADS = 30
CHUNK = 64 * 1024

_CONTROL = re.compile(r'[\x00-\x1f\x7f]')
_RANGE = re.compile(r'^bytes=(\d*)-(\d*)$')


def max_file_bytes():
    return getattr(settings, 'GROUP_MEDIA_MAX_FILE_BYTES', 50 * 1024 * 1024)


def max_group_bytes():
    return getattr(settings, 'GROUP_MEDIA_MAX_GROUP_BYTES', 500 * 1024 * 1024)


def max_files():
    return getattr(settings, 'GROUP_MEDIA_MAX_FILES', 200)


def folder(group_id):
    return os.path.join(settings.UPLOAD_ROOT, 'group_media', str(int(group_id)))


def disk_path(item):
    return os.path.join(folder(item.group_id), os.path.basename(item.stored_name))


def _err(message, status=400):
    return JsonResponse({'success': False, 'error': message}, status=status)


def clean_name(raw):
    """Display / download name: no path, no control characters, not empty, at most 150 characters."""
    name = _CONTROL.sub('', str(raw or ''))
    name = name.replace('\\', '/').split('/')[-1].strip().lstrip('.').strip()
    if not name:
        return 'file'
    if len(name) > 150:
        stem, ext = os.path.splitext(name)
        name = stem[:150 - len(ext[:20])] + ext[:20]
    return name


def detect(head):
    """(kind, mime) from the first bytes. Only these are shown inline; everything else is a download."""
    if head.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image', 'image/png'
    if head.startswith(b'\xff\xd8\xff'):
        return 'image', 'image/jpeg'
    if head[:6] in (b'GIF87a', b'GIF89a'):
        return 'gif', 'image/gif'
    if head[:4] == b'RIFF' and head[8:12] == b'WEBP':
        return 'image', 'image/webp'
    if head.startswith(b'%PDF-'):
        return 'pdf', 'application/pdf'
    if head[:4] == b'\x1a\x45\xdf\xa3':
        return 'video', 'video/webm'
    if head[4:8] == b'ftyp':
        return 'video', ('video/quicktime' if head[8:12] == b'qt  ' else 'video/mp4')
    return 'other', 'application/octet-stream'


def _row(item, user, role):
    return {
        'id': item.id,
        'name': item.original_name,
        'kind': item.kind,
        'size': item.size,
        'by': item.uploaded_by.username if item.uploaded_by_id else 'a former member',
        'at': item.created_at.isoformat(),
        'inline': item.kind != 'other',
        'folder_id': item.folder_id,
        'can_delete': item.uploaded_by_id == user.id or role in MANAGE_ROLES,
        'url': f'/group-media-file/{item.group_id}/{item.id}',
    }


def _usage(group_id):
    agg = GroupMedia.objects.filter(group_id=group_id).aggregate(total=Sum('size'), n=Count('id'))
    return {'used': agg['total'] or 0, 'files': agg['n'], 'max_file': max_file_bytes(),
            'max_group': max_group_bytes(), 'max_files': max_files()}


@login_required
@require_GET
def group_media_list(request, group_id):
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return _err('Not found', 404)
    items = GroupMedia.objects.filter(group_id=group_id).select_related('uploaded_by')[:MAX_LIST]
    from .media_folders import folder_rows       # here, not at the top: media_folders imports this module
    return JsonResponse({'success': True, 'can_upload': mine.role in UPLOAD_ROLES,
                         'usage': _usage(group_id), 'items': [_row(i, request.user, mine.role) for i in items],
                         'folders': folder_rows(group_id, request.user, mine.role)})


@login_required
@require_POST
def group_media_upload(request, group_id):
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return _err('Not found', 404)
    if mine.role not in UPLOAD_ROLES:
        return _err('Viewers cannot upload', 403)
    upload = request.FILES.get('file')
    if upload is None:
        return _err('Choose a file')
    if upload.size == 0:
        return _err('The file is empty')
    if upload.size > max_file_bytes():
        return _err('That file is too big (max %d MB)' % (max_file_bytes() // (1024 * 1024)), 413)
    target = None                                # optional folder to put the file in
    raw_folder = request.POST.get('folder_id', '').strip()
    if raw_folder:
        if raw_folder.isdigit() and len(raw_folder) <= 9:
            target = GroupMediaFolder.objects.filter(pk=int(raw_folder), group_id=group_id).first()
        if target is None:
            return _err('Folder not found', 404)
    since = timezone.now() - timedelta(minutes=RATE_WINDOW_MINUTES)
    if GroupMedia.objects.filter(uploaded_by=request.user, created_at__gte=since).count() >= RATE_MAX_UPLOADS:
        return _err('Too many uploads. Wait a few minutes.', 429)
    usage = _usage(group_id)
    if usage['files'] >= max_files():
        return _err('This group has reached its limit of %d files' % max_files(), 413)
    if usage['used'] + upload.size > max_group_bytes():
        return _err('This group is out of space. Delete some files first.', 413)

    head = upload.read(32)
    upload.seek(0)
    kind, mime = detect(head)
    stored = uuid.uuid4().hex
    os.makedirs(folder(group_id), exist_ok=True)
    path = os.path.join(folder(group_id), stored)
    try:
        with open(path, 'wb') as out:
            for chunk in upload.chunks():
                out.write(chunk)
        item = GroupMedia.objects.create(group=mine.group, uploaded_by=request.user, original_name=clean_name(upload.name),
                                         stored_name=stored, mime=mime, kind=kind, size=upload.size, folder=target)
    except Exception:
        try:
            os.remove(path)
        except OSError:
            pass
        raise
    activity.log(mine.group, request.user, 'media_uploaded', item.original_name)
    return JsonResponse({'success': True, 'item': _row(item, request.user, mine.role), 'usage': _usage(group_id)})


def _item(request, group_id, item_id):
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return None, None
    item = GroupMedia.objects.filter(pk=item_id, group_id=group_id).select_related('uploaded_by').first()
    return (mine, item) if item is not None else (None, None)


@login_required
@require_POST
def group_media_delete(request, group_id, item_id):
    mine, item = _item(request, group_id, item_id)
    if item is None:
        return _err('Not found', 404)
    if item.uploaded_by_id != request.user.id and mine.role not in MANAGE_ROLES:
        return _err('You cannot delete that', 403)
    name = item.original_name
    item.delete()                      # the file goes with it (post_delete in models.py)
    activity.log(group_id, request.user, 'media_deleted', name)
    return JsonResponse({'success': True, 'usage': _usage(group_id)})


@login_required
@require_POST
def group_media_rename(request, group_id, item_id):
    mine, item = _item(request, group_id, item_id)
    if item is None:
        return _err('Not found', 404)
    if item.uploaded_by_id != request.user.id and mine.role not in MANAGE_ROLES:
        return _err('You cannot rename that', 403)
    try:
        data = json.loads(request.body or '{}')
    except ValueError:
        return _err('Invalid JSON')
    raw = data.get('name') if isinstance(data, dict) else None
    if not isinstance(raw, str) or not raw.strip():
        return _err('Type a name')
    name = clean_name(raw)
    old = item.original_name
    if name != old:
        item.original_name = name
        item.save(update_fields=['original_name'])
        activity.log(group_id, request.user, 'media_renamed', old, name)
    return JsonResponse({'success': True, 'item': _row(item, request.user, mine.role)})


def _ranged(path, start, length):
    with open(path, 'rb') as handle:
        handle.seek(start)
        left = length
        while left > 0:
            block = handle.read(min(CHUNK, left))
            if not block:
                break
            left -= len(block)
            yield block


@login_required
@require_GET
def group_media_file(request, group_id, item_id):
    mine, item = _item(request, group_id, item_id)
    if item is None:
        return _err('Not found', 404)
    path = disk_path(item)
    if not filestore.restore(path):
        return _err('Not found', 404)
    attach = item.kind == 'other' or request.GET.get('download') == '1'
    size = os.path.getsize(path)
    disposition = content_disposition_header(attach, item.original_name)

    rng = _RANGE.match(request.headers.get('Range', '').strip())
    if rng and (rng.group(1) or rng.group(2)):
        first, last = rng.group(1), rng.group(2)
        if first == '':                                   # "bytes=-N": the last N bytes
            start, end = max(0, size - int(last)), size - 1
        else:
            start, end = int(first), (int(last) if last else size - 1)
        end = min(end, size - 1)
        if start >= size or start > end:
            response = JsonResponse({'success': False, 'error': 'Range not satisfiable'}, status=416)
            response['Content-Range'] = f'bytes */{size}'
            return response
        response = StreamingHttpResponse(_ranged(path, start, end - start + 1), status=206, content_type=item.mime)
        response['Content-Range'] = f'bytes {start}-{end}/{size}'
        response['Content-Length'] = str(end - start + 1)
    else:
        response = FileResponse(open(path, 'rb'), content_type=item.mime)
        response['Content-Length'] = str(size)
    response['Accept-Ranges'] = 'bytes'
    response['Content-Disposition'] = disposition
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'private, max-age=0, must-revalidate'
    return response

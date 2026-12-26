"""Database copy of uploaded files. The host's disk is wiped on restart, so disk is only a cache:
save() after writing a file, restore() before reading one, forget() when it is deleted."""
import hashlib
import os
import tempfile
import zlib

from django.conf import settings


def _name(path):
    return os.path.relpath(path, settings.UPLOAD_ROOT).replace(os.sep, '/')


def save(path):
    from .models import StoredFile
    if not os.path.isfile(path):
        return      # nothing on disk: keep the copy we already have
    with open(path, 'rb') as handle:
        body = handle.read()
    digest = hashlib.sha256(body).hexdigest()
    if not StoredFile.objects.filter(name=_name(path), digest=digest).exists():
        StoredFile.objects.update_or_create(
            name=_name(path), defaults={'digest': digest, 'data': zlib.compress(body, 1)})


def restore(path):
    """Put a missing file back on disk. True if the file is there afterwards."""
    from .models import StoredFile
    if os.path.isfile(path):
        return True
    row = StoredFile.objects.filter(name=_name(path)).first()
    if row is None:
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=os.path.dirname(path))
    with os.fdopen(handle, 'wb') as out:
        out.write(zlib.decompress(bytes(row.data)))
    os.replace(temp, path)      # readers never see a half-written file
    return True


def forget(path):
    from .models import StoredFile
    StoredFile.objects.filter(name=_name(path)).delete()

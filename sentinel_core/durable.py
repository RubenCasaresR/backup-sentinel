"""Linux no-replace publication, explicit data/directory durability."""
import ctypes
import os
from pathlib import Path
import stat
import uuid


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def sync_tree(path):
    path = Path(path)
    for child in path.iterdir():
        mode = child.lstat().st_mode
        if stat.S_ISREG(mode):
            fd = os.open(child, os.O_RDONLY | os.O_NOFOLLOW)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        elif stat.S_ISDIR(mode):
            sync_tree(child)
        else:
            raise ValueError('nonregular publication entry')
    sync_dir(path)


def rename_new(source, destination):
    """RENAME_NOREPLACE: never replace even an empty directory or dangling link."""
    source, destination = Path(source), Path(destination)
    libc = ctypes.CDLL(None, use_errno=True)
    function = libc.renameat2
    function.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    function.restype = ctypes.c_int
    a = os.open(source.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    b = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if function(a, os.fsencode(source.name), b, os.fsencode(destination.name), 1):
            error = ctypes.get_errno()
            raise OSError(error, 'no-replace publication rejected')
        os.fsync(a)
        os.fsync(b)
    finally:
        os.close(a)
        os.close(b)


def publish(source, destination):
    sync_tree(source)
    rename_new(source, destination)


def atomic_bytes(path, data):
    path = Path(path)
    temp = path.parent / ('.write-' + str(uuid.uuid4()))
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        sync_dir(path.parent)
    finally:
        temp.unlink(missing_ok=True)

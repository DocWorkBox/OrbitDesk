"""User-local locks shared only by the independent desktop and voice workers."""
from contextlib import contextmanager
import os
from . import STATE


class Failure(Exception):
    pass


def native_lock():
    return STATE / "audio.lock"


def native_busy():
    path = native_lock()
    if not path.exists():
        return False
    try:
        with exclusive(path):
            return False
    except (OSError, Failure):
        return True


@contextmanager
def exclusive(path):
    """A nonblocking process lock. Keep the inode stable even after consumption."""
    if path.is_symlink():
        raise Failure("STATE")
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags, 0o600), "r+b", buffering=0) as f:
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (PermissionError, BlockingIOError):
            raise Failure("BUSY") from None
        yield f  # Closing the descriptor releases the lock, including on error.



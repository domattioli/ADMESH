"""Keep ``import admesh`` working where Numba has no place for its cache.

Numba stores compiled functions next to the package or in the user's cache
directory. If it can write to neither, as in a container with a read-only file
system, ``njit(cache=True)`` raises ``RuntimeError: cannot cache function``.
"""

from __future__ import annotations

import atexit
import os
import shutil
import stat
import tempfile


def _probe() -> None:
    """Never called; Numba looks for a cache directory when it wraps this."""


def _own_directory() -> str:
    """Return a cache directory in the temporary directory that only this user can write.

    It has the same name in every process, so that worker processes share it and
    do not each leave one behind. If the name belongs to someone else, a fresh
    directory is made.
    """
    user = os.getuid() if hasattr(os, "getuid") else "user"
    path = os.path.join(tempfile.gettempdir(), f"admesh-numba-{user}")
    try:
        os.mkdir(path, 0o700)
    except FileExistsError:
        pass
    info = os.lstat(path)
    private = not hasattr(os, "getuid") or (info.st_uid == user and not info.st_mode & 0o022)
    if stat.S_ISDIR(info.st_mode) and private and os.access(path, os.W_OK):
        return path
    path = tempfile.mkdtemp(prefix="admesh-numba-")
    atexit.register(shutil.rmtree, path, ignore_errors=True)  # no other process can find it
    return path


def ensure_numba_cache() -> str | None:
    """Give Numba a cache directory in the temporary directory if it has no other.

    Returns the directory, or ``None`` if none was needed. Without a writable
    temporary directory either, Numba is switched off and the slower Python code
    runs.
    """
    try:
        import numba
    except ImportError:
        return None
    try:
        numba.njit(cache=True)(_probe)
        return None
    except RuntimeError:
        pass
    try:
        path = _own_directory()
    except OSError:
        numba.config.DISABLE_JIT = True
        return None
    numba.config.CACHE_DIR = path
    return path

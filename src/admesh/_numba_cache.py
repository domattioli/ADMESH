"""Keep ``import admesh`` working where Numba has no place for its cache.

Numba stores compiled functions next to the package or in the user's cache
directory. If it can write to neither, as in a container with a read-only file
system, ``njit(cache=True)`` raises ``RuntimeError: cannot cache function``.
"""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile


def _probe() -> None:
    """Never called; Numba looks for a cache directory when it wraps this."""


def ensure_numba_cache() -> str | None:
    """Give Numba a temporary cache directory if it has no other.

    Returns the directory, or ``None`` if none was needed. It is removed when
    the process ends. Without a writable temporary directory either, Numba is
    switched off and the slower Python code runs.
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
        path = tempfile.mkdtemp(prefix="admesh-numba-")
    except OSError:
        numba.config.DISABLE_JIT = True
        return None
    owner = os.getpid()
    # A forked worker inherits this handler but must leave the directory alone.
    atexit.register(lambda: os.getpid() == owner and shutil.rmtree(path, ignore_errors=True))
    numba.config.CACHE_DIR = path
    return path

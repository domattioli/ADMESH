"""``import admesh`` works where Numba can write no cache, as on a read-only system."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

import admesh

pytest.importorskip("numba")

SCRIPT = """
import os, sys, tempfile
import numba, numba.core.caching as caching

def refuse(self):
    raise OSError("read-only file system")

for name, locator in vars(caching).items():
    if name.endswith(("InTreeCacheLocator", "InTreeCacheLocatorFsAgnostic", "UserWideCacheLocator")):
        locator.ensure_cache_path = refuse
if sys.argv[1] == "no-temp":
    def no_temp(*args, **kwargs):
        raise FileNotFoundError("No usable temporary directory found")
    tempfile.gettempdir = no_temp

import numpy as np
from admesh._fast_sdf import fast_sdf
from admesh._stages.mesh_size import solve_iter

h = np.full((12, 12), 1.0)
h[6, 6] = 0.1
assert solve_iter(h, np.zeros_like(h), 1.0, 0.1, 0.2, 0.1)[6, 7] < 0.2
if numba.config.CACHE_DIR and hasattr(os, "getuid"):  # Windows has no such bits
    assert os.stat(numba.config.CACHE_DIR).st_mode & 0o077 == 0
print(numba.config.CACHE_DIR, bool(numba.config.DISABLE_JIT))
"""


def run_without_cache(tmp_path: Path, temp: str = "temp") -> tuple[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("NUMBA_")}
    env["PYTHONPATH"] = str(Path(admesh.__file__).parents[1])
    env["TMPDIR"] = env["TEMP"] = env["TMP"] = str(tmp_path)
    run = subprocess.run([sys.executable, "-c", SCRIPT, temp], env=env, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    directory, _, no_jit = run.stdout.strip().rpartition(" ")
    return directory, no_jit


def test_every_process_uses_the_same_temporary_cache(tmp_path: Path) -> None:
    first = run_without_cache(tmp_path)
    assert first == run_without_cache(tmp_path)

    (directory,) = tmp_path.iterdir()  # one, however many processes ran
    assert first == (str(directory), "False")
    assert any(directory.rglob("*.nbi"))


def test_import_without_a_temporary_directory(tmp_path: Path) -> None:
    assert run_without_cache(tmp_path, "no-temp") == ("", "True")


@pytest.mark.skipif(not hasattr(os, "getuid"), reason="needs POSIX permissions")
@pytest.mark.parametrize("trap", ["open to others", "symbolic link", "file"])
def test_a_directory_others_can_write_is_not_used(tmp_path: Path, trap: str) -> None:
    """Numba loads compiled code from its cache, so nobody else may write there."""
    taken = tmp_path / f"admesh-numba-{os.getuid()}"
    if trap == "open to others":
        taken.mkdir()
        taken.chmod(0o777)
    elif trap == "symbolic link":
        (tmp_path / "elsewhere").mkdir()
        taken.symlink_to(tmp_path / "elsewhere")
    else:
        taken.write_text("")

    directory, _ = run_without_cache(tmp_path)
    assert Path(directory).parent == tmp_path
    assert Path(directory) != taken
    assert not Path(directory).exists()  # no other process can use it, so it goes at the end


def test_numba_settings_stay_alone_when_the_cache_works() -> None:
    import numba

    if not os.environ.get("NUMBA_CACHE_DIR"):
        assert "admesh-numba-" not in numba.config.CACHE_DIR

"""benchmarks/bench_speed.py: refusal of --runs 2, unavailable paths, record fields."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "benchmarks" / "bench_speed.py"

RECORD_FIELDS = {
    "domain", "domain_source", "path", "runs", "wall_s", "median_s", "min_s",
    "max_s", "spread_s", "substeps_s", "shares", "n_nodes", "n_elements",
    "min_q", "parity_max_abs", "machine", "python", "numpy", "numba",
    "cpp_build_flags", "date",
}


def _run(*args, env=None):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run([sys.executable, str(SCRIPT), *args],
                          capture_output=True, text=True, env=e, timeout=300)


def test_runs_below_three_is_refused(tmp_path):
    out = tmp_path / "s.json"
    p = _run("--runs", "2", "--domains", "TINY", "--out", str(out))
    assert p.returncode != 0
    assert "at least 3" in p.stderr
    assert not out.exists()


def test_unavailable_path_is_recorded_not_dropped(tmp_path):
    out = tmp_path / "s.json"
    p = _run("--runs", "3", "--domains", "TINY", "--paths", "numpy,cpp",
             "--out", str(out), env={"ADMESH_BENCH_UNAVAILABLE": "cpp"})
    assert p.returncode == 0, p.stderr
    recs = {r["path"]: r for r in json.loads(out.read_text())}
    assert recs["cpp"]["status"] == "unavailable"
    assert recs["numpy"]["status"] == "ok"
    assert "unavailable" in p.stdout


def test_record_has_data_model_fields(tmp_path):
    out = tmp_path / "s.json"
    p = _run("--runs", "3", "--domains", "TINY", "--paths", "numpy",
             "--out", str(out))
    assert p.returncode == 0, p.stderr
    (rec,) = json.loads(out.read_text())
    assert RECORD_FIELDS <= set(rec)
    assert rec["runs"] == 3 and len(rec["wall_s"]) == 3
    assert rec["min_s"] <= rec["median_s"] <= rec["max_s"]
    assert abs(rec["spread_s"] - (rec["max_s"] - rec["min_s"])) < 1e-12
    assert rec["parity_max_abs"] == 0.0
    assert rec["n_nodes"] > 0 and rec["n_elements"] > 0


def test_shares_time_the_solver_substeps(tmp_path):
    """``--shares`` times the port's loop, which ``triangulate`` no longer runs by default."""
    out = tmp_path / "s.json"
    p = _run("--runs", "3", "--domains", "TINY", "--paths", "numpy", "--shares",
             "--out", str(out))
    assert p.returncode == 0, p.stderr
    (rec,) = json.loads(out.read_text())
    assert set(rec["substeps_s"]) == {"delaunay", "fd", "fh", "force", "other"}
    assert all(v > 0 for v in rec["substeps_s"].values()), rec["substeps_s"]

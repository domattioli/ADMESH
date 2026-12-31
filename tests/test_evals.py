"""The scores in benchmarks/evals must be right, or they steer the work the wrong way."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parents[1] / "benchmarks" / "evals"
sys.path.insert(0, str(HERE))
import run as evals
from cases import CASES, FULL, Case

sys.path.remove(str(HERE))


def _strip(n=8, h=1.0):
    """Two rows of even triangles, whose outline is a parallelogram."""
    up = h * np.sqrt(3) / 2
    p = np.array([(i * h + j * h / 2, j * up) for j in range(3) for i in range(n)])
    t = []
    for j in range(2):
        for i in range(n - 1):
            a, b, c, d = j * n + i, j * n + i + 1, (j + 1) * n + i, (j + 1) * n + i + 1
            t += [(a, b, c), (b, d, c)]
    ring = p[[0, n - 1, 3 * n - 1, 2 * n]]
    return p, np.array(t), ring


def test_perfect_mesh_has_perfect_scores():
    p, t, ring = _strip()
    s = evals.score(Case([ring], 1.0, lines=[p[[8, 15]]]), p, t)
    assert s["ok"] is True
    for key in ("q_min", "q_mean", "step", "line_kept"):
        assert s[key] == pytest.approx(1.0, abs=1e-4)
    for key in ("coast_off", "area_off", "size_off"):
        assert s[key] == pytest.approx(0.0, abs=1e-4)


def test_quality_is_that_of_admesh():
    from admesh.quality import mesh_quality

    p, t, ring = _strip()
    p = p + np.random.default_rng(1).uniform(-0.15, 0.15, p.shape)
    s = evals.score(Case([ring], 1.0), p, t)
    low, mean = mesh_quality(p, t)[:2]
    assert (s["q_min"], s["q_mean"]) == pytest.approx((low, mean), abs=1e-4)


def test_flaws_are_seen():
    p, t, ring = _strip()
    good = Case([ring], 1.0, lines=[p[[8, 15]]])
    assert not evals.score(good, p, np.delete(t, [12, 13, 26, 27], axis=0))["ok"]  # two parts, or water missing
    assert not evals.score(good, p, np.vstack([t, t[:1]]))["ok"]  # an edge in three triangles
    crossing = Case([ring], 1.0, lines=[np.array([(1.0, 0.1), (7.0, 1.6)])])
    s = evals.score(crossing, p, t)
    assert s["line_kept"] < 0.95 and not s["ok"]
    # A coast that lies half an element further out.
    wide = Case([ring + 0.5 * np.array([(-1, -1), (1, -1), (1, 1), (-1, 1)])], 1.0)
    assert evals.score(wide, p, t)["coast_off"] == pytest.approx(0.5, abs=0.05)
    assert evals.score(Case([ring], 2.0), p, t)["size_off"] == pytest.approx(0.5, abs=1e-4)


def test_worse_knows_the_direction_and_the_noise():
    assert evals.worse("q_min", {"q_min": 0.6}, {"q_min": 0.5}, 1.0) == -1
    assert evals.worse("q_min", {"q_min": 0.6}, {"q_min": 0.58}, 1.0) == 0
    assert evals.worse("coast_off", {"coast_off": 0.3}, {"coast_off": 0.1}, 1.0) == 1
    assert evals.worse("seconds", {"seconds": 10}, {"seconds": 14}, 1.0) == -1
    assert evals.worse("seconds", {"seconds": 10}, {"seconds": 14}, 1.4) == 0  # a slower machine
    assert evals.worse("seconds", {"seconds": 0.05}, {"seconds": 0.2}, 1.0) == 0
    assert evals.worse("ok", {"ok": True}, {"ok": False}, 1.0) == -1
    assert evals.worse("q_min", {}, {"q_min": 0.5}, 1.0) == 0


def test_a_lost_mesh_counts_as_worse(capsys):
    about = {"commit": "a", "subject": "s", "date": "d", "version": "1", "changed": False, "yardstick": 0.2}
    old = {**about, "cases": {"x": {"ok": True, "q_min": 0.6}}}
    new = {**about, "cases": {"x": {"ok": False, "error": "no triangles"}}}
    assert evals.show(old, new) == 1
    assert "usable mesh True -> False" in capsys.readouterr().out


def test_cases_and_history():
    assert not set(CASES) & set(FULL)
    for name, make in {**CASES, **FULL}.items():
        case = make()
        assert case.h > 0 and all(r.shape[1] == 2 and len(r) >= 3 for r in case.rings), name
    for line in (HERE / "history.jsonl").read_text().splitlines():
        run = json.loads(line)
        assert run["yardstick"] > 0 and set(run["cases"]) <= set(CASES) | set(FULL)

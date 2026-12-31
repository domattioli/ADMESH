"""Track the quality and speed of ADMESH from commit to commit.

    python benchmarks/evals/run.py                 # about a minute; adds a line to history.jsonl
    python benchmarks/evals/run.py --full          # also a million nodes and finer raw coasts
    python benchmarks/evals/run.py --only raw,river
    python benchmarks/evals/run.py --show          # last run against the one before and the rivals
    python benchmarks/evals/run.py --rivals        # measure Gmsh, Triangle and JIGSAW again

The exit code is 1 when a score got worse than the noise allows (see WORSE).
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
HISTORY, RIVALS = HERE / "history.jsonl", HERE / "rivals.json"
sys.path.insert(0, str(HERE))

# Score: (text, better direction, change that counts). Changes are absolute, or a share with "%".
WORSE = {
    "ok": ("usable mesh", +1, 0.5),
    "q_min": ("worst triangle", +1, 0.05),
    "q_mean": ("mean quality", +1, 0.01),
    "step": ("time step", +1, 0.05),
    "coast_off": ("coast off by", -1, 0.05),
    "area_off": ("area off by", -1, 0.01),
    "line_kept": ("lines kept", +1, 0.005),
    "size_off": ("size off by", -1, 0.03),
    "seconds": ("seconds", -1, "25%"),
    "memory_mb": ("memory added, MB", -1, "15%"),
}


def score(case, p, t) -> dict:
    """Numbers that do not depend on the machine. Lengths are in units of the asked element size."""
    import shapely
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    from admesh.api import _polygon_from_rings

    p, t = np.asarray(p, float), np.asarray(t, int)
    used, t = np.unique(t, return_inverse=True)
    p, t = p[used], t.reshape(-1, 3)
    size = case.size or (lambda q: np.full(len(q), case.h))
    x = p[t]
    side = np.stack([np.hypot(*(x[:, (k + 1) % 3] - x[:, k]).T) for k in range(3)], axis=1)
    a, b = x[:, 1] - x[:, 0], x[:, 2] - x[:, 0]
    area = 0.5 * np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0])
    # 2 r / R, as in admesh.mesh_quality
    s = side.sum(axis=1) / 2
    q = np.where(area > 0, 8 * area ** 2 / np.maximum(s * side.prod(axis=1), 1e-300), 0.0)
    height = 2 * area / side.max(axis=1) / size(x.mean(axis=1))
    e = np.sort(np.vstack([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
    e, count = np.unique(e, axis=0, return_counts=True)
    length = np.hypot(*(p[e[:, 0]] - p[e[:, 1]]).T) / size(p[e].mean(axis=1))
    water = shapely.make_valid(_polygon_from_rings(case.rings))
    rim = p[e[count == 1]]
    part = connected_components(coo_matrix((np.ones(len(e)), e.T), shape=(len(p),) * 2), directed=False)[1]
    whole = np.bincount(part[t[:, 0]]).max() / len(t)  # a few stray triangles are easy to drop
    # Distance from the mesh boundary to the coast, at three points per edge.
    at = np.vstack([rim[:, 0] * (1 - w) + rim[:, 1] * w for w in (0.0, 1 / 3, 2 / 3)])
    coast = shapely.STRtree(shapely.linestrings(np.vstack([np.stack([r, np.roll(r, -1, axis=0)], axis=1) for r in case.rings])))
    off = coast.query_nearest(shapely.points(at), return_distance=True, all_matches=False)[1] / size(at)
    out = {
        "nodes": len(p), "q_min": q.min(), "q_1pct": np.percentile(q, 1), "q_mean": q.mean(),
        # The longest stable time step grows with the smallest height; 1 is an even triangle of the asked size.
        "step": height.min() / (np.sqrt(3) / 2),
        "coast_off": np.percentile(off, 95), "area_off": abs(area.sum() / water.area - 1),
        "size_off": np.median(np.abs(length - 1)),
    }
    kept = 1.0
    if case.lines:
        edges = shapely.STRtree(shapely.linestrings(p[e]))
        q_ = np.vstack([shapely.get_coordinates(shapely.line_interpolate_point(g, np.arange(0, g.length, case.h / 10)))
                        for g in map(shapely.linestrings, case.lines)])
        # Nearest mesh edge that runs along the line, not one that only crosses it.
        near = shapely.STRtree(shapely.linestrings(np.vstack([np.stack([r[:-1], r[1:]], axis=1) for r in case.lines])))
        d = near.query_nearest(shapely.points(p), return_distance=True, all_matches=False)[1]
        on = e[(d[e] < 0.25 * case.h).all(axis=1)]
        mid = near.query_nearest(shapely.points(p[on].mean(axis=1)), return_distance=True, all_matches=False)[1]
        edges = shapely.STRtree(shapely.linestrings(p[on[mid < 0.25 * case.h]]))
        kept = (edges.query_nearest(shapely.points(q_), return_distance=True, all_matches=False)[1] < 0.25 * case.h).mean()
        out["line_kept"] = kept
    # Limits: the default quality gate of ADMESH, one connected mesh, no edge in three triangles.
    out["ok"] = bool(q.min() >= 0.3 and q.mean() >= 0.6 and whole > 0.99 and (count <= 2).all()
                     and out["area_off"] < 0.15 and kept > 0.95)
    return {k: round(float(v), 5) if k not in ("ok", "nodes") else v for k, v in out.items()}


def memory(field: str) -> float | None:
    """A memory figure of this process in MB; None where Linux's /proc is missing.

    Not getrusage: its peak is inherited from the process that started this one.
    """
    try:
        lines = Path("/proc/self/status").read_text().splitlines()
    except OSError:
        return None
    return next(int(x.split()[1]) / 1024 for x in lines if x.startswith(field + ":"))


def child(tool: str, name: str, out: str) -> None:
    from cases import CASES, FULL
    from tools import TOOLS

    case = {**CASES, **FULL}[name]()
    before = memory("VmRSS")
    p, t, seconds = TOOLS[tool](case)
    if not len(t):
        raise ValueError("no triangles")
    used = {} if before is None else {"memory_mb": round(memory("VmHWM") - before)}
    Path(out).write_text(json.dumps({**score(case, p, t), "seconds": round(seconds, 3), **used}))


def measure(tool: str, names: list[str], repeats: int, limit: int = 1200) -> dict:
    env = {**os.environ, "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "NUMBA_NUM_THREADS": "1"}
    rows = {}
    for name in names:
        best: dict = {}
        for _ in range(repeats):
            with tempfile.TemporaryDirectory() as d:
                out = Path(d) / "row.json"
                try:
                    r = subprocess.run([sys.executable, __file__, "--child", tool, name, str(out)],
                                       env=env, check=False, capture_output=True, text=True, timeout=limit)
                    row = json.loads(out.read_text()) if out.exists() else {
                        "ok": False, "error": (r.stderr.strip().splitlines() or ["no output"])[-1][:200]}
                except subprocess.TimeoutExpired:
                    row = {"ok": False, "error": f"no mesh after {limit} s"}
            if not best or row.get("seconds", 1e9) < best.get("seconds", 1e9):
                best = row
            if "error" in row or row["seconds"] > 10:
                break
        rows[name] = best
        print(f"  {tool:9}{name:27}", best.get("error") or "  ".join(
            f"{k} {best[k]}" for k in ("nodes", "ok", "q_min", "step", "coast_off", "seconds", "memory_mb") if k in best), flush=True)
    return rows


def yardstick() -> float:
    """Seconds for a fixed piece of work, to compare times from different machines."""
    from scipy.spatial import Delaunay

    p = np.random.default_rng(0).random((200_000, 2))
    times = []
    for _ in range(3):
        t0 = time.perf_counter()
        Delaunay(p)
        np.sort(p[:, 0])
        times.append(time.perf_counter() - t0)
    return round(min(times), 4)


def about() -> dict:
    import admesh

    def git(*a):
        return subprocess.run(["git", "-C", str(Path(admesh.__file__).parent), *a], check=False, capture_output=True, text=True).stdout.strip()

    return {
        "date": datetime.now(UTC).strftime("%Y-%m-%d %H:%M"), "version": admesh.__version__,
        "commit": git("rev-parse", "--short", "HEAD"), "subject": git("log", "-1", "--format=%s"),
        "changed": bool(git("status", "--porcelain", "--", "src")), "python": platform.python_version(),
        "solver": os.environ.get("ADMESH_EVAL_SOLVER", "default"),
        "machine": f"{platform.system()} {platform.machine()}", "yardstick": yardstick(),
    }


def worse(key: str, old: dict, new: dict, pace: float) -> int:
    """-1 worse, 0 about the same, +1 better."""
    if key not in old or key not in new:
        return 0
    _, sign, limit = WORSE[key]
    a, b = float(old[key]), float(new[key])
    if key == "seconds":
        b /= pace
        if max(a, b) < 0.3:
            return 0
    if key == "memory_mb" and max(a, b) < 100:
        return 0
    d = sign * (b - a)
    limit = float(limit[:-1]) / 100 * a if isinstance(limit, str) else limit
    return 0 if abs(d) <= limit else (1 if d > 0 else -1)


def show(old: dict | None, new: dict) -> int:
    """Print the last run; return the number of scores that got worse."""
    rivals = json.loads(RIVALS.read_text()) if RIVALS.exists() else None
    pace = new["yardstick"] / old["yardstick"] if old else 1.0


    def name_of(run):
        solver = run.get("solver", "default")
        return (f"{run['version']} {run['commit']}{'+' if run['changed'] else ''} {run['date']}"
                f"{'' if solver == 'default' else f' solver={solver}'}: {run['subject']}")

    print(f"\nADMESH {name_of(new)}")
    if old:
        print(f"against {name_of(old)}")
    bad, won, held = [], {}, {}
    for name, row in new["cases"].items():
        was = (old or {"cases": {}})["cases"].get(name, {})
        for k in WORSE:
            w = worse(k, was, row, pace)
            if w < 0:
                bad.append(f"{name}: {WORSE[k][0]} {was[k]} -> {row[k]}")
        marks = {k: {1: "+", 0: " ", -1: "!"}[worse(k, was, row, pace)] for k in WORSE}
        print(f"  {name:27}", row.get("error") or "  ".join(
            f"{WORSE[k][0]} {row[k]}{marks[k]}" for k in WORSE if k in row and k != "ok"), "" if row["ok"] else "  NOT USABLE")
        if rivals:
            speed = new["yardstick"] / rivals["yardstick"]
            for k in WORSE:
                best = None
                for r in rivals["tools"].values():
                    x = r.get(name, {})
                    if k in x and (x["ok"] or k == "ok") and (best is None or WORSE[k][1] * (float(x[k]) - float(best)) > 0):
                        best = x[k]
                if best is None and k not in row:
                    continue
                held[k] = held.get(k, 0) + 1
                level = best is None or worse(k, {k: best}, row, speed) >= 0
                won[k] = won.get(k, 0) + bool(k in row and (row["ok"] or k == "ok") and level)
    print(f"\nUsable meshes: {sum(r['ok'] for r in new['cases'].values())} of {len(new['cases'])}")
    if rivals:
        print("Cases where no rival with a usable mesh does better than ADMESH:")
        print("  " + "  ".join(f"{WORSE[k][0]} {won[k]}/{held[k]}" for k in WORSE if k in held))
    print("\nWorse than before:\n  " + "\n  ".join(bad) if bad else "\nNothing got worse." if old else "")
    return len(bad)


def main() -> int:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--full", action="store_true")
    a.add_argument("--only", help="parts of case names, with commas; nothing is saved")
    a.add_argument("--solver", help="the solver argument of admesh.triangulate")
    a.add_argument("--repeats", type=int, default=2, help="the fastest of this many runs counts")
    a.add_argument("--no-save", action="store_true")
    a.add_argument("--show", action="store_true")
    a.add_argument("--rivals", action="store_true")
    a.add_argument("--child", nargs=3, help=argparse.SUPPRESS)
    o = a.parse_args()
    if o.child:
        child(*o.child)
        return 0
    if o.solver:
        os.environ["ADMESH_EVAL_SOLVER"] = o.solver
    history = [json.loads(x) for x in HISTORY.read_text().splitlines()] if HISTORY.exists() else []
    if o.show:
        if not history:
            print("no runs yet")
            return 0
        return min(show(history[-2] if len(history) > 1 else None, history[-1]), 1)
    from cases import CASES, FULL

    names = [n for n in {**CASES, **(FULL if o.full or o.only else {})} if not o.only or any(x in n for x in o.only.split(","))]
    if o.rivals:
        got = {"date": datetime.now(UTC).strftime("%Y-%m-%d"), "yardstick": yardstick(),
               "tools": {t: measure(t, names, o.repeats) for t in ("gmsh", "triangle", "jigsaw")}}
        if not o.only:
            RIVALS.write_text(json.dumps(got, indent=1) + "\n")
        return 0
    run = {**about(), "cases": measure("admesh", names, o.repeats)}
    if not o.only and not o.no_save:
        with HISTORY.open("a") as f:
            f.write(json.dumps(run) + "\n")
    return min(show(history[-1] if history else None, run), 1)


if __name__ == "__main__":
    sys.exit(main())

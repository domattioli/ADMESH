#!/usr/bin/env python3
"""End-to-end speed benchmark for ``admesh.triangulate`` (#244, #216, #218, #217).

One command, one JSON record per (domain, path) pair. See
``specs/032-open-issue-sweep/contracts/benchmark-cli.md`` for the contract.

    python benchmarks/bench_speed.py [--runs N] [--domains WNAT,ENPAC]
        [--paths numpy,cpp,numba] [--shares] [--out benchmarks/results/speed.json]

Paths
-----
numpy : pure NumPy force step (``_HAS_CPP`` forced to False in the child).
cpp   : the optional compiled force step, when it imports.
numba : the additive Numba kernel in ``admesh._accel.distmesh_force``, when it
        imports. It is bound over the C++ hook at run time; no locked source is
        edited.

Each (domain, path) pair runs in a fresh subprocess with one untimed warm-up.
Domains: WNAT, ENPAC (the contract), and TINY (a unit square, used by the tests).
Set ``ADMESH_BENCH_UNAVAILABLE=cpp,numba`` to make a path report ``unavailable``.
Set ``ADMESH_ACCEL=0`` to time the port's solver loop instead of the default one.
``--shares`` always takes its substeps from the port's loop.
"""
from __future__ import annotations

import argparse
import ast
import datetime as _dt
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import tempfile
import time
import warnings
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent
WNAT_FILE = REPO / "tests" / "fixtures" / "fort14" / "adcirc_examples" / "wnat_test.14"
ENPAC_JSON = REPO / "benchmarks" / "data" / "enpac_boundary.json"
DEFAULT_OUT = REPO / "benchmarks" / "results" / "speed.json"

ALL_PATHS = ("numpy", "cpp", "numba")
ALL_DOMAINS = ("WNAT", "ENPAC")
PARITY_LIMIT = 1e-10

# The triangulate() arguments are fixed here and written into the output.
CALL_ARGS = {
    "WNAT": {"h_max": 0.5, "quality_gate": [0.0, 0.0], "solver": "classic"},
    "ENPAC": {"h_max": 1.0, "quality_gate": [0.0, 0.0], "solver": "classic"},
    "TINY": {"h_max": 0.25, "quality_gate": [0.0, 0.0], "solver": "classic"},
}


# ---------------------------------------------------------------------------
# child side
# ---------------------------------------------------------------------------
def _load_domain(name: str):
    from admesh.loaders import (_domain_from_polygon, load_domain_from_fort14,
                                load_domain_from_json)
    if name == "WNAT":
        return load_domain_from_fort14(str(WNAT_FILE)), str(WNAT_FILE.relative_to(REPO))
    if name == "ENPAC":
        env = os.environ.get("ADMESH_ENPAC_14")
        if env:
            return load_domain_from_fort14(env), env
        return load_domain_from_json(str(ENPAC_JSON)), str(ENPAC_JSON.relative_to(REPO))
    if name == "TINY":
        sq = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=float)
        return _domain_from_polygon([sq]), "built-in unit square"
    raise ValueError(f"unknown domain {name!r}")


def _numpy_force_step(p, bars, hbars, Fscale, deltat, nC):
    """Reference NumPy force step; same arithmetic as the inline code in
    ``admesh._stages.distmesh``. Used only to time the force step on the numpy
    path during the instrumented (``--shares``) pass."""
    barvec = p[bars[:, 0]] - p[bars[:, 1]]
    L = np.sqrt((barvec ** 2).sum(axis=1))
    L0 = hbars * Fscale * np.sqrt((L ** 2).sum() / (hbars ** 2).sum())
    F = np.maximum(L0 - L, 0.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        Fvec = np.where(L[:, None] > 0, (F / L)[:, None] * barvec, 0.0)
    Ftot = np.zeros_like(p)
    np.add.at(Ftot, bars[:, 0], Fvec)
    np.add.at(Ftot, bars[:, 1], -Fvec)
    if nC > 0:
        Ftot[:nC] = 0.0
    return p + deltat * Ftot


def _select_path(path: str):
    """Bind the force step for ``path``. Returns (ok, reason, step_fn)."""
    from admesh._stages import distmesh as dm
    if path in os.environ.get("ADMESH_BENCH_UNAVAILABLE", "").split(","):
        return False, "disabled by ADMESH_BENCH_UNAVAILABLE", None
    if path == "numpy":
        dm._HAS_CPP = False
        return True, "", _numpy_force_step
    if path == "cpp":
        if not dm._HAS_CPP:
            return False, "compiled extension did not import", None
        return True, "", dm._cpp_distmesh_step
    if path == "numba":
        try:
            from admesh._accel import distmesh_force
        except Exception as exc:  # ImportError, numba missing
            return False, f"numba kernel unavailable: {exc}", None
        dm._cpp_distmesh_step = distmesh_force.distmesh2d_step
        dm._HAS_CPP = True
        return True, "", distmesh_force.distmesh2d_step
    raise ValueError(path)


class _Timers(dict):
    def wrap(self, key, fn):
        def timed(*a, **k):
            t = time.perf_counter()
            try:
                return fn(*a, **k)
            finally:
                self[key] = self.get(key, 0.0) + time.perf_counter() - t
        return timed


def _instrument(path: str, step_fn):
    """Patch timing wrappers in; return (timers, undo)."""
    import admesh
    from admesh._stages import distmesh as dm
    from admesh._stages import routine
    tm = _Timers()
    undo = []

    def patch(obj, name, new):
        # None: the C++ hook has no name to restore when the extension is not built
        undo.append((obj, name, getattr(obj, name, None)))
        setattr(obj, name, new)

    patch(dm, "_delaunay", tm.wrap("delaunay", dm._delaunay))
    if path == "numpy":
        # time the force step through the hook; same arithmetic as the inline code
        patch(dm, "_cpp_distmesh_step", tm.wrap("force", step_fn))
        patch(dm, "_HAS_CPP", True)
    else:
        patch(dm, "_cpp_distmesh_step", tm.wrap("force", dm._cpp_distmesh_step))
    orig_dm2d = routine.distmesh2d

    def dm2d(*a, **k):
        if k.get("fd") is not None:
            k["fd"] = tm.wrap("fd", k["fd"])
        if k.get("fh") is not None:
            k["fh"] = tm.wrap("fh", k["fh"])
        return orig_dm2d(*a, **k)

    patch(routine, "distmesh2d", dm2d)
    accel = os.environ.get("ADMESH_ACCEL")
    os.environ["ADMESH_ACCEL"] = "0"  # the substeps above are those of the port's loop
    # sdf_grid and solve_iter: patch every module that bound the name
    for mod_name, attr, key in (("eval_sdf_grid", "eval_sdf_grid", "sdf_grid"),
                                ("solve_iter", "solve_iter", "solve_iter")):
        orig = None
        mods = [m for n, m in list(sys.modules.items())
                if n.startswith("admesh") and m is not None and hasattr(m, attr)]
        for m in mods:
            f = getattr(m, attr)
            if callable(f) and getattr(f, "__name__", "") == attr:
                orig = orig or f
        if orig is None:
            continue
        wrapped = tm.wrap(key, orig)
        for m in mods:
            if getattr(m, attr) is orig:
                patch(m, attr, wrapped)

    def restore():
        for obj, name, val in reversed(undo):
            setattr(obj, name, val)
        if accel is None:
            del os.environ["ADMESH_ACCEL"]
        else:
            os.environ["ADMESH_ACCEL"] = accel
    return tm, restore


def _child(args) -> int:
    warnings.simplefilter("ignore")
    ok, reason, step_fn = _select_path(args.path)
    if not ok:
        print(json.dumps({"status": "unavailable", "reason": reason}))
        return 0
    import admesh
    domain, source = _load_domain(args.domain)
    call = dict(CALL_ARGS[args.domain])
    call["quality_gate"] = tuple(call["quality_gate"])

    def run(**extra):
        t = time.perf_counter()
        m = admesh.triangulate(domain, **call, **extra)
        return m, time.perf_counter() - t

    run()  # warm-up, untimed (Numba compile, imports, caches)
    walls, mesh = [], None
    for _ in range(args.runs):
        mesh, w = run()
        walls.append(w)
    rec = {
        "status": "ok", "domain_source": source, "wall_s": walls,
        "n_nodes": int(len(mesh.nodes)), "n_elements": int(len(mesh.elements)),
        "min_q": float(np.min(mesh.quality)), "call_args": CALL_ARGS[args.domain],
    }
    np.save(args.nodes_out, np.asarray(mesh.nodes, dtype=np.float64))

    if args.shares:
        def profile(**extra):
            tm, restore = _instrument(args.path, step_fn)
            try:
                _, wall = run(**extra)
            finally:
                restore()
            return tm, wall

        subs = {"delaunay": [], "fd": [], "fh": [], "force": [], "other": []}
        shares = {}
        for i in range(args.runs):
            tm, wall = profile()
            parts = {k: tm.get(k, 0.0) for k in ("delaunay", "fd", "fh", "force")}
            for k, v in parts.items():
                subs[k].append(v)
            subs["other"].append(wall - sum(parts.values()))
            if i == 0:
                shares["default"] = {k: tm.get(k, 0.0) / wall
                                     for k in ("sdf_grid", "solve_iter")}
        tm, wall = profile(channel_refine=True)
        shares["channel_refine"] = {k: tm.get(k, 0.0) / wall
                                    for k in ("sdf_grid", "solve_iter")}
        rec["substeps_s"] = {k: statistics.median(v) for k, v in subs.items()}
        rec["shares"] = shares
    print(json.dumps(rec))
    return 0


# ---------------------------------------------------------------------------
# parent side
# ---------------------------------------------------------------------------
def _spawn(domain: str, path: str, runs: int, shares: bool):
    with tempfile.TemporaryDirectory() as td:
        nodes = Path(td) / "nodes.npy"
        cmd = [sys.executable, str(Path(__file__).resolve()), "--child",
               "--domain", domain, "--path", path, "--runs", str(runs),
               "--nodes-out", str(nodes)]
        if shares:
            cmd.append("--shares")
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            return {"status": "failed", "reason": proc.stderr.strip()[-400:]}, None
        try:
            rec = json.loads(proc.stdout.strip().splitlines()[-1])
        except Exception:
            return {"status": "failed", "reason": "no JSON from child"}, None
        arr = np.load(nodes) if nodes.exists() else None
        return rec, arr


def _cpp_build_flags() -> str:
    """Flags ``setup.py`` adds for the extension on Linux and macOS.

    ``setup.py`` builds the extension that Python imports, not the optional
    ``CMakeLists.txt``. A ``CFLAGS`` set at build time is not visible here.
    """
    if sys.platform == "win32":
        return "/O2"
    m = re.search(r"^UNIX_COMPILE_ARGS = (\[.*\])$",
                  (REPO / "setup.py").read_text(), re.MULTILINE)
    return " ".join(ast.literal_eval(m.group(1))) if m else "unknown"


def _provenance() -> dict:
    try:
        import numba
        nb = numba.__version__
    except Exception:
        nb = "not installed"
    return {
        "machine": f"{platform.platform()} {platform.machine()}",
        "python": platform.python_version(), "numpy": np.__version__,
        "numba": nb, "cpp_build_flags": _cpp_build_flags(),
        "date": _dt.date.today().isoformat(),
    }


def _parity(ref, arr) -> float | None:
    if ref is None or arr is None or ref.shape != arr.shape:
        return None
    return float(np.max(np.abs(ref - arr))) if ref.size else 0.0


def build_records(domains, paths, runs, shares):
    prov = _provenance()
    records, failed = [], False
    for dom in domains:
        ref_nodes = None
        order = sorted(paths, key=lambda p: p != "numpy")  # numpy first
        for path in order:
            rec, arr = _spawn(dom, path, runs, shares)
            out = {"domain": dom, "path": path, "runs": runs}
            if rec["status"] != "ok":
                out.update(status=rec["status"], reason=rec.get("reason", ""))
                failed |= rec["status"] == "failed"
                records.append(out)
                continue
            w = rec["wall_s"]
            if path == "numpy":
                ref_nodes = arr
            out.update(
                status="ok", domain_source=rec["domain_source"], wall_s=w,
                median_s=statistics.median(w), min_s=min(w), max_s=max(w),
                spread_s=max(w) - min(w),
                substeps_s=rec.get("substeps_s", {}), shares=rec.get("shares", {}),
                n_nodes=rec["n_nodes"], n_elements=rec["n_elements"],
                min_q=rec["min_q"],
                parity_max_abs=0.0 if path == "numpy" else _parity(ref_nodes, arr),
                call_args=rec["call_args"], **prov)
            records.append(out)
    return records, failed


def format_table(records) -> str:
    base = {r["domain"]: r for r in records
            if r["path"] == "numpy" and r.get("status") == "ok"}
    lines = ["| domain | path | median s | min s | max s | spread s | ratio vs numpy | parity max abs | note |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in records:
        if r.get("status") != "ok":
            lines.append(f"| {r['domain']} | {r['path']} | {r['status']} | | | | | | {r.get('reason','')[:60]} |")
            continue
        b = base.get(r["domain"])
        ratio, note = "", ""
        if b is not None and r["path"] != "numpy":
            ratio = f"{b['median_s'] / r['median_s']:.2f}x"
            par = r["parity_max_abs"]
            if par is None or par > PARITY_LIMIT:
                note = "parity not met; ratio does not count"
            if abs(b["median_s"] - r["median_s"]) < b["spread_s"] + r["spread_s"]:
                note = (note + "; " if note else "") + "not distinguishable (gap below combined spread)"
        par = r["parity_max_abs"]
        lines.append(
            f"| {r['domain']} | {r['path']} | {r['median_s']:.3f} | {r['min_s']:.3f} | "
            f"{r['max_s']:.3f} | {r['spread_s']:.3f} | {ratio} | "
            f"{'n/a' if par is None else f'{par:.2e}'} | {note} |")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--domains", default=",".join(ALL_DOMAINS))
    ap.add_argument("--paths", default=",".join(ALL_PATHS))
    ap.add_argument("--shares", action="store_true")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--domain", help=argparse.SUPPRESS)
    ap.add_argument("--path", help=argparse.SUPPRESS)
    ap.add_argument("--nodes-out", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.runs < 3:
        ap.error("--runs must be at least 3 (a median of fewer runs is not reported)")
    if args.child:
        return _child(args)
    domains = [d.strip() for d in args.domains.split(",") if d.strip()]
    paths = [p.strip() for p in args.paths.split(",") if p.strip()]
    for d in domains:
        if d not in CALL_ARGS:
            ap.error(f"unknown domain {d!r}")
    for p in paths:
        if p not in ALL_PATHS:
            ap.error(f"unknown path {p!r}")
    records, failed = build_records(domains, paths, args.runs, args.shares)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(records, indent=2))
    print(format_table(records))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

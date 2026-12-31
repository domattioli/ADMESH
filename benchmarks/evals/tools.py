"""One function per mesh generator: ``case -> (nodes, triangles, seconds)``."""
from __future__ import annotations

import itertools
import os
import time
import warnings

import numpy as np


def _unique(rings, lines):
    """Points without repeats, and the segments of the rings and lines as pairs of them."""
    at: dict[tuple[float, float], int] = {}

    def ids(xy):
        return [at.setdefault((float(x), float(y)), len(at)) for x, y in xy]

    outline = [ids(r) for r in rings]
    inner = [ids(x) for x in lines]
    return np.array(list(at)), outline, inner


def _hole_points(rings):
    import shapely

    return [shapely.make_valid(shapely.Polygon(r)).representative_point().coords[0] for r in rings[1:]]


def admesh(case):
    """What a user gets with the defaults, plus ``simplify="auto"`` for a raw coast and run.py's ``--solver``."""
    import admesh

    warnings.simplefilter("ignore")
    # Versions before "auto" get their default, which is what their users got.
    options = {"simplify": "auto"} if case.raw and '"auto"' in admesh.triangulate.__doc__ else {}
    if os.environ.get("ADMESH_EVAL_SOLVER"):  # set by run.py --solver
        options["solver"] = os.environ["ADMESH_EVAL_SOLVER"]
    angle = np.linspace(0, 2 * np.pi, 400)[:-1]
    star = (1 + 0.1 * np.sin(40 * angle))[:, None] * np.column_stack([np.cos(angle), np.sin(angle)])
    first = [star] if case.raw else [np.array([(0, 0), (1, 0), (1, 1), (0, 1)], float)]
    # Compile everything first; that is not part of the time.
    admesh.triangulate(admesh.Domain.from_polygon(first), h_max=0.015, quality_gate=None, **options)
    t0 = time.perf_counter()
    d = admesh.Domain.from_polygon(case.rings, **({"constraints": list(case.lines)} if case.lines else {}))
    m = admesh.triangulate(
        d, h_max=case.h, h_min=case.h_min, size_field=case.size, quality_gate=None, seed=0, **options)
    return m.nodes, m.elements, time.perf_counter() - t0


def gmsh(case):
    import gmsh

    p, outline, inner = _unique(case.rings, case.lines)
    t0 = time.perf_counter()
    gmsh.initialize()
    for k, v in (("General.Terminal", 0), ("General.NumThreads", 1), ("Mesh.MeshSizeMax", case.h), ("Mesh.Algorithm", 6)):
        gmsh.option.setNumber(k, v)
    g = gmsh.model.geo
    tag = [g.addPoint(x, y, 0.0, case.h) for x, y in p]
    loops = [g.addCurveLoop([g.addLine(tag[a], tag[b]) for a, b in zip(r, r[1:] + r[:1])]) for r in outline]
    s = g.addPlaneSurface(loops)
    lines = [g.addLine(tag[a], tag[b]) for r in inner for a, b in itertools.pairwise(r)]
    g.synchronize()
    if lines:
        gmsh.model.mesh.embed(1, lines, 2, s)
    if case.size is not None:
        gmsh.model.mesh.setSizeCallback(lambda d, t, x, y, z, lc: float(case.size(np.array([[x, y]]))[0]))
    gmsh.model.mesh.generate(2)
    ids, xyz, _ = gmsh.model.mesh.getNodes()
    tri = gmsh.model.mesh.getElementsByType(2)[1].astype(int)
    seconds = time.perf_counter() - t0
    at = np.zeros(int(ids.max()) + 1, dtype=int)
    at[ids.astype(int)] = np.arange(len(ids))
    gmsh.finalize()
    return xyz.reshape(-1, 3)[:, :2], at[tri].reshape(-1, 3), seconds


def triangle(case):
    import triangle

    p, outline, inner = _unique(case.rings, case.lines)
    seg = [e for r in outline for e in zip(r, r[1:] + r[:1])] + [e for r in inner for e in itertools.pairwise(r)]
    geo = {"vertices": p, "segments": np.array(seg)}
    if len(case.rings) > 1:
        geo["holes"] = np.array(_hole_points(case.rings))
    area = np.sqrt(3) / 4 * 1.8  # gives about the node count of the others
    t0 = time.perf_counter()
    out = triangle.triangulate(geo, f"pq30a{area * case.h ** 2:.12f}")
    for _ in range(8 if case.size is not None else 0):
        x, t = out["vertices"], out["triangles"]
        a, b = x[t[:, 1]] - x[t[:, 0]], x[t[:, 2]] - x[t[:, 0]]
        most = area * case.size(x[t].mean(axis=1)) ** 2
        if (0.5 * np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) <= most).all():
            break
        out["triangle_max_area"] = most[:, None]
        out = triangle.triangulate(out, "prq30a")
    return out["vertices"], out["triangles"], time.perf_counter() - t0


def jigsaw(case):
    import jigsawpy

    p, outline, inner = _unique(case.rings, case.lines)
    seg = [e for r in outline for e in zip(r, r[1:] + r[:1])] + [e for r in inner for e in itertools.pairwise(r)]
    t0 = time.perf_counter()
    o, g, m, f = jigsawpy.jigsaw_jig_t(), jigsawpy.jigsaw_msh_t(), jigsawpy.jigsaw_msh_t(), jigsawpy.jigsaw_msh_t()
    g.mshID, g.ndims = "euclidean-mesh", 2
    g.vert2 = np.array([((x, y), 0) for x, y in p], dtype=g.VERT2_t)
    g.edge2 = np.array([((a, b), 0) for a, b in seg], dtype=g.EDGE2_t)
    # Only the outline bounds the area; lines are kept as inner edges.
    n = sum(map(len, outline))
    g.bound = np.array([(1, j, jigsawpy.jigsaw_def_t.JIGSAW_EDGE2_TAG) for j in range(n)], dtype=g.BOUND_t)
    o.hfun_scal, o.mesh_dims, o.optm_iter, o.verbosity = "absolute", 2, 32, 0
    o.hfun_hmax, o.hfun_hmin = case.h, case.h_min or 0.0
    if case.size is not None:
        low, high = p.min(axis=0), p.max(axis=0)
        x, y = (np.arange(low[i], high[i] + case.h_min, case.h_min) for i in (0, 1))
        f.mshID, f.ndims, f.xgrid, f.ygrid = "euclidean-grid", 2, x, y
        X, Y = np.meshgrid(x, y)
        f.value = case.size(np.column_stack([X.ravel(), Y.ravel()])).reshape(X.shape).astype(np.float32)
        jigsawpy.lib.jigsaw(o, g, m, None, f)
    else:
        jigsawpy.lib.jigsaw(o, g, m)
    return m.vert2["coord"].copy(), m.tria3["index"].astype(int), time.perf_counter() - t0


TOOLS = {"admesh": admesh, "gmsh": gmsh, "triangle": triangle, "jigsaw": jigsaw}

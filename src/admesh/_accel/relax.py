"""Mesh generator for ``triangulate(solver="fast")``.

The force loop of distmesh triangulates again and again and moves every node in
every round. Here the points are triangulated once, the boundary segments become
edges, and the triangles outside are removed. From then on

* a node moves only as far as its triangles stay the right way round, so the mesh
  always ends at the boundary and the distance function is not needed any more;
* edges are flipped where the Delaunay property is lost, in place;
* a node rests when it and its neighbors have stopped moving. In an even mesh the
  seeds away from the coast are in place from the start, and cost next to nothing.

A node moves to the weighted mean of the circumcenters around it (Chen and Holst
2011, optimal Delaunay triangulation), with weights that let the edges follow the
size field. After that :func:`_polish` works on the triangles that are still
flat: it flips edges and moves nodes so that the worst triangle gets better.
"""
from __future__ import annotations

import numpy as np

from admesh._accel.delaunay import AVAILABLE, _jit, delaunay

__all__ = ["AVAILABLE", "relax"]


@_jit
def _neighbors(t, n):
    """``nb[i, k]``: the triangle across the edge opposite corner ``k``, or -1."""
    m = len(t)
    start = np.zeros(n + 1, dtype=np.int64)
    for i in range(m):
        for k in range(3):
            start[t[i, k] + 1] += 1
    for i in range(n):
        start[i + 1] += start[i]
    at = start[:-1].copy()
    star = np.empty(3 * m, dtype=np.int32)
    for i in range(m):
        for k in range(3):
            v = t[i, k]
            star[at[v]] = i
            at[v] += 1
    nb = np.full((m, 3), -1, dtype=np.int32)
    for i in range(m):
        for k in range(3):
            u, v = t[i, (k + 1) % 3], t[i, (k + 2) % 3]
            for s in range(start[u], start[u + 1]):
                j = star[s]
                if j != i and (t[j, 0] == v or t[j, 1] == v or t[j, 2] == v):
                    nb[i, k] = j
                    break
    return nb


@_jit
def _fan(t, nb, v, first, out):
    """Write the triangles around ``v`` to ``out``; return their number, or -1 if there are too many."""
    n = 0
    i = first
    while True:
        if n == len(out):
            return -1
        out[n] = i
        n += 1
        k = 0
        while t[i, k] != v:
            k += 1
        j = nb[i, (k + 1) % 3]
        if j == first:
            return n
        if j < 0:
            break
        i = j
    i = first  # v is on the boundary: go round the other way too
    while True:
        k = 0
        while t[i, k] != v:
            k += 1
        i = nb[i, (k + 2) % 3]
        if i < 0:
            return n
        if n == len(out):
            return -1
        out[n] = i
        n += 1


@_jit
def _lock(t, nb, one, segments):
    """Flags for the edges in ``segments``, and the first segment that is no edge (or -1)."""
    held = np.zeros((len(t), 3), dtype=np.bool_)
    missing = -1
    fan = np.empty(256, dtype=np.int64)
    for s in range(len(segments)):
        a, b = segments[s]
        found = False
        n = _fan(t, nb, a, one[a], fan) if one[a] >= 0 else 0
        for i in fan[:max(n, 0)]:
            for k in range(3):
                u, v = t[i, (k + 1) % 3], t[i, (k + 2) % 3]
                if (u == a and v == b) or (u == b and v == a):
                    held[i, k] = found = True
        if not found and missing < 0:
            missing = s
    return held, missing


@_jit
def _regions(p, t, nb, held):
    """Number the regions between held edges; return the numbers and the largest triangle of each."""
    m = len(t)
    label = np.full(m, -1, dtype=np.int32)
    stack = np.empty(m, dtype=np.int32)
    largest = []
    for s in range(m):
        if label[s] >= 0:
            continue
        c = len(largest)
        label[s] = c
        stack[0] = s
        top = 1
        best, area = s, -1.0
        while top:
            top -= 1
            i = stack[top]
            a, b, d = t[i]
            size = (p[b, 0] - p[a, 0]) * (p[d, 1] - p[a, 1]) - (p[b, 1] - p[a, 1]) * (p[d, 0] - p[a, 0])
            if size > area:
                best, area = i, size
            for k in range(3):
                j = nb[i, k]
                if j >= 0 and not held[i, k] and label[j] < 0:
                    label[j] = c
                    stack[top] = j
                    top += 1
        largest.append(best)
    return label, np.array(largest)


@_jit
def _try_flip(p, h, t, nb, held, one, i, k, shape):
    """Flip the edge opposite corner ``k`` of triangle ``i`` if that helps.

    Without ``shape`` it helps when the Delaunay property is lost, with it when the
    worse of the two triangles gets better.
    """
    j = nb[i, k]
    if j < 0 or held[i, k]:
        return False
    a, u, v = t[i, k], t[i, (k + 1) % 3], t[i, (k + 2) % 3]
    q = 0
    while nb[j, q] != i:
        q += 1
    d = t[j, q]
    if shape:
        old = min(_quality(p, h, a, u, v), _quality(p, h, d, v, u))
        if min(_quality(p, h, a, u, d), _quality(p, h, a, d, v)) <= old + 1e-6:
            return False
    else:
        # The angles opposite the edge add up to more than 180 degrees (sin < 0).
        ux, uy, vx, vy = p[u, 0] - p[a, 0], p[u, 1] - p[a, 1], p[v, 0] - p[a, 0], p[v, 1] - p[a, 1]
        sx, sy, wx, wy = p[v, 0] - p[d, 0], p[v, 1] - p[d, 1], p[u, 0] - p[d, 0], p[u, 1] - p[d, 1]
        cos1, sin1 = ux * vx + uy * vy, ux * vy - uy * vx
        cos2, sin2 = sx * wx + sy * wy, sx * wy - sy * wx
        turn = sin1 * cos2 + cos1 * sin2
        if turn >= -1e-10 * (abs(sin1 * cos2) + abs(cos1 * sin2)):
            return False
        if _twice_area(p, a, u, d) <= 0.0 or _twice_area(p, a, d, v) <= 0.0:
            return False
    # (a, u, v) + (d, v, u)  ->  (a, u, d) + (a, d, v)
    nva, hva = nb[i, (k + 1) % 3], held[i, (k + 1) % 3]
    nau, hau = nb[i, (k + 2) % 3], held[i, (k + 2) % 3]
    nud, hud = nb[j, (q + 1) % 3], held[j, (q + 1) % 3]
    ndv, hdv = nb[j, (q + 2) % 3], held[j, (q + 2) % 3]
    t[i, 0], t[i, 1], t[i, 2] = a, u, d
    nb[i, 0], nb[i, 1], nb[i, 2] = nud, j, nau
    held[i, 0], held[i, 1], held[i, 2] = hud, False, hau
    t[j, 0], t[j, 1], t[j, 2] = a, d, v
    nb[j, 0], nb[j, 1], nb[j, 2] = ndv, nva, i
    held[j, 0], held[j, 1], held[j, 2] = hdv, hva, False
    if nud >= 0:
        for w in range(3):
            if nb[nud, w] == j:
                nb[nud, w] = i
    if nva >= 0:
        for w in range(3):
            if nb[nva, w] == i:
                nb[nva, w] = j
    one[a] = one[u] = one[d] = i
    one[v] = j
    return True


@_jit
def _twice_area(p, a, b, c):
    return (p[b, 0] - p[a, 0]) * (p[c, 1] - p[a, 1]) - (p[b, 1] - p[a, 1]) * (p[c, 0] - p[a, 0])


@_jit
def _quality(p, h, a, b, c):
    """How good a triangle is, up to 1; -1 when it is the wrong way round.

    The smaller of 2 r / R, as in ``mesh_quality``, and 1.2 times the height as a share
    of that of an even triangle of the size asked for. The time step of a tide model
    goes with the smallest height in the mesh.
    """
    ux, uy, vx, vy = p[b, 0] - p[a, 0], p[b, 1] - p[a, 1], p[c, 0] - p[a, 0], p[c, 1] - p[a, 1]
    area = 0.5 * (ux * vy - uy * vx)
    if area <= 0.0:
        return -1.0
    l1, l2 = np.sqrt(ux * ux + uy * uy), np.sqrt(vx * vx + vy * vy)
    l3 = np.sqrt((vx - ux) ** 2 + (vy - uy) ** 2)
    shape = 16.0 * area * area / ((l1 + l2 + l3) * l1 * l2 * l3)
    height = 2.0 * area / max(l1, l2, l3) / (0.8660254037844386 * (h[a] + h[b] + h[c]) / 3.0)
    return min(shape, 1.2 * height)


@_jit
def _sweep(p, t, nb, held, one, fixed, awake, h, tol, pull):
    """Move every awake node once and restore the Delaunay property around it.

    Returns how many nodes moved further than ``tol`` times their size.
    """
    fan = np.empty(64, dtype=np.int64)
    n = len(p)
    asleep = np.zeros(n, dtype=np.bool_)
    moved = 0
    up = down = 0.0
    for i in range(len(t)):
        for k in range(3):
            a, b = t[i, k], t[i, (k + 1) % 3]
            up += (p[a, 0] - p[b, 0]) ** 2 + (p[a, 1] - p[b, 1]) ** 2
            down += (0.5 * (h[a] + h[b])) ** 2
    scale = np.sqrt(up / down)
    for v in range(n):
        if fixed[v] or not awake[v] or one[v] < 0:
            continue
        m = _fan(t, nb, v, one[v], fan)
        if m < 3:
            continue
        x, y = p[v]
        dx = dy = 0.0
        for s in range(m):
            i = fan[s]
            k = 0
            while t[i, k] != v:
                k += 1
            a = t[i, (k + 1) % 3]
            ax, ay = x - p[a, 0], y - p[a, 1]
            now = np.sqrt(ax * ax + ay * ay)
            want = 1.2 * scale * 0.5 * (h[v] + h[a])
            push = 0.3 * max(want - now, 0.0) / now
            dx += push * ax
            dy += push * ay
        far = np.sqrt(dx * dx + dy * dy) / h[v]
        if far < 1e-9:
            asleep[v] = True
            continue
        if far > 0.5:
            dx, dy = dx * 0.5 / far, dy * 0.5 / far
        for _ in range(6):
            p[v, 0], p[v, 1] = x + dx, y + dy
            good = True
            for s in range(m):
                i = fan[s]
                a, b, c = t[i, 0], t[i, 1], t[i, 2]
                if _twice_area(p, a, b, c) <= 0.02 * h[v] * h[v]:
                    good = False
                    break
            if good:
                break
            dx, dy = 0.5 * dx, 0.5 * dy
        else:
            p[v, 0], p[v, 1] = x, y
            dx = dy = 0.0
        if dx * dx + dy * dy <= (tol * h[v]) ** 2:
            asleep[v] = True
        else:
            moved += 1
        for s in range(m):
            i = fan[s]
            for k in range(3):
                if t[i, k] != v and not asleep[v]:
                    awake[t[i, k]] = True
            for k in range(3):
                if _try_flip(p, h, t, nb, held, one, i, k, False):
                    break
    for v in range(n):
        if asleep[v]:
            awake[v] = False
    return moved


@_jit
def _fan_score(p, h, t, fan, m):
    """The worst quality in the fan, and a tenth of the mean to settle ties."""
    low, total = 1.0, 0.0
    for s in range(m):
        q = _quality(p, h, t[fan[s], 0], t[fan[s], 1], t[fan[s], 2])
        low = min(low, q)
        total += q
    return low + 0.1 * total / m if low > 0.0 else low


@_jit
def _along(p, t, nb, held, fan, m, v):
    """The two neighbors of ``v`` along held or boundary edges, or twice the same point."""
    ends = np.zeros((2, 2))
    n = 0
    for s in range(m):
        i = fan[s]
        for k in range(3):
            if t[i, k] == v:
                continue
            # The edge opposite corner k runs from v to o.
            o = t[i, (k + 1) % 3] if t[i, (k + 1) % 3] != v else t[i, (k + 2) % 3]
            if (nb[i, k] < 0 or held[i, k]) and (n == 0 or p[o, 0] != ends[0, 0] or p[o, 1] != ends[0, 1]):
                if n == 2:
                    n = 3
                    break
                ends[n, 0], ends[n, 1] = p[o]
                n += 1
        if n == 3:
            break
    if n != 2:
        return 0.0, 0.0, 0.0, 0.0
    return ends[0, 0], ends[0, 1], ends[1, 0], ends[1, 1]


@_jit
def _polish(p, h, t, nb, held, one, fixed, slides, goal, rounds):
    """Improve the triangles below quality ``goal`` with flips and small moves of their nodes.

    A node in ``slides`` moves along the coast, if that is straight there.
    """
    fan = np.empty(64, dtype=np.int64)
    side = np.sqrt(0.5)
    round_about = ((1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0), (side, side), (side, -side), (-side, side), (-side, -side))
    last = np.full(len(p), -1, dtype=np.int32)
    todo = np.empty(len(t), dtype=np.int32)
    count = 0
    for i in range(len(t)):
        if _quality(p, h, t[i, 0], t[i, 1], t[i, 2]) < goal:
            todo[count] = i
            count += 1
    listed = np.zeros(len(t), dtype=np.bool_)
    for r in range(rounds):
        changed = 0
        listed[:] = False
        new = np.empty(len(t), dtype=np.int32)
        fresh = 0
        for z in range(count):
            i = todo[z]
            if _quality(p, h, t[i, 0], t[i, 1], t[i, 2]) >= goal:
                continue
            for k in range(3):
                j = nb[i, k]
                if _try_flip(p, h, t, nb, held, one, i, k, True):
                    changed += 1
                    for w in (i, j):
                        if not listed[w]:
                            listed[w] = True
                            new[fresh] = w
                            fresh += 1
                    break
            for k in range(3):
                v = t[i, k]
                if fixed[v] and not slides[v] or last[v] == r:
                    continue
                last[v] = r
                m = _fan(t, nb, v, one[v], fan)
                if m < 0 or m < 3 and not slides[v]:
                    continue
                x0, y0 = p[v]
                ways = round_about
                if slides[v]:
                    ax, ay, bx, by = _along(p, t, nb, held, fan, m, v)
                    ab = np.sqrt((bx - ax) ** 2 + (by - ay) ** 2)
                    if ab == 0.0 or abs((x0 - ax) * (by - ay) - (y0 - ay) * (bx - ax)) > 1e-9 * ab * ab:
                        continue
                    wx, wy = (bx - ax) / ab, (by - ay) / ab
                    ways = ((wx, wy), (-wx, -wy), (wx, wy), (-wx, -wy), (wx, wy), (-wx, -wy), (wx, wy), (-wx, -wy))
                length = cx = cy = 0.0
                for s in range(m):
                    for c in range(3):
                        o = t[fan[s], c]
                        if o != v:
                            length += np.sqrt((p[o, 0] - x0) ** 2 + (p[o, 1] - y0) ** 2)
                            cx += p[o, 0]
                            cy += p[o, 1]
                length, cx, cy = length / (2 * m), cx / (2 * m), cy / (2 * m)
                best, bx, by = _fan_score(p, h, t, fan, m), x0, y0
                if not slides[v]:
                    p[v, 0], p[v, 1] = cx, cy
                    now = _fan_score(p, h, t, fan, m)
                    if now > best:
                        best, bx, by = now, cx, cy
                reach = 0.16 * length
                while reach > 0.004 * length:
                    x, y = bx, by
                    better = False
                    for wx, wy in ways:
                        p[v, 0], p[v, 1] = x + reach * wx, y + reach * wy
                        now = _fan_score(p, h, t, fan, m)
                        if now > best + 1e-9:
                            best, bx, by, better = now, p[v, 0], p[v, 1], True
                    if not better:
                        reach *= 0.5
                p[v, 0], p[v, 1] = bx, by
                if abs(bx - x0) + abs(by - y0) > 1e-3 * length:
                    changed += 1
                    for s in range(m):
                        w = fan[s]
                        if not listed[w]:
                            listed[w] = True
                            new[fresh] = w
                            fresh += 1
        # Triangles that did not change keep their place on the list only if a neighbor did.
        count = 0
        for z in range(fresh):
            i = new[z]
            if _quality(p, h, t[i, 0], t[i, 1], t[i, 2]) < goal:
                todo[count] = i
                count += 1
        if not changed or not count:
            break


def relax(free, pinned, segments, inside, size, *, lines=None, slides=None, tol=5e-3, rest=0.01, sweeps=200, goal=0.9, on_sweep=None):
    """Mesh the region bounded by ``segments``; return ``(p, t)`` or ``None``.

    Parameters
    ----------
    free, pinned : ndarray
        Points that may move and points that may not. ``pinned`` come first in ``p``.
    segments : ndarray
        Index pairs into ``pinned`` that bound the region.
    inside : callable
        Signed distance, negative inside. Called once per region between segments.
    size : callable or None
        Target edge length at points; ``None`` for an even mesh.
    lines : ndarray, optional
        Index pairs into ``pinned`` that must be edges inside the region.
    slides : ndarray of bool, optional
        The ``pinned`` points that may slide along a straight coast at the end.
    tol, rest : float
        Stop when fewer than the share ``rest`` of the free nodes moved by more than
        ``tol`` times their size.
    goal : float
        Quality below which a triangle is improved at the end.

    ``None`` means: use another method. Numba is missing, or rounding broke the
    triangulation.
    """
    from admesh._cdt import constrained_triangles

    # Four points far out. Without them the nodes on a straight outer coast lie on the
    # hull, where rounding makes triangles without area.
    low, high = pinned.min(axis=0), pinned.max(axis=0)
    out = 0.5 * (low + high) + (high - low).max() * np.array([(-2.0, -1.7), (2.1, -1.8), (1.9, 2.0), (-1.8, 2.2)])
    p = np.vstack([pinned, free, out]).astype(np.float64)
    n, k = len(p), len(pinned)
    # Nodes on a straight coast are on one line only up to rounding, which also makes such
    # triangles. A small, known shift settles the matter. It is not kept.
    shift = np.random.default_rng(0).uniform(-1e-9, 1e-9, (k, 2)) * (high - low).max()
    t = delaunay(np.vstack([p[:k] + shift, p[k:]]))
    if t is None:
        return None
    t = t.astype(np.int32)
    forced = segments if lines is None or not len(lines) else np.vstack([segments, lines])
    for again in range(2):
        nb = _neighbors(t, n)
        one = np.full(n, -1, dtype=np.int32)
        one[t.ravel()] = np.repeat(np.arange(len(t), dtype=np.int32), 3)
        held, missing = _lock(t, nb, one, forced)
        if missing < 0:
            break
        if again:
            return None
        t = constrained_triangles(p, t, forced).astype(np.int32)
    bound = _lock(t, nb, one, segments)[0]
    label, largest = _regions(p, t, nb, bound)
    keep = np.asarray(inside(p[t[largest]].mean(axis=1))).reshape(-1) < 0.0
    t = t[keep[label]]
    if not len(t):
        return None
    del label, bound, held
    nb = _neighbors(t, n)
    one = np.full(n, -1, dtype=np.int32)
    one[t.ravel()] = np.repeat(np.arange(len(t), dtype=np.int32), 3)
    if (one[:k] < 0).any():
        return None
    held = _lock(t, nb, one, forced)[0]
    fixed = np.zeros(n, dtype=np.bool_)
    fixed[:k] = True
    awake = ~fixed
    count = max(len(free), 1)
    h = np.ones(n) if size is None else np.asarray(size(p), dtype=np.float64)
    if size is None:
        h *= np.sqrt(np.abs(np.median(_areas(p, t))) * 4.0 / np.sqrt(3.0))
    for r in range(sweeps):
        moved = _sweep(p, t, nb, held, one, fixed, awake, h, tol, 1.0)
        if on_sweep is not None:
            on_sweep(r, p, t)
        if moved < rest * count:
            break
        if size is not None and r % 5 == 4:
            h = np.asarray(size(p), dtype=np.float64)
    along = np.zeros(n, dtype=np.bool_)
    if slides is not None:
        along[:k] = slides
    _polish(p, h, t, nb, held, one, fixed, along, goal, 30)
    used = one >= 0
    if used.all():
        return p, t
    return p[used], (np.cumsum(used) - 1).astype(np.int32)[t]


def _areas(p, t):
    a, b, c = p[t[:, 0]], p[t[:, 1]], p[t[:, 2]]
    return 0.5 * ((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]))

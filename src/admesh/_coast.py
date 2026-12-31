"""Fit a coastline to the element size (API layer, not a MATLAB port).

A coast can hold far more detail than a mesh of a given size can show: edges much
shorter than an element, channels and spits much narrower than one. If all of it
is kept, triangles next to it are almost flat. :func:`fit_coast` removes what is
smaller than the elements and keeps the rest on points of the input.

1. The coast points are triangulated (Delaunay). Each triangle is water or land.
2. A water triangle whose circumcircle is smaller than ``narrow * h`` lies in a
   channel or bay too narrow for the mesh; it becomes land. Then the same for land
   between water: thin spits and small islands become water. This is an opening
   and a closing by a disc, but its result only uses edges between input points.
3. The largest connected part of the water is kept. Its outline is thinned: the
   point that matters least goes first, until no edge is short.
"""
from __future__ import annotations

import heapq
from collections.abc import Callable

import numpy as np

SizeFn = Callable[[np.ndarray], np.ndarray]


def _split(rings: list[np.ndarray], h: SizeFn, step: float) -> tuple[np.ndarray, np.ndarray]:
    """Points on the rings no more than ``step * h`` apart, and the segments between them."""
    a, b = [], []
    for r in rings:
        d = np.roll(r, -1, axis=0) - r
        n = np.maximum(np.ceil(np.hypot(*d.T) / (step * h(r + 0.5 * d))).astype(np.int64), 1)
        k = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)
        q = np.repeat(r, n, axis=0) + (k / np.repeat(n, n))[:, None] * np.repeat(d, n, axis=0)
        a.append(q)
        b.append(np.roll(q, -1, axis=0))
    start = np.vstack(a)
    p, at = np.unique(np.vstack([start, *b]), axis=0, return_inverse=True)
    at = at.reshape(-1)
    seg = np.column_stack([at[:len(start)], at[len(start):]])
    return p, seg[seg[:, 0] != seg[:, 1]]


def _conforming(p: np.ndarray, seg: np.ndarray, rounds: int = 12):
    """Delaunay triangles that have the segments as edges; missing ones are halved."""
    from scipy.spatial import Delaunay

    for left in range(rounds, -1, -1):
        d = Delaunay(p)
        t = d.simplices.astype(np.int64)
        n = len(p)
        e = np.sort(np.vstack([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
        s = np.sort(seg, axis=1)
        gone = ~np.isin(s[:, 0] * n + s[:, 1], e[:, 0] * n + e[:, 1])
        if not gone.any() or not left:
            return p, t, d.neighbors.astype(np.int64)
        new = n + np.arange(gone.sum())
        a, b = seg[gone].T
        p = np.vstack([p, 0.5 * (p[a] + p[b])])
        seg = np.vstack([seg[~gone], np.column_stack([a, new]), np.column_stack([new, b])])


def _circumcircle(p: np.ndarray, t: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    a, b, c = p[t[:, 0]], p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]
    d = 2.0 * (b[:, 0] * c[:, 1] - b[:, 1] * c[:, 0])
    b2, c2 = (b ** 2).sum(axis=1), (c ** 2).sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        u = np.column_stack([(c[:, 1] * b2 - b[:, 1] * c2) / d, (b[:, 0] * c2 - c[:, 0] * b2) / d])
    return a + u, np.hypot(*u.T)


def _parts(neighbors: np.ndarray, on: np.ndarray) -> np.ndarray:
    """Number of the edge-connected part of each triangle in ``on``; -1 for the others."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    i, k = np.nonzero((neighbors >= 0) & on[:, None])
    j = neighbors[i, k]
    same = on[j]
    g = coo_matrix((np.ones(same.sum(), dtype=np.int8), (i[same], j[same])), shape=(len(on), len(on)))
    part = connected_components(g, directed=False)[1]
    return np.where(on, part, -1)


def _unpinch(t: np.ndarray, neighbors: np.ndarray, water: np.ndarray) -> np.ndarray:
    """Where water touches itself in one point, turn all but the largest fan at it into land."""
    water = water.copy()
    while True:
        i, k = np.nonzero(water[:, None] & ((neighbors < 0) | ~water[neighbors]))
        n = np.bincount(t[i, (k + 1) % 3], minlength=t.max() + 1)
        if n.max(initial=0) < 2:
            return water
        rows, k = np.nonzero((n[t] > 1) & water[:, None])
        fans: dict[int, list[int]] = {}
        for v, row in zip(t[rows, k].tolist(), rows.tolist()):
            fans.setdefault(v, []).append(row)
        for fan in fans.values():
            left, groups = {r for r in fan if water[r]}, []
            while left:
                todo, group = [left.pop()], []
                while todo:
                    r = todo.pop()
                    group.append(r)
                    for m in neighbors[r].tolist():
                        if m in left:
                            left.remove(m)
                            todo.append(m)
                groups.append(group)
            for g in sorted(groups, key=len)[:-1]:
                water[g] = False


def _outline(t: np.ndarray, neighbors: np.ndarray, water: np.ndarray) -> list[np.ndarray]:
    """Closed loops of point numbers around the water, which is on the left."""
    i, k = np.nonzero(water[:, None] & ((neighbors < 0) | ~water[neighbors]))
    after = dict(zip(t[i, (k + 1) % 3].tolist(), t[i, (k + 2) % 3].tolist()))
    loops = []
    while after:
        first, at = after.popitem()
        loop = [first]
        while at != first:
            loop.append(at)
            at = after.pop(at)
        loops.append(np.array(loop))
    return loops


def _area(r: np.ndarray) -> float:
    x, y = (r - r[0]).T
    return 0.5 * float(x @ np.roll(y, -1) - y @ np.roll(x, -1))


def _thin(rings: list[np.ndarray], h: SizeFn, short: float, tol: float, clear: float) -> list[np.ndarray]:
    """Drop points of the rings, least important first, without making two parts of them meet."""
    from scipy.spatial import cKDTree

    r = np.vstack(rings)
    size = h(r)
    n = len(r)
    start = np.cumsum([0] + [len(x) for x in rings])
    prev, nxt = np.arange(n) - 1, np.arange(n) + 1
    prev[start[:-1]], nxt[start[1:] - 1] = start[1:] - 1, start[:-1]
    which = np.repeat(np.arange(len(rings)), np.diff(start))
    count = np.diff(start)
    alive, stamp = np.ones(n, dtype=bool), [0] * n
    tree = cKDTree(r)
    X, Y, H = r[:, 0].tolist(), r[:, 1].tolist(), size.tolist()

    def cost(i: int) -> float:
        a, b = prev[i], nxt[i]
        ux, uy, vx, vy = X[i] - X[a], Y[i] - Y[a], X[b] - X[i], Y[b] - Y[i]
        wx, wy = X[b] - X[a], Y[b] - Y[a]
        la, lb, base = (ux * ux + uy * uy) ** 0.5, (vx * vx + vy * vy) ** 0.5, (wx * wx + wy * wy) ** 0.5
        off = abs(ux * wy - uy * wx) / base if base > 0 and ux * vx + uy * vy > 0 else min(la, lb)
        off /= H[i]
        return off if off < tol or min(la, lb) < short * H[i] else np.inf

    def blocked(i: int) -> bool:
        """Would the new edge pass another part of the coast closer than the old one did?"""
        a, b, c = r[prev[i]], r[i], r[nxt[i]]
        base = c - a
        long = float(np.hypot(*base))
        reach = clear * size[i]
        mid = 0.5 * (a + c)
        near = np.array(tree.query_ball_point(mid, 0.5 * long + max(reach, float(np.hypot(*(b - mid))))), dtype=np.int64)
        near = near[alive[near]]
        near = near[(near != i) & (near != prev[i]) & (near != nxt[i])]
        if not len(near):
            return False
        q = r[near]

        def side(u, v):
            return (v[0] - u[0]) * (q[:, 1] - u[1]) - (v[1] - u[1]) * (q[:, 0] - u[0])

        s1, s2, s3 = side(a, b), side(b, c), side(c, a)
        e = 1e-9 * size[i] ** 2  # points on a straight run of the coast are not in the way
        if (((s1 > e) & (s2 > e) & (s3 > e)) | ((s1 < -e) & (s2 < -e) & (s3 < -e))).any():
            return True
        far = near[(near != prev[prev[i]]) & (near != nxt[nxt[i]])]
        if not len(far) or long == 0:
            return False
        q = r[far]

        def gap(u, v):
            d = v - u
            w = np.clip((q - u) @ d / max(d @ d, 1e-300), 0.0, 1.0)
            return np.hypot(*(q - u - w[:, None] * d).T)

        new = gap(a, c)
        return bool(((new < reach) & (new < np.minimum(gap(a, b), gap(b, c)))).any())

    heap = [(cost(i), i, 0) for i in range(n)]
    heapq.heapify(heap)
    while heap:
        c, i, s = heapq.heappop(heap)
        if c == np.inf:
            break
        if not alive[i] or s != stamp[i] or count[which[i]] <= 3 or blocked(i):
            continue
        alive[i] = False
        count[which[i]] -= 1
        a, b = prev[i], nxt[i]
        nxt[a], prev[b] = b, a
        for j in {a, b, prev[a], nxt[b]}:
            stamp[j] += 1
            heapq.heappush(heap, (cost(j), int(j), stamp[j]))
    return [x[alive[a:b]] for x, a, b in zip(rings, start[:-1], start[1:])]


def _repair(rings: list[np.ndarray], h: SizeFn, clear: float, angle: float) -> list[np.ndarray]:
    """Drop the points that still make a gap or an edge shorter than ``clear * h`` or a sharp corner."""
    import shapely

    def defects(rings):
        r = np.vstack(rings)
        start = np.cumsum([0] + [len(x) for x in rings])
        n = len(r)
        nxt, prev = np.arange(n) + 1, np.arange(n) - 1
        nxt[start[1:] - 1], prev[start[:-1]] = start[:-1], start[1:] - 1
        size = h(r)
        seg = shapely.linestrings(np.stack([r, r[nxt]], axis=1))
        v, e = shapely.STRtree(seg).query(shapely.points(r), predicate="dwithin", distance=clear * size)
        other = (v != e) & (v != nxt[e])
        v, e = v[other], e[other]
        d = shapely.distance(shapely.points(r[v]), seg[e]) / (clear * size[v])
        # A neighbour's edge is near by nature; it counts through the angle only.
        real = (prev[v] != nxt[e]) & (nxt[v] != e)
        a, b = r[prev] - r, r[nxt] - r
        cos = (a * b).sum(axis=1) / np.maximum(np.hypot(*a.T) * np.hypot(*b.T), 1e-300)
        sharp = np.flatnonzero(cos > np.cos(np.radians(angle)))
        gone = np.maximum(1.0 - d[real], 0.0)
        bad = [(float(g), {int(i), int(j), int(nxt[j])}) for g, i, j in zip(gone, v[real], e[real])]
        long = np.hypot(*b.T) / (clear * size)
        bad += [(float(1.0 - long[i]), {int(i), int(nxt[i])}) for i in np.flatnonzero(long < 1.0)]
        bad += [(float(cos[i]), {int(i), int(prev[i]), int(nxt[i])}) for i in sharp]
        return bad, start

    def choices(who):
        """One point, or all points of the shorter way round between two of them."""
        yield from ([i] for i in who)
        who = sorted(who)
        for i in who:
            for j in who:
                k = int(np.searchsorted(start, i, side="right")) - 1
                n = len(rings[k])
                if i != j and start[k] <= j < start[k + 1]:
                    way = (j - i) % n
                    if 2 < way <= n // 2:
                        yield [int(start[k]) + (i - int(start[k]) + x) % n for x in range(1, way)]

    def drop(rings, start, gone):
        k = int(np.searchsorted(start, gone[0], side="right")) - 1
        out = list(rings)
        out[k] = np.delete(rings[k], np.array(gone) - start[k], axis=0)
        return out if len(out[k]) >= 3 else (out[:k] + out[k + 1:] if k else rings)

    def cost(new, bad):
        """Defects left, plus the area given up in elements."""
        lost = sum(abs(_area(a) - _area(b)) if len(a) != len(b) else 0.0 for a, b in zip(new, rings)) if len(new) == len(rings) else 0.0
        return sum(b[0] for b in bad) + 0.3 * lost / size ** 2

    size = float(np.median(h(rings[0])))
    bad, start = defects(rings)
    score = sum(b[0] for b in bad)
    for _ in range(10 * len(bad)):
        if not bad:
            break
        worst = sorted(bad, key=lambda b: -b[0])
        for _, who in worst[:20]:
            tries = []
            for gone in choices(who):
                new = drop(rings, start, gone)
                if new is rings:
                    continue
                g = shapely.Polygon(new[0], new[1:])
                if g.is_valid:
                    b, st = defects(new)
                    tries.append((cost(new, b), new, b, st))
            if tries:
                best = min(tries, key=lambda x: x[0])
                if best[0] < score - 1e-9:
                    _, rings, bad, start = best
                    score = sum(b[0] for b in bad)
                    break
        else:
            break
    return rings


class _Cells:
    """Triangles between the points of the rings, and which of them are water."""

    def __init__(self, rings: list[np.ndarray], h: SizeFn, step: float):
        from admesh._fast_sdf import fast_sdf

        p, seg = _split(rings, h, step)
        low, high = p.min(axis=0), p.max(axis=0)
        pad = high - low
        box = np.array([low - pad, [high[0] + pad[0], low[1] - pad[1]], high + pad, [low[0] - pad[0], high[1] + pad[1]]])
        p, t, near = _conforming(np.vstack([p, box]), seg)
        self.p = p
        a, b = p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]
        area = 0.5 * (a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0])
        turn = area < 0
        t[turn], near[turn] = t[turn][:, ::-1], near[turn][:, ::-1]
        self.t, self.near, self.area = t, near, np.abs(area)
        self.mid = p[t].mean(axis=1)
        self.size = h(self.mid)
        self.water = fast_sdf(rings)(self.mid) < 0
        self.disc = _circumcircle(p, t)[1] / self.size  # of the empty circle through the corners

    def room(self, side: np.ndarray, narrow: float) -> np.ndarray:
        """Triangles of ``side`` that a disc of ``narrow * h`` reaches, and its blunt corners."""
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components

        core = side & (self.disc >= narrow)
        part = _parts(self.near, side & ~core)
        i, k = np.nonzero((part >= 0)[:, None] & (self.near >= 0) & core[self.near])
        if not len(i):
            return core
        # Edges between a leftover piece and the core; those that share a point are one mouth.
        a, b = self.t[i, (k + 1) % 3], self.t[i, (k + 2) % 3]
        n = part.max() + 1
        ends, at = np.unique(np.concatenate([part[i] * len(self.p) + a, part[i] * len(self.p) + b]), return_inverse=True)
        at = at.reshape(-1)
        g = coo_matrix((np.ones(len(i)), (at[:len(i)], at[len(i):])), shape=(len(ends), len(ends)))
        mouth = connected_components(g, directed=False)[1][at[:len(i)]]
        first = np.unique(mouth, return_index=True)[1]
        mouths = np.bincount(part[i[first]], minlength=n)
        width = np.bincount(part[i], np.hypot(*(self.p[a] - self.p[b]).T), minlength=n)
        area = np.bincount(part[part >= 0], self.area[part >= 0], minlength=n)
        # A corner of 60 degrees has an area of 0.43 times its mouth squared; a channel has more.
        corner = (mouths == 1) & (area < 0.45 * width ** 2)
        return core | ((part >= 0) & corner[part])

    def largest(self, on: np.ndarray) -> np.ndarray:
        part = _parts(self.near, on)
        return part == np.bincount(part[on], self.area[on]).argmax() if on.any() else on


def _straits(c: _Cells, part: np.ndarray, large: np.ndarray) -> list[np.ndarray]:
    """Shortest ways through narrow water that join the large parts of ``core``."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra

    m = len(c.t)
    node = np.arange(m)
    whole = np.isin(part, large)  # a smaller part is crossed triangle by triangle
    node[whole] = m + part[whole]
    i, k = np.nonzero((c.near >= 0) & c.water[:, None])
    j = c.near[i, k]
    on = c.water[j] & (node[i] != node[j])
    i, j = i[on], j[on]
    w = np.hypot(*(c.mid[i] - c.mid[j]).T)
    # The way in or out of a part counts from its edge, not from the middle of its last triangle.
    w[whole[i] | whole[j]] *= 1e-3
    size = m + part.max() + 1
    o = np.lexsort((w, node[j], node[i]))
    key = node[i][o] * size + node[j][o]
    first = o[np.unique(key, return_index=True)[1]]
    i, j, w = i[first], j[first], w[first]
    g = coo_matrix((w, (node[i], node[j])), shape=(size, size)).tocsr()
    link = {(int(a), int(b)): (int(x), int(y)) for a, b, x, y in zip(node[i], node[j], i, j)}
    main = m + int(large[0])
    dist, back = dijkstra(g, indices=main, return_predecessors=True)
    ways, done = [], {main}
    for q in large[1:]:
        at = m + int(q)
        if not np.isfinite(dist[at]):
            continue
        way: list[int] = []
        while at not in done:
            done.add(at)
            before = int(back[at])
            x, y = link[(before, at)]
            way += [y, x]
            if before >= m and before not in done:
                ways.append(c.mid[way])
                way = []
            at = before
        if way:
            ways.append(c.mid[way])
    return ways


def _loops(c: _Cells, water: np.ndarray) -> list[np.ndarray]:
    """Rings around the largest part of the water, the outer one first."""
    water = c.largest(_unpinch(c.t, c.near, c.largest(water)))
    return sorted((c.p[x] for x in _outline(c.t, c.near, water)), key=lambda r: -abs(_area(r)))


def _open(rings: list[np.ndarray], h: SizeFn, narrow: float, keep_area: float) -> list[np.ndarray]:
    """Turn narrow water into land, but widen a strait that joins two large waters."""
    import shapely

    c = _Cells(rings, h, 0.5 * narrow)
    core = c.room(c.water, narrow)
    if not core.any():
        return []
    part = _parts(c.near, core)
    area = np.bincount(part[core], (c.area / c.size ** 2)[core])
    large = np.argsort(-area)
    large = large[area[large] >= min(keep_area, area.max())]
    ways = _straits(c, part, large) if len(large) > 1 else []
    if not ways:
        return _loops(c, core)
    kept = _unpinch(c.t, c.near, core & np.isin(part, large))
    loops = [c.p[x] for x in _outline(c.t, c.near, kept)]
    solid = shapely.union_all([shapely.Polygon(x) for x in loops if _area(x) > 0])
    holes = shapely.union_all([shapely.Polygon(x) for x in loops if _area(x) < 0])
    tubes = []
    for w in ways:
        seg = np.stack([w[:-1], w[1:]], axis=1)
        tubes += list(shapely.buffer(shapely.linestrings(seg), 1.3 * narrow * h(seg.mean(axis=1)), quad_segs=3))
    whole = shapely.union_all([shapely.difference(solid, holes), *tubes])
    whole = max(shapely.get_parts(whole), key=lambda g: g.area)
    return [np.asarray(r.coords)[:-1] for r in (whole.exterior, *whole.interiors)]


def _close(rings: list[np.ndarray], h: SizeFn, narrow: float) -> list[np.ndarray]:
    """Turn narrow land into water."""
    c = _Cells(rings, h, 0.5 * narrow)
    return _loops(c, ~c.room(~c.water, narrow))


def fit_coast(
    rings: list[np.ndarray], h: SizeFn, *,
    narrow: float = 0.32, short: float = 0.6, tol: float = 0.05, clear: float = 0.5, angle: float = 45.0,
    keep_area: float = 10.0,
) -> list[np.ndarray]:
    """Rings (outer first) without detail smaller than the element size ``h``.

    Waters larger than ``keep_area`` elements that are joined by a strait narrower
    than an element stay joined: the strait is widened to one element.
    """
    rings = [np.asarray(r, dtype=np.float64).reshape(-1, 2) for r in rings]
    # Closing a channel can leave a thin spit and removing a spit can leave a thin channel, so look twice.
    rings = _open(rings, h, narrow, keep_area)
    if rings:
        rings = _open(_close(rings, h, narrow), h, 0.9 * narrow, keep_area)
    if not rings:
        return []
    size = float(h(rings[0]).min())
    rings = rings[:1] + [r for r in rings[1:] if abs(_area(r)) > 0.5 * size ** 2]
    return _repair(_thin(rings, h, short, tol, clear), h, clear, angle)

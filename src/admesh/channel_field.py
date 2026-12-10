"""Channel-aware size field for ``triangulate(channel_refine=True)``.

API-layer helper, not a MATLAB port. The field is built from the (already
simplified) boundary rings, snapped to a lattice far finer than any mesh
feature, so noise below that lattice cannot change a field value. The medial
term comes from :mod:`admesh.medial_vdt`, whose corner pruning keeps convex
corners from reading as channels. There is no curvature term: on a polygonal
boundary the only curvature sits at vertices, and the convex ones are the
false positives that over-refine a plain convex polygon.
"""

from __future__ import annotations

from typing import Callable, Sequence

import numpy as np

# Snap lattice, as a fraction of the bounding-box diagonal.
_SNAP_FRACTION = 1e-9


def build_channel_field(
    rings: Sequence[np.ndarray],
    h_min: float,
    h_max: float,
    g: float = 0.2,
) -> Callable[[np.ndarray], np.ndarray]:
    """Return a size field ``(N, 2) -> (N,)`` in ``[h_min, h_max]``.

    Parameters
    ----------
    rings
        Outer ring first, then hole rings, as ``(M, 2)`` arrays.
    h_min, h_max
        Size bounds. Wide regions get ``h_max``; narrow channels down to
        ``h_min``.
    g
        Gradient limit applied to the final field.
    """
    from admesh.loaders import _domain_from_polygon
    from admesh.medial_vdt import vdt_size_field
    from admesh.size_field import limit_gradient

    rs = [np.asarray(r, dtype=np.float64).reshape(-1, 2) for r in rings]
    allp = np.vstack(rs)
    diag = float(np.hypot(*(allp.max(axis=0) - allp.min(axis=0))))
    # A power of two, so that snapped values are exact and do not inherit the
    # noise in ``diag``.
    lattice = float(2.0 ** np.floor(np.log2(_SNAP_FRACTION * diag)))
    snapped = [np.round(r / lattice) * lattice for r in rs]
    dom = _domain_from_polygon(snapped)
    # Grid spacing h_min / 2 so a channel as narrow as a few h_min is still
    # resolved; ``triangulate`` already guards the cell count with this spacing.
    field = vdt_size_field(dom, 0.5 * float(h_min), hmin=float(h_min), hmax=float(h_max), R=2.0)
    limited = limit_gradient(field, tuple(dom.bbox), g=g)
    # Smallest size inside the domain; the mesher needs it as the lattice
    # spacing h0 (the gradient limit never lowers the minimum).
    limited.h_floor = float(max(getattr(field, "h_floor", h_min), h_min))  # type: ignore[attr-defined]
    return limited

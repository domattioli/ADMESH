"""Skew quality and scaled Jacobian of triangle meshes, for reports and comparisons.

Not a MATLAB port. ADMESH itself works with :func:`admesh.mesh_quality`, twice the
inradius over the circumradius. Other mesh tools report the two measures here.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

__all__ = ["QualityMeasures", "quality_measures"]

THRESHOLD = 0.3
# A corner whose sine is at most this counts as 0 or 180 degrees. Without a limit,
# rounding decides whether three nodes on a line make a broken triangle.
_STRAIGHT = 1e-6


@dataclass(frozen=True, eq=False)
class QualityMeasures:
    """Skew quality and scaled Jacobian of each triangle, from :func:`quality_measures`.

    ``print`` shows the number of triangles and of broken ones, and the minimum,
    median, mean and the share below 0.3 of both measures.

    Attributes
    ----------
    skew : ndarray
        ``(M,)`` skew quality, 1 for an equilateral triangle.
    scaled_jacobian : ndarray
        ``(M,)`` scaled Jacobian, 1 for an equilateral triangle.
    broken : ndarray
        ``(M,)`` booleans. A broken triangle has 0 in both measures.
    """

    skew: np.ndarray
    scaled_jacobian: np.ndarray
    broken: np.ndarray

    def summary(self) -> dict[str, int | dict[str, float] | None]:
        """The printed numbers. A mesh without triangles has ``None`` for both measures."""
        out: dict[str, int | dict[str, float] | None] = {
            "elements": len(self.broken),
            "broken": int(self.broken.sum()),
        }
        for name, q in (("skew quality", self.skew), ("scaled Jacobian", self.scaled_jacobian)):
            out[name] = {
                "minimum": float(q.min()),
                "median": float(np.median(q)),
                "mean": float(q.mean()),
                "percent below 0.3": float(100.0 * (q < THRESHOLD).mean()),
            } if len(q) else None
        return out

    def __str__(self) -> str:
        numbers = self.summary()
        lines = [f"{numbers.pop('elements')} elements, {numbers.pop('broken')} broken"]
        for name, q in numbers.items():
            text = "no elements"
            if isinstance(q, dict):
                text = (
                    f"minimum {q['minimum']:.3f}, median {q['median']:.3f}, mean {q['mean']:.3f}, "
                    f"below 0.3: {q['percent below 0.3']:.1f} %"
                )
            lines.append(f"{name + ':':<16} {text}")
        return "\n".join(lines)


def quality_measures(nodes: np.ndarray, elements: np.ndarray) -> QualityMeasures:
    """Return the skew quality and the scaled Jacobian of each triangle.

    Both use only the corner angles, and both are 1 for an equilateral triangle
    and 0 for the worst:

    - skew quality: ``1 - max((largest - 60) / 120, (60 - smallest) / 60)`` with the
      angles in degrees. It is 1 minus the equiangle skewness.
    - scaled Jacobian: ``2 / sqrt(3)`` times the smallest sine of a corner, as in the
      Verdict library, which VTK and ParaView use.

    For a triangle both follow from its smallest angle alone, so they rank triangles
    in the same order on different scales: 0.3 is 18 degrees in the first and 15.1
    degrees in the second.

    Neither is :func:`admesh.mesh_quality`, the measure in ``Mesh.quality`` and in
    ``quality_gate``. Compare meshes by numbers of the same name only.

    A triangle is broken, and has 0 in both, if three nodes lie on a line, if two
    are the same point, if a coordinate is not finite, or if it turns the other way
    than most triangles. Such a triangle lies folded over the others, or the file
    only lists its nodes in the other order. A mesh that is clockwise throughout is
    not broken.

    Parameters
    ----------
    nodes : ndarray
        ``(N, 2)`` node coordinates.
    elements : ndarray
        ``(M, 3)`` node ids of the triangles, 0-based.

    Returns
    -------
    QualityMeasures
        The values of each triangle. ``print`` it for the summary.

    Raises
    ------
    ValueError
        If the arrays do not have these shapes, if the ids are not integers, or
        if a triangle names a node that does not exist.

    Examples
    --------
    >>> import admesh
    >>> print(admesh.quality_measures([(0, 0), (1, 0), (0, 1)], [(0, 1, 2)]))
    1 elements, 0 broken
    skew quality:    minimum 0.750, median 0.750, mean 0.750, below 0.3: 0.0 %
    scaled Jacobian: minimum 0.816, median 0.816, mean 0.816, below 0.3: 0.0 %
    """
    points = np.asarray(nodes, dtype=np.float64)
    ids = np.asarray(elements)
    if ids.size == 0:
        ids = np.empty((0, 3), dtype=np.int64)
    if points.ndim != 2 or points.shape[1] != 2:
        raise ValueError(f"quality_measures: nodes must have shape (N, 2), got {points.shape}")
    if ids.ndim != 2 or ids.shape[1] != 3:
        raise ValueError(f"quality_measures: elements must have shape (M, 3), got {ids.shape}")
    if ids.dtype.kind not in "iu":
        raise ValueError(f"quality_measures: elements must be integers, got {ids.dtype}")
    if ids.size and not 0 <= ids.min() <= ids.max() < len(points):
        raise ValueError(f"quality_measures: elements must name nodes from 0 to {len(points) - 1}")

    corners = points[ids]
    with np.errstate(all="ignore"):  # a broken triangle gives NaN, and 0 below
        side = np.roll(corners, -1, axis=1) - corners
        side /= np.hypot(side[..., 0], side[..., 1])[..., None]
        ahead, back = side, -np.roll(side, 1, axis=1)
        sine = ahead[..., 0] * back[..., 1] - ahead[..., 1] * back[..., 0]
        cosine = (ahead * back).sum(axis=2)
        left, right = (sine > _STRAIGHT).all(axis=1), (sine < -_STRAIGHT).all(axis=1)
        sound = right if right.sum() > left.sum() else left
        angle = np.degrees(np.arctan2(np.abs(sine), cosine))
        skew = 1.0 - np.maximum((angle.max(axis=1) - 60.0) / 120.0, (60.0 - angle.min(axis=1)) / 60.0)
        jacobian = np.abs(sine).min(axis=1) * 2.0 / np.sqrt(3.0)
    return QualityMeasures(
        skew=np.where(sound, np.clip(skew, 0.0, 1.0), 0.0),
        scaled_jacobian=np.where(sound, np.clip(jacobian, 0.0, 1.0), 0.0),
        broken=~sound,
    )

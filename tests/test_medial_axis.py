"""Medial-axis distance field — clean-room P1 port.

Analytic references:

- ``unit_disk``: medial axis = {origin}; medial_distance(p) = |p| = r.
- ``annulus(inner=0.4, outer=1.0)``: medial axis = circle at
  r = 0.7; medial_distance(p) = |r - 0.7|.
"""

from __future__ import annotations

import numpy as np
import pytest
from scipy import ndimage

from admesh import Domain, domains, triangulate
from admesh._stages.distance import eval_sdf_grid
from admesh.medial_axis import (
    apply_medial_axis,
    medial_axis_mask,
    medial_distance_fmm,
)


def test_medial_distance_unit_disk() -> None:
    """On the unit disk, medial distance ≈ r (distance to origin)."""
    dom = domains.UNIT_DISK
    delta = 0.02
    X, Y, med = medial_distance_fmm(dom.fd, dom.bbox, delta)
    r = np.hypot(X, Y)

    # Away from the boundary and origin, compare to analytic.
    mask = (r > 0.2) & (r < 0.8) & np.isfinite(med)
    err = np.abs(med[mask] - r[mask])
    assert err.max() < 2.5 * delta, f"err max {err.max():.3e} > 2.5·delta"


def test_medial_distance_annulus() -> None:
    """On annulus(0.4, 1.0), medial distance ≈ |r - 0.7|."""
    dom = domains.ANNULUS
    delta = 0.02
    X, Y, med = medial_distance_fmm(dom.fd, dom.bbox, delta)
    r = np.hypot(X, Y)
    analytic = np.abs(r - 0.7)

    # Interior annular ring, staying away from both boundaries.
    mask = (r > 0.5) & (r < 0.9) & np.isfinite(med)
    err = np.abs(med[mask] - analytic[mask])
    assert err.max() < 3.0 * delta, f"err max {err.max():.3e} > 3·delta"


def test_medial_distance_outside_is_nan() -> None:
    """Cells outside the domain are NaN."""
    dom = domains.UNIT_DISK
    delta = 0.05
    X, Y, med = medial_distance_fmm(dom.fd, dom.bbox, delta)
    r = np.hypot(X, Y)
    outside = r > 1.1
    assert np.isnan(med[outside]).all()


def test_medial_distance_annulus_medial_ring_has_zero_dist() -> None:
    """Cells near r=0.7 should have near-zero medial distance."""
    dom = domains.ANNULUS
    delta = 0.01
    X, Y, med = medial_distance_fmm(dom.fd, dom.bbox, delta)
    r = np.hypot(X, Y)
    near_medial = (r > 0.69) & (r < 0.71) & np.isfinite(med)
    assert near_medial.any()
    assert med[near_medial].max() < 5.0 * delta


def test_disk_without_a_medial_axis_is_not_refined() -> None:
    """Thinning leaves no axis on a disk, and ``bwdist`` of nothing is ``Inf``.

    ``MedialAxisFunction.m`` line 85 then gives ``h = hmax``. A unit disk is
    wide everywhere, so the medial term must not change its mesh.
    """
    X, Y, D = eval_sdf_grid(domains.UNIT_DISK.fd, domains.UNIT_DISK.bbox, 0.05)
    assert not medial_axis_mask(D, 0.05).any()
    h = apply_medial_axis(
        np.full_like(D, 0.2), D, 0.05, R=2.0, hmax=0.2, hmin=0.025
    )
    np.testing.assert_array_equal(h, 0.2)

    disk = Domain(sdf=domains.UNIT_DISK.fd, bbox=domains.UNIT_DISK.bbox)
    kwargs = {"h_max": 0.25, "h_min": 0.05, "seed": 0, "quality_gate": (0.0, 0.0)}
    plain = triangulate(disk, **kwargs)
    medial = triangulate(disk, medial_method="grid", **kwargs)
    np.testing.assert_array_equal(medial.nodes, plain.nodes)
    np.testing.assert_array_equal(medial.elements, plain.elements)


@pytest.mark.parametrize("dom", [domains.UNIT_SQUARE, domains.L_SHAPE, domains.ANNULUS])
def test_size_follows_the_matlab_formula_where_an_axis_exists(dom) -> None:
    """``MedialAxisFunction.m`` lines 85-95, written out."""
    delta, R, hmax, hmin = 0.025, 2.0, 0.2, 0.02
    _, _, D = eval_sdf_grid(dom.fd, dom.bbox, delta)
    axis = medial_axis_mask(D, delta)
    assert axis.any()
    mad = ndimage.distance_transform_edt(~axis) * delta
    expected = np.minimum(np.clip((np.abs(D) + mad) / R, hmin, hmax), hmax)
    h = apply_medial_axis(np.full_like(D, hmax), D, delta, R=R, hmax=hmax, hmin=hmin)
    np.testing.assert_array_equal(h, expected)

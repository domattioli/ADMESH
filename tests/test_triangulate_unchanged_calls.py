"""Calls that ask for no size below ``h_max`` mesh with ``h0 = h_max``.

The lattice spacing follows the size field only when a user field goes below
``h_max``. Each call here is compared bit for bit with the same pipeline run
by hand at the spacing it had before that rule, so nothing platform dependent
is stored.

One case differs: ``channel_refine`` with a free boundary used ``h_max / 8`` and
now uses the smallest size in its field. ``test_channel_refine.py`` checks that
spacing against the field.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from scipy.spatial import cKDTree

import admesh
from admesh import api
from admesh._stages.domains import Domain as PortDomain
from admesh._stages.mesh_size import build_h
from admesh._stages.routine import triangulate as solve
from admesh.boundary_relax import relax_rings
from admesh.channel_field import build_channel_field
from admesh.loaders import _domain_from_polygon
from admesh.size_field import limit_gradient

WNAT = Path(__file__).resolve().parents[1] / "web" / "examples" / "wnat.json"
H = 0.2
DOMAINS = {
    "l_shape": [np.array([[0, 0], [2, 0], [2, 1], [1, 1], [1, 2], [0, 2]], dtype=float)],
    "hole": [
        np.array([[0, 0], [2, 0.2], [2.2, 1.5], [0.3, 1.8]], dtype=float),
        np.array([[0.8, 0.7], [1.3, 0.8], [1.0, 1.2]], dtype=float),
    ],
}


def _uniform(value):
    return lambda p: np.full(len(np.atleast_2d(p)), value)


def _by_hand(domain, h0, fh, boundary):
    """The pipeline of ``triangulate`` for a given spacing and size field."""
    rings = [np.asarray(r, dtype=float) for r in (domain.pts, *domain.holes)]
    assert domain.pfix is None
    if boundary == "free":
        pfix = api._seed_boundary_1d(rings[0], fh, h0)
    else:
        verts = np.vstack(rings)
        relaxed = np.vstack(relax_rings(rings, fh, h0, pinned_points=verts))
        size = np.full(len(relaxed), h0) if fh is None else np.maximum(fh(relaxed), 0.1 * h0)
        pfix = np.vstack([verts, relaxed[cKDTree(verts).query(relaxed)[0] > 0.5 * size]])
    port = PortDomain(name="by-hand", fd=domain.sdf, bbox=domain.bbox, fixed_points=pfix)
    p, t = solve(port, h0=h0, fh=fh, seed=0)
    if boundary == "fixed":
        p, t = api._fixed_boundary_postpass(p, t, pfix, domain.sdf, fh, h0, h0, rings=rings)
    return p, t


def _medial(domain):
    fn, floor = api._medial_contribution("grid", domain.sdf, domain.bbox, h_max=H, h_min=H / 100)
    return min(H, max(floor, H / 100)), lambda p: np.minimum(H, fn(p))


def _channel(domain, boundary):
    if boundary == "fixed":
        fh = build_channel_field([domain.pts, *domain.holes], H / 8, H, g=0.2)
        return fh.h_floor, fh
    port = PortDomain(name="channel", fd=domain.sdf, bbox=domain.bbox, fixed_points=np.empty((0, 2)))
    fh = build_h(port, base=H, medial_scale=0.3, curvature_scale=0.5, hmin=H / 8, hmax=H)
    fh = limit_gradient(fh, domain.bbox, g=0.2)
    rings = [np.asarray(r, dtype=float) for r in (domain.pts, *domain.holes)]
    _, h0 = api._smallest_size(fh, domain.sdf, domain.bbox, rings, sum(map(len, rings)), H, None)
    return h0, lambda p: np.maximum(fh(p), h0)


CALLS = {
    "h_max": ({"h_max": H}, lambda d, b: (H, _uniform(H))),
    "h_min and h_max": ({"h_min": H / 5, "h_max": H}, lambda d, b: (H, _uniform(H))),
    "no sizes": ({}, lambda d, b: (api._bbox_diag(d.bbox) / 20.0, None)),
    "field equal to h_max": ({"h_max": H, "size_field": _uniform(H)}, lambda d, b: (H, _uniform(H))),
    "field above h_max": ({"h_max": H, "size_field": _uniform(2 * H)}, lambda d, b: (H, _uniform(2 * H))),
    "medial and h_max": ({"h_max": H, "medial_method": "grid"}, lambda d, b: _medial(d)),
    "channel_refine": ({"h_max": H, "channel_refine": True}, _channel),
}


@pytest.mark.parametrize("boundary", ["fixed", "free"])
@pytest.mark.parametrize("rings", DOMAINS.values(), ids=DOMAINS.keys())
@pytest.mark.parametrize("call", CALLS.values(), ids=CALLS.keys())
def test_mesh_is_the_one_made_at_the_old_spacing(call, rings, boundary):
    kwargs, old = call
    domain = _domain_from_polygon(rings)
    h0, fh = old(domain, boundary)
    nodes, elements = _by_hand(domain, h0, fh, boundary)
    m = admesh.triangulate(domain, boundary=boundary, seed=0, solver="classic", quality_gate=(0.0, 0.0), **kwargs)
    np.testing.assert_array_equal(m.nodes, nodes)
    np.testing.assert_array_equal(m.elements, elements)


@pytest.mark.slow
@pytest.mark.filterwarnings("ignore:.*input boundary has edges down to")
def test_wnat_channel_refine_is_the_mesh_made_at_the_old_spacing():
    domain = admesh.load_domain_from_json(WNAT)
    h = 2.0
    fh = build_channel_field([domain.pts, *domain.holes], h / 8, h, g=0.2)
    nodes, elements = _by_hand(domain, fh.h_floor, fh, "fixed")
    m = admesh.triangulate(domain, h_max=h, channel_refine=True, seed=0, solver="classic", quality_gate=(0.0, 0.0))
    np.testing.assert_array_equal(m.nodes, nodes)
    np.testing.assert_array_equal(m.elements, elements)

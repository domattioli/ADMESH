"""Fit a raw coastline to the element size: ``triangulate(simplify="auto")``."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import shapely

import admesh
from admesh._coast import fit_coast
from admesh.api import _polygon_from_rings
from admesh.loaders import load_domain_from_fort14, load_domain_from_json

ROOT = Path(__file__).parents[1]
COASTS = ["wnat_test", "great_lakes_boundary", "wnat_onur_boundary", "enpac_boundary"]


def coast(name):
    if name == "wnat_test":
        d = load_domain_from_fort14(str(ROOT / "tests/fixtures/fort14/adcirc_examples/wnat_test.14"))
    else:
        d = load_domain_from_json(str(ROOT / f"benchmarks/data/{name}.json"))
    return [np.asarray(r, float) for r in (d.pts, *d.holes)]


def even(h):
    return lambda q: np.full(len(q), h)


def poly(rings):
    return shapely.Polygon(rings[0], rings[1:])


def wiggle(x0, x1, y, n, up):
    x = np.linspace(x0, x1, n)
    return np.column_stack([x, y + up * np.abs(np.sin(40 * x)) * 0.02])


@pytest.mark.parametrize("k", [40, 80])
@pytest.mark.parametrize("name", COASTS)
def test_raw_coast_passes_the_default_quality_limits(name, k):
    rings = coast(name)
    h = float(max(np.ptp(rings[0], axis=0)) / k)
    mesh = admesh.triangulate(admesh.Domain.from_polygon(rings), h_max=h, simplify="auto", seed=0)
    assert mesh.quality.min() >= 0.35
    parts = shapely.get_parts(shapely.union_all(shapely.polygons(mesh.nodes[mesh.elements])))
    assert len(parts) == 1
    water = shapely.make_valid(_polygon_from_rings(rings))
    assert abs(parts[0].area / water.area - 1) < 0.15


def test_every_lake_is_kept():
    rings = coast("great_lakes_boundary")
    h = float(max(np.ptp(rings[0], axis=0)) / 80)
    g = poly(fit_coast(rings, even(h)))
    lakes = {"Superior": (-88, 47.6), "Michigan": (-87, 43.5), "Huron": (-82.5, 44.8), "Erie": (-81, 42.2),
             "Ontario": (-77.8, 43.6)}
    assert [n for n, xy in lakes.items() if not g.contains(shapely.Point(xy))] == []


def test_narrow_channel_and_spit_go_but_the_strait_between_two_waters_stays():
    # Two basins joined by a strait of 0.02, with a blind channel of 0.02 at the top of the left one.
    a, b = shapely.box(0, 0, 1, 1), shapely.box(1.3, 0, 2.3, 1)
    g = shapely.union_all([a, b, shapely.box(0.9, 0.5, 1.4, 0.52), shapely.box(0.4, 0.9, 0.42, 1.4)])
    out = poly(fit_coast([np.asarray(g.exterior.coords)[:-1]], even(0.1)))
    assert out.contains(shapely.Point(0.5, 0.5)) and out.contains(shapely.Point(1.8, 0.5))
    assert out.contains(shapely.Point(1.15, 0.51))
    assert not out.contains(shapely.Point(0.41, 1.2))
    assert out.bounds[3] < 1.05


def test_small_island_goes_and_large_island_stays():
    square = np.array([(0, 0), (1, 0), (1, 1), (0, 1)], float)
    small = 0.5 + 0.01 * np.array([(0, 0), (0, 1), (1, 1), (1, 0)], float)
    large = 0.1 + 0.3 * np.array([(0, 0), (0, 1), (1, 1), (1, 0)], float)
    out = fit_coast([square, small, large], even(0.1))
    assert len(out) == 2
    assert poly(out).contains(shapely.Point(0.505, 0.505))
    assert not poly(out).contains(shapely.Point(0.25, 0.25))


def test_coarse_outline_is_left_alone():
    ring = np.array([(0, 0), (2, 0), (2, 1), (1, 1.5), (0, 1)], float)
    out = fit_coast([ring], even(0.1))
    assert poly(out).symmetric_difference(poly([ring])).area < 1e-9


def test_detail_follows_a_size_that_varies():
    # Same wiggles on both sides; only the side with small elements keeps them.
    low = wiggle(0, 2, 0.0, 400, -1)
    ring = np.vstack([low, [(2, 1), (0, 1)]])
    out = np.vstack(fit_coast([ring], lambda q: np.where(q[:, 0] < 1, 0.02, 0.2)))
    bottom = out[out[:, 1] < 0.5]
    assert (bottom[:, 0] < 1).sum() > 4 * (bottom[:, 0] > 1).sum()


@pytest.mark.parametrize("move", [(0.0, 0.0), (5e5, 4e6)])
def test_points_lie_on_the_input_coast_except_in_a_widened_strait(move):
    rings = [r * 1e4 + move for r in coast("wnat_test")]
    h = float(max(np.ptp(rings[0], axis=0)) / 80)
    out = np.vstack(fit_coast(rings, even(h)))
    line = shapely.union_all([shapely.linearrings(r) for r in rings])
    off = shapely.distance(shapely.points(out), line) / h
    assert (off < 1e-6).mean() > 0.95
    assert off.max() < 0.6


def test_wrong_values_and_lines_are_refused():
    d = admesh.Domain.from_polygon([(0, 0), (1, 0), (1, 1), (0, 1)])
    with pytest.raises(ValueError, match="'auto'"):
        admesh.triangulate(d, h_max=0.2, simplify="much")
    d = admesh.Domain.from_polygon([(0, 0), (1, 0), (1, 1), (0, 1)], constraints=[[(0.2, 0.5), (0.8, 0.5)]])
    with pytest.raises(ValueError, match="constraints"):
        admesh.triangulate(d, h_max=0.2, simplify="auto")


def test_thinning_keeps_the_order_of_importance_and_the_gaps():
    """A wavy strip: the points between the crests go, and the two banks do not meet."""
    x = np.linspace(0, 10, 401)
    low, high = 0.02 * np.sin(8 * x), 0.8 + 0.02 * np.sin(8 * x)
    ring = np.vstack([np.column_stack([x, low]), np.column_stack([x, high])[::-1]])
    from admesh._coast import _thin

    out, = _thin([ring], lambda p: np.full(len(p), 0.5), 0.6, 0.05, 0.5)
    assert 30 < len(out) < 80
    assert set(map(tuple, out)) <= set(map(tuple, ring))
    edge = np.hypot(*(np.roll(out, -1, axis=0) - out).T)
    assert np.median(edge) > 0.25
    shape = shapely.Polygon(out)
    assert shape.is_valid and abs(shape.area - 8.0) < 0.3


@pytest.mark.parametrize("k", [40, 160])
@pytest.mark.parametrize("name", COASTS)
def test_a_raw_coast_is_fitted_without_being_asked(name, k):
    """At 40 the short edges tell; wnat_test at 160 only shows in the finished mesh."""
    domain = admesh.Domain.from_polygon(coast(name))
    h = float(max(np.ptp(domain.pts, axis=0)) / k)
    with pytest.warns(UserWarning, match="more detail than the elements can follow.*simplify=False"):
        mesh = admesh.triangulate(domain, h_max=h, seed=0)
    assert mesh.equals(admesh.triangulate(domain, h_max=h, seed=0, simplify="auto"))


def test_no_fitting_when_the_outline_must_stay():
    domain = admesh.Domain.from_polygon(coast("wnat_test"))
    h = float(max(np.ptp(domain.pts, axis=0)) / 40)
    call = dict(h_max=h, seed=0, quality_gate=None)
    all_kept = {tuple(x) for x in admesh.triangulate(domain, simplify=False, **call).nodes.tolist()}
    assert {tuple(x) for x in domain.pts.tolist()} <= all_kept
    with pytest.raises(ValueError, match="min_q"):
        admesh.triangulate(domain, h_max=h, seed=0, simplify=False)


def test_the_first_error_stands_when_fitting_does_not_help():
    strip = [(0, 0), (3, 0), (3, 0.1), (0, 0.02)]
    with pytest.raises(ValueError, match="min_q"):
        admesh.triangulate(admesh.Domain.from_polygon(strip), h_max=0.2, seed=0)

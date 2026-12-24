"""``boundary="free"`` says so when triangles reach across a gap or miss part of the domain."""

from __future__ import annotations

import warnings

import numpy as np
import pytest

import admesh
from admesh import Domain

GAP = "reach across a gap"
SHARE = "covers only"


def messages(domain: Domain, **kwargs) -> list[str]:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        admesh.triangulate(domain, quality_gate=None, **kwargs)
    return [str(w.message) for w in caught]


def slit(width: float) -> list[tuple[float, float]]:
    """Two basins side by side, joined below a thin wall of land."""
    return [(0, 0), (2, 0), (2, 1), (1 + width, 1), (1 + width, 0.3), (1, 0.3), (1, 1), (0, 1)]


@pytest.mark.parametrize("width, h_max", [(0.002, 0.08), (0.002, 0.3), (0.01, 0.16), (0.01, 0.6), (0.05, 0.3)])
def test_triangles_across_a_thin_wall_warn(width: float, h_max: float) -> None:
    domain = Domain.from_polygon(slit(width))
    (message,) = messages(domain, h_max=h_max, boundary="free")
    assert GAP in message and "boundary='fixed'" in message
    x = float(message.split("x=")[1].split(",")[0])
    assert abs(x - 1.0) < h_max  # the place it names is at the wall

    assert not any(GAP in m for m in messages(domain, h_max=h_max, boundary="fixed"))


def test_a_domain_without_an_outline_is_checked_too() -> None:
    sdf = Domain.from_polygon(slit(0.01)).sdf
    found = messages(Domain(sdf=sdf, bbox=(0, 0, 2, 1)), h_max=0.16, boundary="free")
    assert any(GAP in m for m in found)


def test_the_place_is_given_in_the_coordinates_of_the_domain() -> None:
    far = np.array(slit(0.01)) * 1000.0 + [500_000.0, 4_000_000.0]
    (message,) = messages(Domain.from_polygon(far), h_max=160.0, boundary="free")
    assert 500_800 < float(message.split("x=")[1].split(",")[0]) < 501_200
    assert 4_000_000 < float(message.split(" y=")[1].split(". ")[0]) < 4_001_000


@pytest.mark.parametrize("h_max", [0.06, 0.12, 0.25])
@pytest.mark.parametrize("shape", ["disk", "ring", "L", "wide channel"])
def test_ordinary_domains_stay_silent(shape: str, h_max: float) -> None:
    """Corners are cut and curves are chords in every free mesh. That is no gap."""
    a = np.linspace(0, 2 * np.pi, 80, endpoint=False)
    circle = np.column_stack([np.cos(a), np.sin(a)])
    rings = {
        "disk": [circle],
        "ring": [circle, 0.4 * circle],
        "L": [(0, 0), (2, 0), (2, 1), (1, 1), (1, 2), (0, 2)],
        "wide channel": slit(0.4),
    }[shape]
    assert messages(Domain.from_polygon(rings), h_max=h_max, boundary="free") == []


@pytest.mark.parametrize(
    "outline, h_max, share",
    [([(0, 0), (1, 0), (1, 1), (0, 1)], 1.0, 50), ([(0, 0), (10, 0), (10, 0.1), (0, 0.1)], 1.5, 44)],
)
def test_a_mesh_of_part_of_the_domain_warns(outline, h_max: float, share: int) -> None:
    found = messages(Domain.from_polygon(outline), h_max=h_max, boundary="free")
    (message,) = [m for m in found if SHARE in m]
    assert abs(float(message.split("covers only ")[1].split(" %")[0]) - share) <= 1

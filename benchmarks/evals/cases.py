"""The fixed cases of the evals. Add cases; do not change one, or its history stops being comparable."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import numpy as np

REPO = Path(__file__).resolve().parents[2]


class Case(NamedTuple):
    rings: list[np.ndarray]
    h: float  # largest element size
    size: Callable[[np.ndarray], np.ndarray] | None = None  # None: h everywhere
    h_min: float | None = None
    lines: tuple[np.ndarray, ...] = ()
    raw: bool = False  # the coast has more detail than the elements can show


def _file(name: str) -> list[np.ndarray]:
    from admesh.loaders import load_domain_from_fort14, load_domain_from_json

    if name == "wnat_test":
        d = load_domain_from_fort14(str(REPO / "tests/fixtures/fort14/adcirc_examples/wnat_test.14"))
    else:
        d = load_domain_from_json(str(REPO / f"benchmarks/data/{name}.json"))
    return [np.asarray(r, dtype=float) for r in (d.pts, *d.holes)]


def _raw(name: str, k: int) -> Case:
    rings = _file(name)
    return Case(rings, float(max(np.ptp(rings[0], axis=0)) / k), raw=True)


def _graded() -> Case:
    """A bay with an island; elements grow from 0.02 at the island to 0.12."""
    a = np.linspace(0.0, 2.0 * np.pi, 41)[:-1]
    island = np.column_stack([1.2 + 0.2 * np.cos(-a), 0.7 + 0.12 * np.sin(-a)])
    ring = np.array([(0, 0), (3, 0), (3, 2), (1.6, 2), (1.5, 1.5), (1.3, 1.5), (1.2, 2), (0, 2)], float)

    def size(q: np.ndarray) -> np.ndarray:
        return np.clip(0.02 + 0.15 * (np.hypot(q[:, 0] - 1.2, q[:, 1] - 0.7) - 0.2), 0.02, 0.12)

    return Case([ring, island], 0.12, size, 0.02)


def _river() -> Case:
    """A winding channel that joins the shore, and a levee that crosses the domain in the middle."""
    ring = np.array([(0, 0), (4, 0), (4, 2), (0, 2)], float)
    x = np.linspace(0.0, 3.2, 81)
    channel = np.column_stack([x, 1.3 + 0.25 * np.sin(4.0 * x)])
    levee = np.array([(0.6, 0.4), (3.5, 0.6)])
    return Case([ring], 0.06, lines=(channel, levee))


CASES: dict[str, Callable[[], Case]] = {
    **{f"{n}-{k}": (lambda n=n, k=k: _raw(n, k))
       for n in ("wnat_test", "great_lakes_boundary", "wnat_onur_boundary", "enpac_boundary") for k in (40, 80)},
    "baranja-6k": lambda: Case(_file("baranja_hill_boundary"), 18.6),
    "baranja-100k": lambda: Case(_file("baranja_hill_boundary"), 4.2),
    "notch-7k": lambda: Case(_file("notch_seamount_domain"), 0.0275),
    "graded-bay": _graded,
    "river-lines": _river,
}
FULL: dict[str, Callable[[], Case]] = {
    "baranja-1m": lambda: Case(_file("baranja_hill_boundary"), 1.32),
    "wnat_test-160": lambda: _raw("wnat_test", 160),
    "great_lakes_boundary-160": lambda: _raw("great_lakes_boundary", 160),
    "wnat_onur_boundary-160": lambda: _raw("wnat_onur_boundary", 160),
    "enpac_boundary-160": lambda: _raw("enpac_boundary", 160),
}

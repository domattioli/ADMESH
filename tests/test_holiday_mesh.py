"""The holiday card of ``scripts/holiday_mesh.py`` is one valid mesh with smooth sizes."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

import admesh

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "holiday_mesh.py"
spec = importlib.util.spec_from_file_location("holiday_mesh", SCRIPT)
card = importlib.util.module_from_spec(spec)
spec.loader.exec_module(card)


@pytest.fixture(scope="module")
def built():
    return card.build()


def _areas(mesh) -> np.ndarray:
    a, b, c = (mesh.nodes[mesh.elements[:, k]] for k in range(3))
    return 0.5 * np.cross(np.column_stack([b - a, np.zeros(len(a))]), np.column_stack([c - a, np.zeros(len(a))]))[:, 2]


def test_no_element_is_inverted_or_thin(built) -> None:
    mesh = built[0]
    assert _areas(mesh).min() > 0.0
    assert mesh.quality.min() > 0.3 and mesh.quality.mean() > 0.9


def test_the_parts_join_to_one_mesh_that_covers_each_shape(built) -> None:
    mesh, owner, shapes, areas = built
    islands = [s for s in shapes if s.get("island")]
    codes = [int(b.bc_type) for b in mesh.boundaries]
    assert codes == [0] + [1] * len(islands)  # one coast, and every ornament and snowflake a hole
    assert len(islands) == 20
    covered = np.bincount(owner, weights=_areas(mesh), minlength=len(shapes))
    for shape, area, got in zip(shapes, areas, covered):
        assert got == pytest.approx(0.0 if shape.get("island") else area.area, rel=0.06), shape["name"]


def test_sizes_grow_smoothly_from_the_letters_to_the_sky(built) -> None:
    mesh = built[0]
    size = np.sqrt(_areas(mesh))
    assert size.max() > 7.0 * size.min()
    sides = np.sort(np.concatenate([mesh.elements[:, k] for k in ([0, 1], [1, 2], [2, 0])]), axis=1)
    order = np.lexsort(sides.T)
    pairs = np.flatnonzero((sides[order][1:] == sides[order][:-1]).all(axis=1))
    a, b = (size[order[pairs + k] % len(size)] for k in (0, 1))
    ratio = np.maximum(a / b, b / a)
    assert ratio.max() < 2.0 and np.quantile(ratio, 0.99) < 1.5


def test_the_file_can_be_read_back(built, tmp_path) -> None:
    built[0].to_fort14(tmp_path / "card.14")
    again = admesh.read_fort14(tmp_path / "card.14")
    np.testing.assert_array_equal(again.elements, built[0].elements)
    assert len(again.boundaries) == len(built[0].boundaries)


def test_another_drawing_needs_no_change_of_the_script(tmp_path) -> None:
    square, hole = [[0, 0], [6, 0], [6, 4], [0, 4]], [[2, 1.5], [3, 1.5], [3, 2.5], [2, 2.5]]
    shapes = [{"name": "sheet", "color": "#ffffff", "rings": [square]},
              {"name": "hole", "color": "#000000", "island": True, "rings": [hole]}]
    (tmp_path / "other.json").write_text(json.dumps({"shapes": shapes}), encoding="utf-8")
    mesh = card.build(tmp_path / "other.json")[0]
    assert [int(b.bc_type) for b in mesh.boundaries] == [0, 1]
    assert _areas(mesh).sum() == pytest.approx(23.0)

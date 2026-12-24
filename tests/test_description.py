"""Domain descriptions: the strict format, the compiler and the provider seam (#241)."""

from __future__ import annotations

import copy
import io
import json
import math
import random
import re
from collections import Counter
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import Polygon

import admesh
from admesh import BoundaryType, description
from admesh.description import (
    DescriptionError,
    compile_description,
    description_from_text,
    mesh_from_description,
)

ISSUE_TEXT = "a circular bay 10km wide with a barrier island to the east"
BAY = {
    "units": "km",
    "outer": {"shape": "circle", "diameter": 10},
    "islands": [
        {
            "shape": "ellipse",
            "length": 4,
            "width": 0.8,
            "heading": 0,
            "position": {"direction": "east", "distance": 3},
        }
    ],
    "h_max": 0.5,
}


def _with(path: str, value: object, base: dict = BAY) -> dict:
    """Copy of ``base`` with one field set (``del`` as value removes it)."""
    data = copy.deepcopy(base)
    *parents, last = [int(k) if k.isdigit() else k for k in path.split(".")]
    node = data
    for key in parents:
        node = node[key]
    if value is del_:
        del node[last]
    else:
        node[last] = value
    return data


del_ = object()


def _errors(data: object) -> tuple[str, ...]:
    with pytest.raises(DescriptionError) as info:
        compile_description(data)  # type: ignore[arg-type]
    return info.value.errors


def _fort14(data: dict) -> str:
    out = io.StringIO()
    mesh_from_description(data).to_fort14(out)
    return out.getvalue()


def _assert_fills_domain(mesh: admesh.Mesh, domain: admesh.Domain) -> None:
    """Positive triangles that tile exactly the described water, watertight."""
    a, b, c = (mesh.nodes[mesh.elements[:, i]] for i in range(3))
    areas = 0.5 * ((b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0])
    assert (areas > 0).all()
    assert domain.pts is not None
    water = Polygon(domain.pts, domain.holes)
    assert areas.sum() == pytest.approx(water.area, rel=1e-9)
    assert water.buffer(1e-6).covers(Polygon(mesh.nodes[mesh.boundaries[0].node_ids], domain.holes))
    edges = Counter(
        tuple(sorted((int(t[i]), int(t[i - 1])))) for t in mesh.elements for i in range(3)
    )
    assert max(edges.values()) == 2
    on_boundary = Counter(n for edge, count in edges.items() if count == 1 for n in edge)
    assert set(on_boundary.values()) == {2}


# --- The example from the issue ---------------------------------------------


def test_issue_example_mesh_is_valid_and_island_is_where_the_text_says() -> None:
    mesh = mesh_from_description(BAY)
    _assert_fills_domain(mesh, compile_description(BAY).domain)

    outer, island = mesh.boundaries
    assert (int(outer.bc_type), int(island.bc_type)) == (0, 1)
    ring = mesh.nodes[outer.node_ids]
    np.testing.assert_allclose([ring.min(axis=0), ring.max(axis=0)], [[-5000] * 2, [5000] * 2])
    ring = mesh.nodes[island.node_ids]  # centre 3 km east, 0.8 km across, 4 km north-south
    np.testing.assert_allclose(
        [ring.min(axis=0), ring.max(axis=0)], [[2600, -2000], [3400, 2000]], atol=1e-6
    )
    # Drawn with straight edges, so slightly smaller than the true ellipse.
    assert 0.93 < Polygon(ring).area / (math.pi * 2000 * 400) < 1.0


def test_issue_example_survives_a_fort14_round_trip(tmp_path: Path) -> None:
    mesh = mesh_from_description(BAY)
    mesh.to_fort14(tmp_path / "bay.14")
    back = admesh.read_fort14(tmp_path / "bay.14")
    assert mesh.equals(back, atol=1e-6)
    assert [int(b.bc_type) for b in back.boundaries] == [0, 1]
    assert all(b.node_ids[0] == b.node_ids[-1] for b in back.boundaries)


def test_an_island_can_be_given_the_no_slip_code(tmp_path: Path) -> None:
    mesh = mesh_from_description(BAY)
    coast, island = mesh.boundaries
    no_slip = replace(island, bc_type=BoundaryType.ISLAND)
    replace(mesh, boundaries=(coast, no_slip)).to_fort14(tmp_path / "bay.14")
    back = admesh.read_fort14(tmp_path / "bay.14")
    assert [int(b.bc_type) for b in back.boundaries] == [0, 11]
    np.testing.assert_array_equal(back.boundaries[1].node_ids, island.node_ids)


def test_same_description_gives_the_same_bytes_in_km_m_and_any_key_order() -> None:
    in_metres = {
        "h_max": 500,
        "islands": [
            {
                "position": {"distance": 3000.0, "direction": "east"},
                "heading": 0.0,
                "width": 800,
                "length": 4000,
                "shape": "ellipse",
            }
        ],
        "outer": {"diameter": 10000, "shape": "circle"},
        "units": "m",
    }
    text = _fort14(BAY)
    assert _fort14(json.loads(json.dumps(BAY))) == text
    assert _fort14(in_metres) == text


# --- Placement ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("direction", "x", "y"),
    [
        ("north", 0, 1), ("northeast", 1, 1), ("east", 1, 0), ("southeast", 1, -1),
        ("south", 0, -1), ("southwest", -1, -1), ("west", -1, 0), ("northwest", -1, 1),
    ],
)  # fmt: skip
def test_compass_direction_places_the_island(direction: str, x: int, y: int) -> None:
    data = _with("islands.0", {"shape": "circle", "diameter": 1})
    data["islands"][0]["position"] = {"direction": direction, "distance": 2}
    (ring,) = compile_description(data).domain.holes
    expected = 2000 * np.array([x, y]) / math.hypot(x, y)
    np.testing.assert_allclose(ring.mean(axis=0), expected, atol=1e-5)


@pytest.mark.parametrize("shape", ["ellipse", "rectangle"])
def test_heading_turns_the_length_clockwise_from_north(shape: str) -> None:
    island = {"shape": shape, "length": 4, "width": 0.8, "heading": 30, "position": {"x": 1, "y": -1}}
    (ring,) = compile_description(_with("islands.0", island)).domain.holes
    local = ring - (1000, -1000)
    along = np.array([math.sin(math.radians(30)), math.cos(math.radians(30))])
    across = np.array([along[1], -along[0]])
    assert np.ptp(local @ along) == pytest.approx(4000, abs=1e-5)
    assert np.ptp(local @ across) == pytest.approx(800, abs=1e-5)


def test_direction_is_measured_from_the_centroid_of_a_polygon() -> None:
    data = {
        "units": "m",
        "outer": {
            "shape": "polygon",  # closed ring, clockwise, UTM-sized coordinates
            "vertices": [[500000, 4300000], [500000, 4308000], [506000, 4308000],
                         [506000, 4300000], [500000, 4300000]],
        },
        "islands": [
            {"shape": "rectangle", "length": 1000, "width": 1000, "heading": 0,
             "position": {"direction": "south", "distance": 2000}},
            {"shape": "polygon", "vertices": [[502000, 4306000], [504000, 4306000], [503000, 4307000]]},
        ],
        "h_max": 500,
    }  # fmt: skip
    c = compile_description(data)
    assert c.domain.pts is not None and len(c.domain.pts) == 4
    np.testing.assert_allclose(c.domain.holes[0].mean(axis=0), [503000, 4302000], atol=1e-5)
    mesh = mesh_from_description(data)
    assert len(mesh.boundaries) == 3
    _assert_fills_domain(mesh, c.domain)


# --- Edge lengths ------------------------------------------------------------


def test_default_h_max_is_a_twentieth_of_the_diagonal_or_the_narrowest_shape() -> None:
    c = compile_description(_with("h_max", del_))
    assert (c.h_max, c.h_min) == (pytest.approx(math.hypot(10000, 10000) / 20), None)
    small = _with("islands.0.width", 0.3, _with("h_max", del_))
    assert compile_description(small).h_max == 300


def test_h_min_refines_narrow_water() -> None:
    near_coast = _with("islands.0.length", 2, _with("islands.0.position.distance", 4.3))
    assert "islands[0]: the gap to the outer boundary" in _errors(near_coast)[0]
    graded = {**near_coast, "h_min": 0.1}
    mesh = mesh_from_description(graded)
    _assert_fills_domain(mesh, compile_description(graded).domain)
    ends = mesh.nodes[mesh.elements[:, [0, 1, 2]]] - mesh.nodes[mesh.elements[:, [1, 2, 0]]]
    longest = np.hypot(ends[..., 0], ends[..., 1]).max(axis=1)
    centre = mesh.nodes[mesh.elements].mean(axis=1)
    channel = (centre[:, 0] > 4700) & (np.abs(centre[:, 1]) < 300)
    assert channel.any() and longest[channel].max() < 350
    assert longest.max() > 450


# --- Errors name the field and say what is allowed ---------------------------

SQUARE = [[0, 0], [10, 0], [10, 10], [0, 10]]


@pytest.mark.parametrize(
    ("path", "value", "field", "says"),
    [
        ("units", del_, "units", '"m" or "km"'),
        ("units", "miles", "units", '"m", "km"; got "miles"'),
        ("outer", del_, "outer", "missing"),
        ("outer", "bay.toml", "outer", "must be an object"),
        ("outer.shape", del_, "outer.shape", '"circle"'),
        ("outer.shape", "star", "outer.shape", '"polygon"; got "star"'),
        ("outer.shape", ["circle"], "outer.shape", "got a list of 1"),
        ("outer.radius", 5, "outer.radius", "unknown field; allowed fields here: shape, diameter"),
        ("outer.position", {"x": 0, "y": 0}, "outer.position", "unknown field"),
        ("outer.diameter", del_, "outer.diameter", "twice the radius"),
        ("outer.diameter", -10, "outer.diameter", "from 0.001 to 10000 km; got -10"),
        ("outer.diameter", 0, "outer.diameter", "got 0"),
        ("outer.diameter", "10", "outer.diameter", 'got "10"'),
        ("outer.diameter", None, "outer.diameter", "got null"),
        ("outer.diameter", True, "outer.diameter", "got true"),
        ("outer.diameter", math.nan, "outer.diameter", "got NaN"),
        ("outer.diameter", math.inf, "outer.diameter", "got Infinity"),
        pytest.param(
            "outer.diameter", 10**5000, "outer.diameter", "a very large integer", id="huge-int"
        ),
        ("depth", 5, "depth", "unknown field; allowed fields here: units, outer, islands"),
        ("islands", {}, "islands", "must be a list of at most 50"),
        ("islands", [{}] * 51, "islands", "got a list of 51"),
        ("islands.0", 7, "islands[0]", "must be an object"),
        ("islands.0.heading", del_, "islands[0].heading", "clockwise from north"),
        ("islands.0.heading", 361, "islands[0].heading", "from 0 to 360 degrees"),
        ("islands.0.position", del_, "islands[0].position", '"direction"'),
        ("islands.0.position", "east", "islands[0].position", "must be an object"),
        ("islands.0.position.direction", "up", "islands[0].position.direction", '"northwest"'),
        ("islands.0.position.distance", -1, "islands[0].position.distance", "from 0 to"),
        ("islands.0.position.x", 1, "islands[0].position.direction", "unknown field"),
        ("islands.0.position", {"x": 1}, "islands[0].position.y", "north is positive"),
        ("h_max", 0, "h_max", "from 0.001 to"),
        ("h_min", False, "h_min", "got false"),
        ("h_min", 0.6, "h_min", "must not be larger than h_max (0.5 km)"),
        ("h_max", 0.01, "h_max", "the limits are 50000 and 1500"),
        ("h_min", 0.01, "h_min", "the limits are 50000 and 1500"),
        # Shapes that do not fit together
        ("islands.0.position.distance", 4.8, "islands[0]", "must lie fully inside the outer shape"),
        ("islands.0.position.distance", 9, "islands[0]", "must lie fully inside the outer shape"),
        ("islands.0.length", 9000, "islands[0]", "must lie fully inside the outer shape"),
        ("islands.0.width", 0.3, "islands[0]", "0.3 km wide, less than h_max (0.5 km)"),
    ],
)
def test_error_names_the_field(path: str, value: object, field: str, says: str) -> None:
    errors = _errors(_with(path, value))
    assert any(e.startswith(f"{field}: ") and says in e for e in errors), errors


@pytest.mark.parametrize(
    ("vertices", "field", "says"),
    [
        ("coast.json", "outer.vertices", "list of 3 to 1000"),
        (SQUARE[:2], "outer.vertices", "got a list of 2"),
        ([[0, 0]] * 1_000_000, "outer.vertices", "got a list of 1000000"),
        ([*SQUARE, [5]], "outer.vertices[4]", "[x, y] pair; got a list of 1"),
        ([*SQUARE, [5, math.nan]], "outer.vertices[4][1]", "got NaN"),
        ([*SQUARE, [True, 5]], "outer.vertices[4][0]", "got true"),
        ([[0, 0], [10, 10], [10, 0], [0, 10]], "outer.vertices", "Self-intersection"),
        ([[0, 0], [5, 0], [10, 0]], "outer.vertices", "must not cross, touch or fold"),
        ([[0, 0], [5, 5], [0, 0], [5, 5]], "outer.vertices", "at least 3 different points"),
        ([*SQUARE, [0, 0.1]], "outer.vertices", "points 4 and 0 are 0.1 km apart"),
    ],
)
def test_polygon_errors(vertices: object, field: str, says: str) -> None:
    data = {"units": "km", "outer": {"shape": "polygon", "vertices": vertices}, "h_max": 1}
    errors = _errors(data)
    assert any(e.startswith(f"{field}: ") and says in e for e in errors), errors


def test_islands_must_keep_apart() -> None:
    def pair(distance: float) -> dict:
        first = {"shape": "circle", "diameter": 1, "position": {"x": 0, "y": 0}}
        second = {**first, "position": {"x": distance, "y": 0}}
        return _with("islands", [first, second])

    assert _errors(pair(0.9)) == ("islands[1]: must not overlap islands[0]",)
    assert _errors(pair(0)) == ("islands[1]: must not overlap islands[0]",)
    (message,) = _errors(pair(1.4))
    assert message.startswith("islands[1]: the gap to islands[0] is 0.4 km; it must be at least h_max")
    assert len(compile_description(pair(1.5)).domain.holes) == 2


def test_all_field_errors_come_back_together() -> None:
    data = _with("outer.diameter", -1, _with("islands.0.width", "wide", _with("h_max", None)))
    fields = [e.split(": ")[0] for e in _errors(data)]
    assert fields == ["outer.diameter", "islands[0].width", "h_max"]


# --- Hostile input -----------------------------------------------------------


def _deep(depth: int) -> dict:
    node: dict = {}
    for _ in range(depth):
        node = {"outer": [node]}
    return node


@pytest.mark.parametrize(
    "data",
    [
        None,
        "import os",
        [BAY],
        _deep(100_000),
        {**BAY, "outer": _deep(100_000)},
        _with("outer.diameter", _deep(100_000)),
        _with("outer.shape", "x" * 1_000_000),
        {**BAY, **{f"k{i}": i for i in range(5000)}},
        {**BAY, "a\nb": 1, 5: 2, ("t",): 3, "z" * 1_000_000: 4},
        _with("outer", {"shape": "polygon", "vertices": [[None, {}]] * 1000}),
    ],
    ids=["none", "code", "list", "deep", "deep-outer", "deep-number", "long-text", "many-keys",
         "odd-keys", "many-bad-points"],
)  # fmt: skip
def test_junk_gives_one_short_error(data: object) -> None:
    errors = _errors(data)
    assert 1 <= len(errors) <= description.MAX_ERRORS + 1
    assert all(len(e) < 400 and "\n" not in e for e in errors)


_JUNK = [
    None, True, 0, -1, 1e-320, 1e308, math.nan, -math.inf, 10**400, "", "1", "\ud800", b"x", [],
    [[]], {}, {"x": 1, "y": 2}, {"x": math.nan, "y": []}, {"shape": "circle"}, {1: 2}, (1, 2), set(),
    object(), 1 + 2j, [1, 2], [[0, 0]] * 3, [[0, 0], [1e4, 0], [1e4, 1e4]],
    {"shape": "polygon", "vertices": [[0, 0]] * 999}, 3.3, 0.001,
]  # fmt: skip


def _paths(node: object, path: tuple = ()) -> list[tuple]:
    """Where every field of ``node`` is, as the keys that lead to it."""
    if not isinstance(node, (dict, list)):
        return [path]
    items = node.items() if isinstance(node, dict) else enumerate(node)
    return [path, *(p for key, value in items for p in _paths(value, (*path, key)))]


def test_junk_at_random_places_is_accepted_or_refused_with_readable_errors() -> None:
    """One to three fields replaced, removed or added at a time, at every depth."""
    island = {"shape": "polygon", "vertices": [[-3, 0], [-2, 0], [-2, 1]]}
    base = {**BAY, "islands": [*BAY["islands"], island], "h_min": 0.1}
    places = _paths(base)[1:]
    refused = 0
    for seed in range(1500):
        rng = random.Random(seed)
        data = copy.deepcopy(base)
        for *parents, last in rng.sample(places, rng.randint(1, 3)):
            node = data
            try:
                for key in parents:
                    node = node[key]
                match rng.choice(["replace"] * 6 + ["remove", "add"]):
                    case "replace":
                        node[last] = rng.choice(_JUNK)
                    case "remove":
                        del node[last]
                    case "add":
                        node[rng.choice(["radius", 5, None, "a b"])] = 1
            except (KeyError, IndexError, TypeError):
                pass  # an earlier change removed this place
        try:
            compiled = compile_description(data)
        except DescriptionError as exc:
            refused += 1
            assert 1 <= len(exc.errors) <= description.MAX_ERRORS + 1, seed
            assert all(len(e) < 400 and "\n" not in e for e in exc.errors), seed
            str(exc).encode()  # no lone surrogates: the text goes to a model or a log
        else:
            assert compiled.domain.pts is not None and np.isfinite(compiled.domain.pts).all(), seed
            assert 0 < compiled.h_max < math.inf, seed
    assert 1000 < refused < 1500


def _random_description(rng: random.Random) -> dict:
    def shape(size: float) -> dict:
        kind = rng.choice(["circle", "ellipse", "rectangle"])
        if kind == "circle":
            return {"shape": kind, "diameter": size}
        width = round(size * rng.uniform(0.3, 1), 3)
        heading = rng.choice([0, 45, 90, 213.7])
        return {"shape": kind, "length": size, "width": width, "heading": heading}

    outer = shape(10)
    if rng.random() < 0.3:
        angles = sorted(rng.uniform(0, 2 * math.pi) for _ in range(rng.randint(3, 12)))
        outer = {"shape": "polygon", "vertices": [
            [round(7 + r * math.cos(a), 3), round(-3 + r * math.sin(a), 3)]
            for a, r in ((a, rng.uniform(2.5, 5)) for a in angles)
        ]}  # fmt: skip
    islands = [
        {**shape(round(rng.uniform(0.5, 2), 2)), "position": {
            "direction": rng.choice(["north", "southeast", "west"]),
            "distance": round(rng.uniform(0, 4), 2),
        }} for _ in range(rng.randint(0, 3))
    ]  # fmt: skip
    h_max = round(rng.uniform(0.2, 0.7), 2)
    data = {"units": "km", "outer": outer, "islands": islands, "h_max": h_max}
    if rng.random() < 0.3:
        data["h_min"] = round(rng.uniform(0.1, 0.2), 2)
    return data


def test_every_accepted_description_meshes_and_fills_its_domain() -> None:
    """The checks before meshing must refuse everything the mesher cannot do."""
    meshed = 0
    for seed in range(40):
        data = _random_description(random.Random(seed))
        try:
            domain = compile_description(data).domain
        except DescriptionError:
            continue
        mesh = mesh_from_description(data)
        _assert_fills_domain(mesh, domain)
        assert [int(b.bc_type) for b in mesh.boundaries] == [0] + [1] * len(data["islands"]), seed
        meshed += 1
    assert meshed >= 10


def test_long_thin_outline_is_refused_before_meshing() -> None:
    """Few nodes by area, but far too many of them on the boundary."""
    data = {
        "units": "m",
        "outer": {"shape": "rectangle", "length": 10_000_000, "width": 1000, "heading": 90},
        "h_max": 1000,
    }
    assert "of them on the boundary" in _errors(data)[0]


# --- Provider seam -----------------------------------------------------------


class FakeProvider:
    """Returns scripted answers and records what it was called with."""

    def __init__(self, *answers: object) -> None:
        self.answers = list(answers)
        self.calls: list[tuple[str, object, tuple[str, ...]]] = []

    def __call__(self, text: str, previous: object, errors: tuple[str, ...]) -> dict:
        self.calls.append((text, previous, errors))
        return self.answers[len(self.calls) - 1]  # type: ignore[return-value]


def test_a_valid_first_answer_needs_one_call() -> None:
    provider = FakeProvider(BAY)
    assert description_from_text(ISSUE_TEXT, provider) == BAY
    assert provider.calls == [(ISSUE_TEXT, None, ())]


def test_rejected_answers_go_back_with_the_reasons() -> None:
    bad_field = _with("units", "miles")
    bad_geometry = _with("islands.0.position.distance", 9)
    provider = FakeProvider(bad_field, bad_geometry, BAY)
    assert description_from_text(ISSUE_TEXT, provider) == BAY
    assert provider.calls[1] == (ISSUE_TEXT, bad_field, _errors(bad_field))
    assert provider.calls[2] == (ISSUE_TEXT, bad_geometry, _errors(bad_geometry))


@pytest.mark.parametrize("attempts", [1, 3, description.MAX_ATTEMPTS])
def test_retries_stop_at_the_limit(attempts: int) -> None:
    provider = FakeProvider(*["not a description"] * 99)
    with pytest.raises(DescriptionError, match=f"after {attempts} attempts") as info:
        description_from_text(ISSUE_TEXT, provider, max_attempts=attempts)
    assert len(provider.calls) == attempts
    assert info.value.errors == ('description: must be an object, got "not a description"',)


def test_without_a_provider_the_error_says_so() -> None:
    with pytest.raises(ValueError, match="needs a provider: ADMESH ships none"):
        description_from_text(ISSUE_TEXT)


@pytest.mark.parametrize(
    ("text", "attempts"),
    [("", 3), ("  ", 3), ("x" * 4001, 3), (ISSUE_TEXT, 0), (ISSUE_TEXT, 6), (ISSUE_TEXT, True),
     (ISSUE_TEXT, 1e9)],
)  # fmt: skip
def test_the_provider_is_not_called_with_out_of_range_input(text: str, attempts: int) -> None:
    provider = FakeProvider(BAY)
    with pytest.raises(ValueError, match="must be"):
        description_from_text(text, provider, max_attempts=attempts)
    assert provider.calls == []


def test_a_provider_failure_is_passed_on_and_not_retried() -> None:
    calls = []

    def broken(text: str, previous: object, errors: tuple[str, ...]) -> dict:
        calls.append(text)
        raise ConnectionError("offline")

    with pytest.raises(ConnectionError, match="offline"):
        description_from_text(ISSUE_TEXT, broken)
    assert len(calls) == 1


# --- Docs --------------------------------------------------------------------


def test_every_json_block_in_the_docs_page_is_a_valid_description() -> None:
    page = Path(__file__).resolve().parents[1] / "docs" / "domain-description.md"
    if not page.is_file():
        pytest.skip("docs not present (installed-package run)")
    blocks = re.findall(r"```json\n(.*?)```", page.read_text(encoding="utf-8"), flags=re.DOTALL)
    assert json.loads(blocks[0]) == BAY
    for block in blocks:
        compile_description(json.loads(block))

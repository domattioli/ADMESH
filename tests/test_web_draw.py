"""Tests for the "Draw a domain" panel of the browser app (``web/``).

The geometry and validation code has no DOM use, so Node runs the shipped file
as it is. The JSON it writes then goes through the Python package.
"""
from __future__ import annotations

import json
import random
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import LinearRing, Polygon

import admesh
from admesh.loaders import load_domain_from_json

WEB = Path(__file__).resolve().parent.parent / "web"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js (node not found)")

# Draw each list of rings point by point, closing each ring after its last point.
PRELUDE = """
const G = require(process.argv[1]);
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const draw = (rings) => rings.reduce(
  (d, ring) => G.closeRing(ring.reduce(G.addPoint, d)), G.newDrawing());
const output = (value) => process.stdout.write(JSON.stringify(value));
"""


def run_js(body: str, data: object):
    """Run ``body`` in Node with ``data`` as ``input``; return what it outputs."""
    done = subprocess.run(
        ["node", "-e", PRELUDE + body, str(WEB / "draw_geometry.js")],
        input=json.dumps(data), capture_output=True, text=True, timeout=60, check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


SQUARE = [[1, 1], [11, 1], [11, 11], [1, 11]]
ISLAND = [[3, 3], [5, 3], [5, 5], [3, 5]]


@needs_node
@pytest.mark.parametrize(
    ("rings", "expected"),
    [
        ([SQUARE], None),
        ([SQUARE[::-1]], None),
        ([SQUARE, ISLAND, [[7, 7], [9, 7], [8, 9]]], None),
        ([], "Draw the outer boundary first"),
        ([SQUARE[:2]], "outer boundary needs at least 3 points. It has 2"),
        ([SQUARE, ISLAND[:2]], "Island 1 needs at least 3 points. It has 2"),
        ([[[0, 0], [4, 4], [4, 0], [0, 4]]], "from point 1 to 2 and the side from point 3 to 4"),
        # Point 4 lies on side 1: the ring touches itself without crossing.
        ([[[0, 0], [8, 0], [8, 6], [4, 0], [0, 6]]], "crosses or touches itself"),
        ([[[0, 0], [4, 0], [2, 0]]], "crosses or touches itself"),
        ([SQUARE, [[3, 3], [13, 3], [3, 5]]], "Island 1 touches or crosses the outer boundary"),
        ([SQUARE, [[1, 5], [3, 5], [3, 7]]], "Island 1 touches or crosses the outer boundary"),
        ([SQUARE, [[12, 5], [14, 5], [14, 7]]], "Island 1 is outside the outer boundary"),
        ([SQUARE, ISLAND, [[4, 4], [7, 4], [7, 7]]], "Islands 1 and 2 touch or overlap"),
        ([SQUARE, ISLAND, [[5, 5], [7, 5], [7, 7]]], "Islands 1 and 2 touch or overlap"),
        ([SQUARE, ISLAND, [[2, 2], [8, 2], [8, 8], [2, 8]]], "Islands 1 and 2 are one inside the other"),
    ],
)
def test_validation_message(rings, expected):
    messages = [p["message"] for p in run_js("output(G.validate(draw(input)));", rings)]
    if expected is None:
        assert messages == []
    else:
        assert len(messages) == 1 and expected in messages[0]


@needs_node
@pytest.mark.parametrize("points", [[[0, 0], [4, 0], [2, 0]], [[1, 0], [4, 0], [0, 0]]])
def test_fold_back_shows_before_the_ring_is_closed(points):
    problems = run_js("output(G.validate(input.reduce(G.addPoint, G.newDrawing())));", points)
    assert "crosses or touches itself" in problems[0]["message"]
    assert problems[0]["sides"] == [[0, 0], [0, 1]]


@needs_node
def test_validation_agrees_with_shapely():
    """Random shapes on a coarse grid, where touching and overlap are common."""
    rng = random.Random(242)
    grid = [[x, y] for x in range(9) for y in range(9)]
    cases = [
        [rng.sample(grid, rng.randint(3, 6)) for _ in range(rng.randint(1, 3))] for _ in range(3000)
    ]
    # Rectangles with small triangles inside give many valid drawings with islands.
    for _ in range(1000):
        frame = [[0, 0], [8, 0], [8, 8], [0, 8]]
        corners = rng.sample([p for p in grid if p[0] < 7 and p[1] < 7], 2)
        cases.append([frame] + [[[x, y], [x + 2, y], [x, y + 2]] for x, y in corners])

    def is_valid(rings):
        if not all(LinearRing(r).is_simple for r in rings):
            return False
        outer, *islands = [Polygon(r) for r in rings]
        return all(outer.contains_properly(i) for i in islands) and not any(
            a.intersects(b) for k, a in enumerate(islands) for b in islands[:k]
        )

    expected = [is_valid(c) for c in cases]
    assert sum(len(c) > 1 and ok for c, ok in zip(cases, expected)) > 100
    actual = run_js("output(input.map((c) => G.validate(draw(c)).length === 0));", cases)
    assert [c for c, a, e in zip(cases, actual, expected) if a != e] == []


@needs_node
def test_editing_keeps_the_drawing_consistent():
    result = run_js(
        """
        const d = draw(input);
        const twoLeft = G.deletePoint(G.deletePoint(d, 0, 0), 0, 0);
        let noIsland = d;
        for (let i = 0; i < 4; i++) noIsland = G.deletePoint(noIsland, 1, 0);
        output({
          repeated: G.addPoint(G.addPoint(G.newDrawing(), [1, 1]), [1, 1]).rings[0].points.length,
          early: G.closeRing(G.addPoint(G.newDrawing(), [1, 1])).rings[0].closed,
          reopened: twoLeft.rings[0],
          resumed: G.addPoint(twoLeft, [2, 9]).rings.map((r) => r.points.length),
          rings: noIsland.rings.length,
          collapsed: G.validate(G.movePoint(d, 0, 1, input[0][0]))[0].message,
          original: d.rings[0].points,
          placed: [G.place([20.7, -3], true), G.place([3.4, 7.6], true), G.place([3.456, 7.1], false)],
        });
        """,
        [SQUARE, ISLAND],
    )
    assert result["repeated"] == 1
    assert result["early"] is False
    assert result["reopened"] == {"points": SQUARE[2:], "closed": False}
    assert result["resumed"] == [3, 4]  # the new point continues the outer boundary
    assert result["rings"] == 1
    assert "Points 1 and 2 of the outer boundary are in the same place" in result["collapsed"]
    assert result["original"] == SQUARE  # edits never change the drawing Undo returns to
    assert result["placed"] == [[20, 0], [3, 8], [3.46, 7.1]]


@needs_node
def test_scale_and_direction_of_the_json():
    text = run_js(
        'output(G.toDomainJson(draw(input), 0.1, "drawn"));',
        [SQUARE[::-1], ISLAND],  # outer drawn clockwise, island counter-clockwise
    )
    data = json.loads(text)
    assert data["name"] == "drawn"
    outer, island = data["rings"]
    assert sorted(outer) == [[0.1, 0.1], [0.1, 1.1], [1.1, 0.1], [1.1, 1.1]]
    assert sorted(island) == [[0.3, 0.3], [0.3, 0.5], [0.5, 0.3], [0.5, 0.5]]  # 3 * 0.1 is not 0.3
    assert LinearRing(outer).is_ccw and not LinearRing(island).is_ccw


DRAWINGS = {
    "square": [[[2, 1], [12, 1], [12, 11], [2, 11]]],
    "concave": [[[1, 1], [18, 1], [19, 6], [11, 6], [11, 11], [1, 11]]],
    "island": [[[1, 11], [19, 11], [19, 1], [1, 1]], [[7, 4], [12, 4], [10, 8]]],
}


def boundary_edges(elements):
    edges = np.sort(np.concatenate([elements[:, [0, 1]], elements[:, [1, 2]], elements[:, [2, 0]]]), axis=1)
    unique, counts = np.unique(edges, axis=0, return_counts=True)
    assert counts.max() == 2
    return unique[counts == 1]


@needs_node
@pytest.mark.parametrize("name", DRAWINGS)
def test_drawing_to_fort14(name, tmp_path):
    source = tmp_path / "drawn-domain.json"
    source.write_text(run_js('output(G.toDomainJson(draw(input), 50, "drawn"));', DRAWINGS[name]))
    outer, *islands = [np.array(r, dtype=float) * 50 for r in DRAWINGS[name]]
    water = Polygon(outer, islands)

    domain = load_domain_from_json(source)
    assert domain.bbox == water.bounds
    admesh.triangulate(domain, h_max=60.0, seed=0).to_fort14(tmp_path / "drawn.14")
    mesh = admesh.read_fort14(tmp_path / "drawn.14")

    p = mesh.nodes[mesh.elements]
    a, b = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    area = 0.5 * (a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0])
    assert area.min() > 0
    # The mesh covers the drawing exactly, so nothing fills the island or the notch.
    assert area.sum() == pytest.approx(water.area, rel=1e-6)
    assert np.max(domain.sdf(mesh.nodes)) < 1e-6 * np.hypot(*(outer.max(0) - outer.min(0)))

    edges = boundary_edges(mesh.elements)
    assert set(np.bincount(edges.ravel(), minlength=mesh.n_nodes)) <= {0, 2}  # closed loops
    assert mesh.n_boundaries == 1 + len(islands)
    for segment, ring in zip(sorted(mesh.boundaries, key=lambda s: -len(s.node_ids)), [outer, *islands]):
        loop = LinearRing(mesh.nodes[segment.node_ids])
        assert loop.hausdorff_distance(LinearRing(ring)) < 1e-3


@needs_node
def test_worker_python_meshes_a_drawing(tmp_path):
    """Run the Python source embedded in worker.js on a drawing, outside Pyodide."""
    worker = (WEB / "worker.js").read_text()
    source = re.search(r"const PY_RUN = `\n(.*?)\n`;", worker, re.DOTALL).group(1)
    namespace: dict = {}
    exec(source.replace("/tmp/out", (tmp_path / "out").as_posix()), namespace)  # noqa: S102
    drawing = tmp_path / "drawn-domain.json"
    drawing.write_text(run_js('output(G.toDomainJson(draw(input), 50, "drawn"));', DRAWINGS["island"]))
    result = json.loads(namespace["run"](str(drawing), 30, 60, None))
    assert {k: v["ok"] for k, v in result["checks"].items()} == {
        "positive_area": True, "inside_domain": True, "watertight": True,
    }
    (tmp_path / "from_page.14").write_text(result["fort14"])
    (tmp_path / "from_page.msh").write_text(result["msh"])
    for mesh in (admesh.read_fort14(tmp_path / "from_page.14"), admesh.read_msh(tmp_path / "from_page.msh")):
        assert [int(s.bc_type) for s in mesh.boundaries] == [0, 1]  # coast, island
        assert all(s.node_ids[0] == s.node_ids[-1] and not s.is_open for s in mesh.boundaries)


def test_page_has_every_script_and_element_the_code_uses():
    page = (WEB / "index.html").read_text()
    scripts = re.findall(r'<script src="([^"]+)"', page)
    assert scripts == ["draw_geometry.js", "draw_panel.js", "app.js"]  # each needs the ones before it
    ids = set(re.findall(r'\bid="([^"]+)"', page))
    for script in scripts:
        used = set(re.findall(r'\$\("([^"]+)"\)', (WEB / script).read_text()))
        assert used <= ids, script

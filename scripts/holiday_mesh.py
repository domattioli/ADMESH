"""Mesh a holiday card with triangles: a tree, its ornaments and "Happy Holidays".

An example picture, not a real place. The drawing is plain data, so another one
can take its place without a change here. ``scripts/data/happy_holidays.json``
lists the shapes from back to front, each with a name, a colour and its rings (an
even-odd polygon). The first shape is the card, which cuts off all others. A
shape with ``"island": true`` stays free of elements.

ADMESH sizes the elements by the curvature of the outlines: small at letters,
ornaments and branch tips, and larger with the distance from them. Every shape is
meshed on its own. Neighbours share the nodes on their common outline, so the
parts join to one mesh.

Usage: python scripts/holiday_mesh.py [drawing.json] [output directory]
Writes ``<name>.14`` and, if matplotlib is installed, ``<name>.png``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import shapely
from scipy.interpolate import RegularGridInterpolator
from shapely.ops import linemerge, polygonize, unary_union

import admesh
from admesh._stages.domains import Domain as PortDomain
from admesh._stages.mesh_size import build_h, solve_iter

ROOT = Path(__file__).resolve().parent
DRAWING = ROOT / "data" / "happy_holidays.json"
H_MIN, H_MAX = 0.1, 1.6  # smallest and largest element size; the card is 16 wide
GROWTH = 0.35  # sizes change by at most this much over a distance of 1
CURVATURE = 0.6  # element size on an arc of radius 1
CORNER = 35.0  # degrees; a sharper turn of an outline is always a node


def load(path: Path) -> list[dict]:
    """The shapes of a drawing, each with its polygon under ``"area"``."""
    shapes = json.loads(Path(path).read_text(encoding="utf-8"))["shapes"]
    for shape in shapes:
        area = shapely.Polygon()
        for ring in shape["rings"]:
            area = area.symmetric_difference(shapely.Polygon(ring))
        shape["area"] = area
    return shapes


def visible(shapes: list[dict]) -> list:
    """The part of the card in which each shape is the one in front."""
    outlines = shapely.union_all([s["area"].boundary for s in shapes], grid_size=1e-4)
    parts = [[] for _ in shapes]
    for face in polygonize(outlines):
        inside = face.representative_point()
        here = [k for k, s in enumerate(shapes) if s["area"].contains(inside)]
        if here and here[0] == 0:
            parts[here[-1]].append(face)
    return [unary_union(faces) for faces in parts]


def element_size(areas: list, islands: list[bool]):
    """Size function for all shapes, from the curvature term of ADMESH."""
    xmin, ymin, xmax, ymax = box = unary_union(areas).bounds
    delta = H_MIN / 1.5
    xs = np.arange(xmin - H_MAX, xmax + H_MAX + delta, delta)
    ys = np.arange(ymin - H_MAX, ymax + H_MAX + delta, delta)
    grid = np.column_stack([a.ravel() for a in np.meshgrid(xs, ys)])
    size = np.full(len(grid), H_MAX)
    for area, island in zip(areas, islands):
        if island:
            continue
        rings = [np.asarray(r.coords)[:-1] for p in shapely.get_parts(area) for r in (p.exterior, *p.interiors)]
        port = PortDomain("shape", admesh.Domain.from_polygon(rings).sdf, box, np.empty((0, 2)))
        size = np.minimum(size, build_h(port, base=H_MAX, grid_delta=delta, curvature_scale=CURVATURE,
                                        hmin=H_MIN, hmax=H_MAX, g=GROWTH)(grid))
    size = solve_iter(size.reshape(len(ys), len(xs)), np.full((len(ys), len(xs)), -1.0), H_MAX, H_MIN, GROWTH, delta)
    look_up = RegularGridInterpolator((ys, xs), size)
    return lambda p: look_up(np.asarray(p, dtype=float)[:, ::-1])


def outline_nodes(line: shapely.LineString, size) -> np.ndarray:
    """Points along a line, one element size apart, with a point at every corner."""
    xy = np.asarray(line.coords)
    step = np.diff(xy, axis=0)
    turn = np.degrees(np.arctan2(step[:, 1], step[:, 0]))
    corner = 1 + np.flatnonzero(np.abs((np.diff(turn) + 180) % 360 - 180) > CORNER)
    out = []
    cuts = [0, *corner, len(xy) - 1]
    for i, j in zip(cuts, cuts[1:]):
        piece = shapely.LineString(xy[i:j + 1])
        at = np.linspace(0.0, piece.length, 2 + int(8 * piece.length / H_MIN))
        dense = shapely.get_coordinates(shapely.line_interpolate_point(piece, at))
        per_length = 1.0 / size(dense)
        steps = np.concatenate([[0.0], np.cumsum(0.5 * (per_length[1:] + per_length[:-1]) * np.diff(at))])
        count = max(1 if len(cuts) > 2 or not line.is_closed else 6, round(steps[-1]))
        places = np.interp(np.linspace(0.0, steps[-1], count + 1), steps, at)
        out.append(shapely.get_coordinates(shapely.line_interpolate_point(piece, places))[:-1])
    return np.vstack([*out, xy[-1:]])


def build(path: Path = DRAWING, seed: int = 0):
    """Return the mesh, the index of the shape of each element, the shapes and what is seen of them."""
    shapes = load(path)
    islands = [bool(s.get("island")) for s in shapes]
    areas = visible(shapes)
    size = element_size(areas, islands)

    lines = linemerge(unary_union([a.boundary for a in areas]))
    lines = [shapely.LineString(outline_nodes(line, size)) for line in shapely.get_parts(lines)]
    nodes, elements, owner = [], [], []
    for face in polygonize(lines):
        inside = face.representative_point()
        shape = int(np.argmin([a.distance(inside) for a in areas]))
        if islands[shape]:
            continue
        rings = [np.asarray(r.coords)[:-1] for r in (face.exterior, *face.interiors)]
        largest = float(size(np.vstack(rings + [shapely.get_coordinates(inside)])).max())
        part = admesh.triangulate(
            admesh.Domain.from_polygon(rings), h_max=max(largest, H_MIN), size_field=size, seed=seed, quality_gate=None
        )
        elements.append(part.elements + sum(map(len, nodes)))
        nodes.append(part.nodes)
        owner.append(np.full(part.n_elements, shape))

    # Neighbouring parts have the same nodes on their common outline.
    points = np.vstack(nodes)
    _, first, same = np.unique(np.round(points, 9), axis=0, return_index=True, return_inverse=True)
    points, elements = points[first], same.reshape(-1)[np.vstack(elements)]
    boundaries = admesh.mesh_boundaries(points, elements)
    quality = admesh.mesh_quality(points, elements)[2]
    mesh = admesh.Mesh(nodes=points, elements=elements, boundaries=boundaries,
                       bathymetry=np.full(len(points), -1.0), quality=quality)
    return mesh, np.concatenate(owner), shapes, areas


def draw(mesh, owner, shapes, areas, path: Path) -> None:
    """Picture of the mesh: each shape in its colour, small elements darker."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import PolyCollection
    from matplotlib.colors import to_rgb
    from PIL import Image  # comes with matplotlib

    corners = mesh.nodes[mesh.elements]
    edge = np.sqrt(shapely.area(shapely.polygons(corners)))
    small = np.clip(np.log(edge / edge.min()) / np.log(edge.max() / edge.min()), 0.0, 1.0)[:, None]
    colour = np.array([to_rgb(s["color"]) for s in shapes])[owner]
    colour = 1.0 - (1.0 - colour) * (1.0 - 0.6 * small)  # large elements fade to white
    xmin, ymin, xmax, ymax = unary_union(areas).bounds
    figure = plt.figure(figsize=(12, 12 * (ymax - ymin) / (xmax - xmin)), dpi=140, facecolor="white")
    axes = figure.add_axes((0.005, 0.005, 0.99, 0.99))
    axes.add_collection(PolyCollection(corners, facecolors=colour, edgecolors="#263238", linewidths=0.3))
    for shape, area in zip(shapes, areas):
        for part in shapely.get_parts(area):
            if shape.get("island"):
                axes.fill(*shapely.get_coordinates(part.exterior).T, facecolor=shape["color"], edgecolor="#37474f", lw=0.8)
    axes.set(xlim=(xmin, xmax), ylim=(ymin, ymax), aspect="equal")
    axes.axis("off")
    figure.canvas.draw()
    pixels = Image.fromarray(np.asarray(figure.canvas.buffer_rgba())[..., :3])
    pixels.quantize(256, Image.Quantize.MAXCOVERAGE, dither=Image.Dither.NONE).save(path, optimize=True)
    plt.close(figure)


def main(argv: list[str]) -> None:
    drawing = Path(argv[0]) if argv else DRAWING
    out = Path(argv[1]) if len(argv) > 1 else Path.cwd()
    mesh, owner, shapes, areas = build(drawing)
    print(mesh)
    out.mkdir(parents=True, exist_ok=True)
    mesh.to_fort14(out / f"{drawing.stem}.14")
    try:
        draw(mesh, owner, shapes, areas, out / f"{drawing.stem}.png")
    except ImportError:
        print("matplotlib is not installed, so there is no picture")


if __name__ == "__main__":
    main(sys.argv[1:])

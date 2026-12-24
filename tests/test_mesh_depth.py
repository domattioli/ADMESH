"""Depth of a mesh: kept when a domain is meshed anew, positive down in every file."""

from __future__ import annotations

import dataclasses
import io
import re
import warnings

import numpy as np
import pytest

import admesh
from admesh import Domain, Mesh
from admesh._depth import mesh_interpolator

SQUARE = np.array([[0, 0], [10, 0], [10, 10], [0, 10]], dtype=float)
ISLAND = np.array([[4, 4], [4, 6], [6, 6], [6, 4]], dtype=float)
UTM = np.array([500_000.0, 4_200_000.0])

pytestmark = pytest.mark.filterwarnings("ignore:triangulate")


def _plane(points) -> np.ndarray:
    x, y = np.asarray(points).T
    return 0.5 * x - 0.25 * y - 7.0


def _source(offset=0.0, depth=_plane, scale=1.0) -> Mesh:
    domain = Domain.from_polygon([SQUARE * scale + offset, ISLAND * scale + offset])
    mesh = admesh.triangulate(domain, h_max=2.0 * scale, seed=0, max_iter=60, quality_gate=(0.0, 0.0))
    return dataclasses.replace(mesh, bathymetry=depth(mesh.nodes - offset))


def _domain(kind: str, mesh: Mesh, tmp_path) -> Domain:
    if kind == "from_mesh":
        return Domain.from_mesh(mesh)
    mesh.to_fort14(tmp_path / "source.14")
    return admesh.load_domain_from_fort14(tmp_path / "source.14")


# --- A new mesh keeps the depth of its source ---------------------------------


@pytest.mark.parametrize("boundary", ["fixed", "free"])
@pytest.mark.parametrize("offset", [0.0, UTM], ids=["local", "utm"])
@pytest.mark.parametrize("kind", ["from_mesh", "fort14"])
def test_a_plane_comes_back_exactly(kind, offset, boundary, tmp_path) -> None:
    domain = _domain(kind, _source(offset), tmp_path)

    new = admesh.triangulate(domain, h_max=1.0, seed=0, max_iter=60, boundary=boundary, quality_gate=(0.0, 0.0))

    np.testing.assert_allclose(new.bathymetry, _plane(new.nodes - offset), atol=1e-6)


def test_a_file_name_is_enough_to_keep_the_depth(tmp_path) -> None:
    _source(depth=lambda p: np.full(len(p), -7.0)).to_fort14(tmp_path / "source.14")
    new = admesh.triangulate(tmp_path / "source.14", h_max=1.0, seed=0, max_iter=60, quality_gate=(0.0, 0.0))
    np.testing.assert_allclose(new.bathymetry, -7.0)
    text = io.StringIO()
    new.to_fort14(text)
    np.testing.assert_allclose(admesh.read_fort14(io.StringIO(text.getvalue())).bathymetry, -7.0)


def test_a_mesh_without_depth_gives_a_mesh_without_depth() -> None:
    source = dataclasses.replace(_source(), bathymetry=None)
    new = admesh.triangulate(Domain.from_mesh(source), h_max=1.5, seed=0, max_iter=40, quality_gate=(0.0, 0.0))
    assert new.bathymetry is None


@pytest.mark.parametrize("offset", [0.0, UTM], ids=["local", "utm"])
def test_the_depth_of_a_domain_is_taken_at_the_nodes(offset) -> None:
    domain = dataclasses.replace(
        Domain.from_polygon([SQUARE + offset]), bathymetry=lambda p: _plane(p - offset)
    )
    mesh = admesh.triangulate(domain, h_max=2.0, seed=0, max_iter=40, quality_gate=(0.0, 0.0))
    np.testing.assert_allclose(mesh.bathymetry, _plane(mesh.nodes - offset), atol=1e-6)


def test_a_depth_function_with_the_wrong_shape_is_refused() -> None:
    domain = dataclasses.replace(Domain.from_polygon([SQUARE]), bathymetry=lambda p: np.zeros((len(p), 2)))
    with pytest.raises(ValueError, match="one value per point"):
        admesh.triangulate(domain, h_max=3.0, seed=0, max_iter=20, quality_gate=(0.0, 0.0))


@pytest.mark.parametrize("boundary", ["fixed", "free"])
@pytest.mark.parametrize("sizes", ["size_field", "user_contribs", "channel_refine"])
@pytest.mark.parametrize("corner, side", [((5e5, 4.2e6), 2000.0), ((-94.0, 29.0), 0.2)], ids=["utm", "degrees"])
def test_small_sizes_far_from_the_origin_do_not_shift_the_depth(corner, side, sizes, boundary) -> None:
    """The mesher moves to a local origin late here, once it knows the smallest size."""
    square = np.array([[0, 0], [1, 0], [1, 1], [0, 1.0]]) * side + corner

    def depth(p):
        return -5.0 - 20.0 * (p[:, 1] - corner[1]) / side

    def small_in_the_middle(p):
        near = np.linalg.norm(p - corner - side / 2, axis=1) < side / 10
        return np.where(near, side / 100, side / 15)

    how = {"size_field": small_in_the_middle, "user_contribs": (small_in_the_middle,), "channel_refine": True}
    domain = dataclasses.replace(Domain.from_polygon([square]), bathymetry=depth)
    mesh = admesh.triangulate(domain, h_max=side / 15, seed=0, max_iter=20, boundary=boundary,
                              quality_gate=None, **{sizes: how[sizes]})
    np.testing.assert_allclose(mesh.bathymetry, depth(mesh.nodes), atol=1e-9)
    assert np.ptp(mesh.bathymetry) > 19.0


def test_a_depth_that_is_not_a_number_is_reported(tmp_path) -> None:
    domain = dataclasses.replace(
        Domain.from_polygon([SQUARE]), bathymetry=lambda p: np.where(p[:, 0] > 9.0, np.nan, -3.0)
    )
    with pytest.warns(UserWarning, match="triangulate: .* nodes have a depth that is not a finite number") as caught:
        mesh = admesh.triangulate(domain, h_max=2.0, seed=0, max_iter=20, quality_gate=(0.0, 0.0))
    assert caught[-1].filename == __file__
    for write in (mesh.to_fort14, mesh.to_msh):
        with pytest.warns(UserWarning, match="not a finite number") as caught:
            write(tmp_path / "mesh")
        assert caught[0].filename == __file__
    # Code without a module name: Python itself drops the warning, but the file is written.
    exec("write(path)", {"__name__": None, "write": mesh.to_fort14, "path": tmp_path / "other"})
    assert (tmp_path / "other").exists()


def test_the_depth_of_a_source_mesh_works_in_build_h() -> None:
    """``build_h`` asks with two arrays, ``x`` and ``y``."""
    from admesh._stages.domains import Domain as PortDomain
    from admesh._stages.mesh_size import build_h

    square = Domain.from_polygon([SQUARE])
    mesh = admesh.triangulate(square, h_max=2.0, seed=0, max_iter=60, quality_gate=(0.0, 0.0))
    source = Domain.from_mesh(dataclasses.replace(mesh, bathymetry=_plane(mesh.nodes)))
    port = PortDomain(name="source", fd=source.sdf, bbox=source.bbox, fixed_points=np.empty((0, 2)))
    from_mesh, from_plane = (
        build_h(port, base=2.0, grid_delta=0.25, bathymetry=depth, bathy_scale=0.1, hmin=0.1, hmax=2.0)
        for depth in (source.bathymetry, lambda x, y: _plane(np.column_stack([x.ravel(), y.ravel()])).reshape(x.shape))
    )
    points = np.random.default_rng(0).uniform(2.0, 8.0, (200, 2))
    np.testing.assert_allclose(from_mesh(points), from_plane(points), rtol=0.02)
    assert np.ptp(from_mesh(points)) > 0.05


# --- The interpolation --------------------------------------------------------


def test_interpolation_keeps_nodes_and_stays_between_the_corners() -> None:
    mesh = _source(depth=lambda p: np.random.default_rng(3).uniform(-30.0, 2.0, len(p)))
    at = mesh_interpolator(mesh.nodes, mesh.elements, mesh.bathymetry)
    np.testing.assert_allclose(at(mesh.nodes), mesh.bathymetry, atol=1e-9)

    points = np.random.default_rng(4).uniform(-5.0, 15.0, (3000, 2))  # also outside and on the island
    values = at(points)
    assert np.isfinite(values).all()
    assert mesh.bathymetry.min() <= values.min() and values.max() <= mesh.bathymetry.max()
    assert at(np.empty((0, 2))).shape == (0,)


def test_interpolation_ignores_triangles_without_area() -> None:
    nodes = np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0], [0.5, 0.0]])
    at = mesh_interpolator(nodes, np.array([[0, 3, 1], [0, 1, 2]]), np.array([1.0, 3.0, 5.0, 99.0]))
    np.testing.assert_allclose(at(np.array([[0.5, 0.0], [0.25, 0.25]])), [2.0, 2.5])


def test_a_missing_depth_stays_at_its_node() -> None:
    mesh = _source()
    depth = mesh.bathymetry.copy()
    depth[[3, 40]] = np.nan
    at = mesh_interpolator(mesh.nodes, mesh.elements, depth)
    np.testing.assert_allclose(at(mesh.nodes), depth, atol=1e-9)
    # The points of the edge opposite a node have no part of it, but for rounding.
    whole = [t for t in mesh.elements if 3 in t]
    for t in whole:
        i, j = (k for k in t if k != 3)
        if np.isfinite(depth[[i, j]]).all():
            points = np.linspace(mesh.nodes[i], mesh.nodes[j], 40)
            np.testing.assert_allclose(at(points), _plane(points), atol=1e-9)
            towards = 1e-9 * (mesh.nodes[3] - points)  # as far off as the solver leaves a node
            np.testing.assert_allclose(at(points + towards), _plane(points), atol=1e-6)


def test_missing_depths_do_not_spread_along_the_coast_far_from_the_origin() -> None:
    shift = np.array([5e5, 4.2e6])
    mesh = _source()
    depth = _plane(mesh.nodes)
    inner = (mesh.nodes[:, 1] > 0.1) & (mesh.nodes[:, 1] < 2.5)
    depth[inner] = np.nan
    at = mesh_interpolator(mesh.nodes + shift, mesh.elements, depth)
    coast = np.column_stack([np.linspace(0.0, 10.0, 200), np.zeros(200)])
    np.testing.assert_allclose(at(coast + shift), _plane(coast), atol=1e-6)
    assert np.isnan(at(coast + shift + [0.0, 0.1])).all()


@pytest.mark.parametrize("offset", [(0.0, 0.0), (5e5, 4.2e6), (-94.0, 29.0)])
def test_a_triangle_that_is_flat_up_to_rounding_gives_no_depth(offset) -> None:
    third = np.array([[0.0, 0.0], [0.1, 0.3], [0.2, 0.6], [0.4, 0.0]]) + offset
    at = mesh_interpolator(third, np.array([[0, 1, 2], [0, 2, 3]]), np.array([5.0, 100.0, 5.0, 5.0]))
    np.testing.assert_allclose(at(third[[1]]), [5.0], atol=1e-6)
    with pytest.raises(ValueError, match="no triangle with an area"):
        mesh_interpolator(third, np.array([[0, 1, 2]]), np.zeros(4))
    with pytest.raises(ValueError, match="no triangle with an area"):
        mesh_interpolator(third, np.empty((0, 3), dtype=np.int64), np.zeros(4))


# --- The sign in files --------------------------------------------------------

DEEP = Mesh(
    nodes=np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]),
    elements=np.array([[0, 1, 2], [0, 2, 3]]),
    bathymetry=np.array([-10.0, -2.5, 1.25, 0.0]),
)


def _msh(mesh: Mesh) -> str:
    out = io.StringIO()
    admesh.write_msh(mesh, out)
    return out.getvalue()


def _z(text: str) -> list[float]:
    rows = text.split("$Nodes\n")[1].split("$EndNodes")[0].splitlines()[1:]
    return [float(row.split()[3]) for row in rows]


def test_ten_metres_deep_is_ten_in_both_formats() -> None:
    fort14 = io.StringIO()
    DEEP.to_fort14(fort14)
    depths = [float(row.split()[3]) for row in fort14.getvalue().splitlines()[2:6]]
    assert depths == _z(_msh(DEEP)) == [10.0, 2.5, -1.25, 0.0]
    assert "-0.0" not in _msh(DEEP)


def test_msh_with_depth_comes_back_without_a_warning() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert admesh.read_msh(io.StringIO(_msh(DEEP))).equals(DEEP)
        # The file says what it holds; the argument is for files that do not.
        assert admesh.read_msh(io.StringIO(_msh(DEEP)), z="elevation").equals(DEEP)


def test_msh_with_zero_depth_stays_a_mesh_with_depth() -> None:
    flat = dataclasses.replace(DEEP, bathymetry=np.zeros(4))
    np.testing.assert_array_equal(admesh.read_msh(io.StringIO(_msh(flat))).bathymetry, np.zeros(4))
    none = dataclasses.replace(DEEP, bathymetry=None)
    assert "$Comments" not in _msh(none)
    assert admesh.read_msh(io.StringIO(_msh(none))).bathymetry is None


def test_msh_that_does_not_say_its_sign_is_read_as_depth_with_a_warning() -> None:
    text = re.sub(r"\$Comments.*\$EndComments\n", "", _msh(DEEP), flags=re.DOTALL)
    with pytest.warns(UserWarning, match='z="elevation"') as caught:
        assert admesh.read_msh(io.StringIO(text)).equals(DEEP)
    assert caught[0].filename == __file__
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert admesh.read_msh(io.StringIO(text), z="depth").equals(DEEP)
        old = admesh.read_msh(io.StringIO(text), z="elevation")  # as ADMESH 1.2.0 wrote it
    np.testing.assert_array_equal(old.bathymetry, -DEEP.bathymetry)
    with pytest.raises(ValueError, match="z must be"):
        admesh.read_msh(io.StringIO(text), z="up")


def test_fort14_without_depth_warns_and_with_depth_does_not() -> None:
    bare = dataclasses.replace(DEEP, bathymetry=None)
    for write in (bare.to_fort14, lambda out: admesh.write_fort14(bare, out)):
        with pytest.warns(UserWarning, match="bathymetry is not set") as caught:
            write(io.StringIO())
        assert caught[0].filename == __file__
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        DEEP.to_fort14(io.StringIO())


@pytest.mark.parametrize("fmt", ["fort14", "msh"])
def test_ten_decimals_survive_a_round_trip(fmt) -> None:
    nodes = DEEP.nodes + [-94.1234567891, 29.0000000012]
    mesh = dataclasses.replace(DEEP, nodes=np.round(nodes, 10))
    out = io.StringIO()
    getattr(mesh, f"to_{fmt}")(out)
    back = getattr(admesh, f"read_{fmt}")(io.StringIO(out.getvalue()))
    np.testing.assert_array_equal(back.nodes, mesh.nodes)


@pytest.mark.parametrize("line", ["$Nodes", "$Elements", "$MeshFormat"])
def test_a_comment_in_a_msh_file_is_not_a_section(line) -> None:
    text = _msh(DEEP).replace("$Comments\n", f"$Comments\n{line}\n")
    assert admesh.read_msh(io.StringIO(text)).equals(DEEP)
    outside = _msh(DEEP).replace("$Comments\n", "$Other\n").replace("$EndComments\n", "$EndOther\n")
    with pytest.warns(UserWarning, match="does not say"):
        admesh.read_msh(io.StringIO(outside))

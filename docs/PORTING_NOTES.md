# Porting notes

Substitutions and behavior differences between the MATLAB source and this package. MATLAB paths are relative to `src/matlab/admesh_library/`, an archived copy of `01_ADMESH_Library`. Each entry records one decision, in this form:

```
## YYYY-MM-DD - <stage> - <title>

**MATLAB**: `function(args)` in `<path>.m`
**Python**: `admesh.<module>.function(args)`
**Substitution**: <what was replaced>
**Behavior diff**: <closed-vs-open boundary, tie-break, ordering, etc.>
**Impact**: <how tests / callers are affected>
```

---

## 2026-06-05 - octree_grid - refinement rule (#115)

No MATLAB counterpart. `admesh._stages.octree_grid._build_tree_recursive` stops splitting a cell when `node.size <= min(max(abs(d), h_min), h_max)`, where `d` is the signed distance at its centre. Before, it split every interior cell down to `h_min`.

## 2026-04-26 - api - ring sorting by area (#11)

`_derive_boundary_segments()` in `admesh/api.py` returns the rings by area, largest first, as MATLAB sorts them (`10_Distmesh_2d/createMeshStruct.m` line 274). The turning direction decides what a ring is: counterclockwise is a coast, clockwise an island. A mesh in several parts therefore has several coasts; MATLAB gives code 0 only to the largest ring. Before, the ring with the most nodes came first, which failed where an interior coastline has more nodes than the ocean boundary.

## 2026-04-26 - api - removed public functions (v0.2)

`admesh.domain_from_polygon` and `admesh.domain_from_sdf` are no longer public. For polygons use `Domain.from_polygon(rings)` or a TOML or JSON file. For a signed distance function use `Domain(sdf=callable, bbox=(...))`. See `docs/DOMAIN_IO.md`.

---

## 2026-04-25 - API layer over the ported stages (v1)

`admesh/api.py`, `admesh/fort14.py`, `admesh/boundary_types.py`, `admesh/size_field.py` and `admesh/viz.py` are additions. They do not change the 13 ported stage modules.

### Signed distance of polygon domains

**Python**: `admesh._fast_sdf.fast_sdf(rings)` takes the smallest distance to any ring edge and the sign from an even-odd ray cast. `Domain.from_mesh` uses Shapely for both.

**Substitution**: replaces `InPolygon` and the distance subroutine in `03_Distance_Function/SignedDistanceFunction.m`.

**Behavior diff**: a point on the boundary has distance 0 up to rounding (2e-16 on a domain of size 1). By the even-odd rule a ring inside another one is a hole, and a ring beside it is another part.

### fort.14 I/O: node numbers and depth

**Python**: `admesh.fort14.{read_fort14, write_fort14}` convert ADCIRC's 1-based node IDs and positive-down depth. A `Mesh` is 0-based and stores bathymetry as elevation (positive-up):

- `node_id_disk = node_id_internal + 1`
- `depth_disk = -elevation_internal`

**Behavior diff**: `Mesh.bathymetry` of all-zeros round-trips as `None`. Other depths round-trip within the writer's `precision=` (default 10 decimal places).

### fort.14 I/O: weir, pipe and periodic boundaries

**ADCIRC**: the land rows of some boundary types carry more than the node id. `src/mesh.F` reads them in this order at ADCIRC commit [`452678ad`](https://github.com/adcirc/adcirc/blob/452678ad5fe5e7657b79e333820833a17b316328/src/mesh.F).

| IBTYPE | Columns behind the node id | Lines in `mesh.F` | Counted in NVEL |
|---|---|---|---|
| 3, 13, 23 | crest height, supercritical coefficient | 456-466 | once |
| 4, 24, 64 | paired node, crest height, subcritical coefficient, supercritical coefficient | 475-487 | twice, the paired node as well |
| 5, 25 | the same four, then pipe height, pipe coefficient, pipe diameter | 506-517 | twice, the paired node as well |
| 94 | paired node | 529-544 | once |

A comment in `mesh.F` names the two coefficients of types 4, 24 and 64 in the other order. The read order counts. NVEL is summed in lines 233-279; NVELL is the number of rows. A wrong NVEL gives a warning in ADCIRC, not a stop.

**Python**: `BoundarySegment.back_nodes` (0-based), `heights` and `coeffs` (one row per node, in file order). Numbers are written with `repr`, so they read back unchanged whatever the `precision=` of the coordinates.

**Behavior diff**: ADCIRC expects every column. When a row lacks one, `read_fort14` keeps the node ids of that segment, drops the rest and warns. `write_fort14` writes a segment that has one of these codes but no data with its node ids only.

### Two-phase size-field composition

**Python**: `admesh.size_field.compose_size_field(builtins, user_contribs, combine, hmin, hmax)`. The ported size terms (`builtins`) are always combined with `np.minimum.reduce`. The user contributions are then combined with the caller's `combine`.

**Behavior diff**: user contributions outside `[hmin, hmax]` are clamped, NaN becomes `hmax` and values ≤ 0 become `hmin` (or `hmax` without `hmin`), with a `UserWarning`. If the limit is not given, an invalid value becomes infinity, so it has no effect under `np.minimum.reduce`.

---

## 2026-04-25 - quad_prep - `h` is the leg length (moved to QuADMESH, ADR-002)

No MATLAB counterpart. `quadmesh.quad_prep.smooth_for_quadrangulation` reads the size field `h` as the length of the **legs** of a right-isosceles triangle, because two triangles fused along the hypotenuse give a quad whose edges are the legs. The scale per element is `sigma_k = h(centroid) / sqrt(2)`.

## 2026-04-25 - quality - `right_iso_quality`

No MATLAB counterpart: `MeshQuality.m` measures equilateral shape only, and so does `mesh_quality`. `admesh.quality.right_iso_quality` scores right-isosceles shape in `[0, 1]`. The score of an element is the product of leg equality, right-angle fit and hypotenuse fit. The score of a mesh is the unweighted mean. ADMESH meshes typically score ~1.0 on `mesh_quality` and ~0.5 on `right_iso_quality`.

## 2026-06-08 - background_grid - stage 02 grid construction (#78)

**MATLAB**: `[X,Y,delta] = CreateBackgroundGrid(PTS,hmax,hmin,res)` in `02_Create_Background_Grid/CreateBackgroundGrid.m` @ 19b2eb9. The box is padded by `hmax` on each side, and `delta = (1/res)*hmin`.
**Python**: `admesh._stages.background_grid.create_background_grid(domain, h0, padding=None, res=1)` returns a frozen `BackgroundGrid(X, Y, delta, bbox)`.

**Substitutions / behavior diffs**:

- `vertcat(PTS.Points{:})` and min/max → `domain.bbox`.
- `hmin` → `h0`, so `delta = h0/res`.
- `hmax` pad → `padding`, default `h0`, because this signature has no separate coarse size. Pass `padding=hmax` for the MATLAB grid.
- `xmin:delta:xmax` → `np.arange(xmin, xmax + 0.5*delta, delta)`. This can give one node more than MATLAB; see the entry "one grid node past the box".
- `meshgrid(..., indexing="xy")` keeps the MATLAB layout with X along columns. `(X, Y)` align with `eval_sdf_grid` for the same box and spacing.

**Tests**: `tests/test_background_grid.py::test_matlab_parity_unit_square` compares the unit square with `tests/fixtures/matlab/background_grid_unit_square.npz` at `atol=1e-10`. GNU Octave 8.4 made the data from the unmodified MATLAB source with the stage 02 block of `scripts/export_matlab_fixtures.m`, which writes a `.mat` file; `python scripts/mat_to_npz.py` converts it. The largest difference in X is 4.4e-16.

## 2026-06-13 - octree - adaptive background grid

No MATLAB counterpart. The quadtree follows Samet (1990). `background="uniform"` stays the default; `triangulate(background="octree")` uses `admesh.octree`.

- **Build**: level by level. The size function is called once per depth level, on all active cell centres.
- **Gradation**: a relaxation on the graph of the leaves enforces `|h_i − h_j| ≤ g·dist`, like the gradient limit in `mesh_size.py`.
- **Interpolation**: an inverse-distance blend of the leaf and its edge neighbors. The largest error on a graded test field is 0.0296·h_max, against 0.076·h_max with the nearest leaf.

**Behavior diff**: `background="octree"` gives the same meshes as `"uniform"` on flat size fields (`benchmarks/results/octree_benchmark.md`).

## 2026-06-13 - inpaint_nans 1-D Laplacian column alignment (stage 13, #155)

**MATLAB**: `13_In_Paint_NaNs/inpaint_nans.m` method 0, 1-D branch (lines 139-149), builds the `[1 -2 1]` second-difference operator with row/column/value triples in matching per-row order.
**Python**: `admesh._stages.inpaint._inpaint_nans_method_0`, `if m == 1 or n == 1` branch.
**Behavior diff**: none since the fix. Before, the column indices were grouped by column while rows and values were interleaved per row. Any gap between NaN clusters then put the coefficients in the wrong columns. A linear ramp does not show the fault, because it lies in the null space of the operator.
**Tests**: `tests/test_inpaint.py::test_inpaint_1d_noncontiguous_nans_regression`.

## 2026-10-01 - lint edits in three locked stages (#206)

Each edit removes a dead Python local or import, or silences a lint rule. No numerical path changes.

- **`_stages/distmesh.py`: dead `N = len(p)` removed.** MATLAB `10_Distmesh_2d/distmesh2d.m` line 63 (`N = size(p,1);`) needs `N` for `in = ((nC+1):N)';`. The port takes array lengths where it needs them.
- **`_stages/distmesh.py`: duplicate `from dataclasses import dataclass` removed** above `MeshOutput`.
- **`_stages/inpaint.py`: dead `nan_count = len(nan_list)` removed** from `_identify_neighbors`. MATLAB `13_In_Paint_NaNs/inpaint_nans.m` (subfunction `identify_neighbors`) uses it to preallocate `nn=zeros(nan_count*talk_count,2);` and to step the fill loop. The port builds the same candidate set by broadcasting.
- **`_stages/curvature.py`: `# noqa: E741` on `I = np.abs(D) <= 2.0 * hmin`.** The name `I` is kept from MATLAB `04_Curvature_Function/CurvatureFunction.m` line 53, `I = abs(D) <= 2*hmin;`.

## 2026-11-03 - boundary relaxation (`triangulate(boundary=...)`)

No MATLAB counterpart. `src/admesh/boundary_relax.py` and the `boundary` argument belong to the API layer. No `_stages/` module changed.

- **`boundary="fixed"` (default)**: a 1D Persson-Strang relaxation along the arc length places nodes on each polygon ring (`Domain.pts`, or `boundary_polygon` on a faithful-port domain), with spacing from the size field. The original vertices stay. All ring nodes enter `pfix`, so the 2D solver never moves them. Then every free node with `|fd| < 0.5 h` is removed and the points are triangulated again: SciPy Delaunay without the zero-area triangles on collinear ring runs, with the ring nodes put back that qhull omits on hull edges. Every ring segment is then forced in as an edge (`src/admesh/_cdt.py`, #223), and the triangles inside the rings are kept. If a ring segment cannot be recovered, the triangles whose centroid has `fd < 0` are kept instead. `fixmesh` runs last. The boundary nodes of the output are exactly the ring nodes.
- **Tolerance**: ring nodes are matched with a tolerance (`1e-9`, less on domains smaller than 1, more at large coordinates), because the solver leaves about `1e-16` round-off on pinned nodes.
- **`boundary="free"`**: the path before this change (per-edge `_seed_boundary_1d` seeds). It can leave slivers at the boundary, because its crowding guard only drops nodes within `1e-3 h0` of fixed points. Domains without a polygon ring, such as those from `Domain.from_mesh`, always use it, with a `UserWarning`.
- **`boundary="slide"`**: raises `ValueError`.
- **Known limits**: polygon vertices closer together than `h` all stay as nodes. Hole rings come from `Domain.holes`, which the TOML, JSON and fort.14 loaders fill.

## 2026-12-24 - mesh_size - `build_h` pads the background grid by `hmax`

**MATLAB**: `02_Create_Background_Grid/CreateBackgroundGrid.m` lines 42-45 @ 19b2eb9 take the bounding box of the points and move each side out by `hmax`.
**Python**: `admesh._stages.mesh_size.build_h`.
**Substitution**: none. `build_h` moves each side of the box out by `hmax`. Before the fix it used `domain.bbox` without padding, which was a port defect.
**Behavior diff**: MATLAB pads the bounding box of the boundary points, and `build_h` pads `domain.bbox`, which the caller chooses. Before the fix, sizes at the edge of the box were wrong: at the end of a channel of length 1.06 and width 0.1 (`base=0.2`, `medial_scale=0.1`) the size was 0.2 and is now 0.026.
**Impact**: the grid is larger by `2 * hmax` in each direction. With the default spacing `base / 4` that is 8 cells. A spacing far below `hmax` costs more: on a 2 by 1 domain with `hmax=2` and a spacing of 0.0025 the grid grew from 0.32 to 4.8 million cells, the peak memory from 38 to 557 MB. Callers of the medial axis stage outside `build_h` (`triangulate(medial_method="grid")`) keep their own box.
**Tests**: `tests/test_mesh_size.py::test_build_h_gives_the_fine_size_at_the_edge_of_the_box` and `::test_build_h_samples_the_grid_of_the_matlab_driver`. The second one compares with `create_background_grid`, which `tests/test_background_grid.py` checks against MATLAB output.

## 2026-12-24 - mesh_size - `build_h` passes the signed distance to the solver

**MATLAB**: `ADmeshRoutine.m` line 228 passes the signed distance `D`, negative inside, to `09_Mesh_Size/MeshSizeFunction.m`, and line 54 there passes it to `MeshSizeIterativeSolver(h0, D, hmax, hmin, g, delta)`. The C code updates a cell when `D <= 4*hmin`, which holds for every interior cell.
**Python**: `admesh._stages.mesh_size.build_h`.
**Substitution**: none. `build_h` passed `np.abs(D)`, which was a port defect. `solve_iter` itself is unchanged.
**Behavior diff**: none since the fix. Before, the solver skipped every interior cell farther than `4*hmin` from the boundary, so a size jump in open water stayed. A depth step in a 3 by 2 basin (`base=0.2`, `g=0.2`) gave a size gradient of 4.3 on the solver grid and now gives 0.200003; the stopping rule of the solver allows 0.2004.
**Impact**: sizes in the interior can get smaller, so meshes get the same number of nodes or more.
**Tests**: `tests/test_mesh_size.py::test_build_h_limits_gradient_far_from_the_boundary`.

## 2026-12-24 - medial_axis - an empty medial axis means infinite distance

**MATLAB**: `05_Medial_Axis/MedialAxisFunction.m` line 85, `MAD = double(bwdist(MA))*abs(Y(1)-Y(2))`. `bwdist` of a mask without any true pixel is `Inf`, so `LFS/R` is limited to `hmax` and the medial term changes nothing.
**Python**: `admesh._stages.medial_axis.apply_medial_axis`.
**Substitution**: SciPy `distance_transform_edt` returns finite distances for such a mask, so Python sets the distance to `np.inf` in its own branch.
**Behavior diff**: none since the fix. Before, that branch used `hmax`, a port defect that refined the boundary of shapes without a medial axis, such as a disk. The unit disk with `h_max=0.25`, `h_min=0.05` and `medial_method="grid"` had 74 nodes and now has 55, the same mesh as without the medial term.
**Impact**: `triangulate(medial_method="grid")` and `build_h(medial_scale=...)` on shapes without a medial axis on the grid.
**Tests**: `tests/test_medial_axis.py::test_disk_without_a_medial_axis_is_not_refined` and `::test_size_follows_the_matlab_formula_where_an_axis_exists`.

## 2026-12-24 - medial_axis - thinning (difference kept)

**MATLAB**: `05_Medial_Axis/MedialAxisFunction.m` lines 82-83, `bwmorph(MA,'skel',inf)` and `bwmorph(MA,'clean',inf)`.
**Python**: `admesh._stages.medial_axis._skeletonize_zhang_suen` and `_remove_isolated`.
**Substitution**: Zhang-Suen thinning (1984) replaces `bwmorph(...,'skel',inf)`, because SciPy has no thinning function.
**Behavior diff**: the two are not equivalent. MathWorks documents that `'skel'` keeps the Euler number, so an object cannot vanish. The Python version can delete one: nothing is left of a 2 by 2 block, and 1 of 23 pixels is left of a diagonal line 2 pixels wide. The docstring of `_skeletonize_zhang_suen` claims more than that.
**Impact**: `triangulate(medial_method="grid")` and `build_h(medial_scale=...)`. In straight channels of width 0.2 to 0.4 (spacing 0.05, four directions) no axis was lost, and the mean size was 0.93 to 1.06 times the exact value. On disks the axis vanishes, which is harmless since an empty axis means infinite distance.

## 2026-12-24 - curvature - 4th-order stencil for the divergence (difference kept)

**MATLAB**: `04_Curvature_Function/CurvatureFunction.m` line 50, `divergence(X,Y,gradD.x./m,gradD.y./m)`, 2nd-order central differences over 3 cells.
**Python**: `admesh._stages.curvature.apply_curvature`.
**Substitution**: `grad_sdf`, 4th-order central differences over 5 cells, replaces `divergence`.
**Behavior diff**: more accurate on smooth shapes. On a disk of radius 0.3 with spacing 0.05 the largest curvature error is 0.4%, and 2.8% with the MATLAB formula. The direction to the boundary flips at the centreline of a channel, and both stencils read the flip as high curvature. The wider stencil reads it from further away, so channels 4 to 5 cells wide get much smaller elements than in MATLAB.
**Impact**: `build_h(curvature_scale=...)`, also through `triangulate(channel_refine=True, boundary="free")`. Mean size in straight channels with `build_h(base=0.2, curvature_scale=0.1)` and spacing 0.05, median over 8 positions of the grid. The MATLAB column is the MATLAB formula in the same Python code, not a MATLAB run:

| Channel width | Python | MATLAB formula |
|---|---|---|
| 0.10 | 0.026 | 0.027 |
| 0.15 | 0.031 | 0.034 |
| 0.20 | 0.043 | 0.168 |
| 0.25 | 0.060 | 0.170 |
| 0.30 | 0.171 | 0.170 |

A smaller `grid_delta` narrows the range of widths that is affected.

## 2026-12-24 - distance, background_grid - one grid node past the box (difference kept)

**MATLAB**: `02_Create_Background_Grid/CreateBackgroundGrid.m` line 54, `xmin:delta:xmax` stops at or before `xmax`.
**Python**: `admesh._stages.distance.eval_sdf_grid` and `admesh._stages.background_grid.create_background_grid`.
**Substitution**: `np.arange(xmin, xmax + 0.5*delta, delta)`.
**Behavior diff**: the range has one node more than in MATLAB when the last partial cell is longer than half a cell: length 1.03 with spacing 0.05 gives 21 nodes in MATLAB and 22 in Python.
**Impact**: none measured. On a grid padded by `hmax` the extra node changed the size inside the domain by at most 2e-15. For callers that do not pad, it covers the edge of the box.

## 2026-12-24 - distmesh - boundary cleanup repeats until nothing changes (difference kept)

**MATLAB**: `10_Distmesh_2d/distADMESH.m` line 221 calls `BoundaryCleanUp(P,T,C)` once.
**Python**: `admesh._stages.distmesh._boundary_cleanup` repeats the same pass until the number of triangles stays the same.
**Substitution**: a loop around the ported pass.
**Behavior diff**: removing a sliver at the boundary can expose another one. MATLAB leaves it, Python removes it. A hand-made example with 5 triangles keeps 4 in MATLAB and 2 in Python.
**Impact**: none seen on real meshes. In 100 `triangulate()` calls the step removed no triangle.

## 2026-12-24 - distmesh - the pass counter starts at 0 (difference kept)

**MATLAB**: `10_Distmesh_2d/distADMESH.m` line 88, `for k = 1:niter`, with the tests on `k` at lines 162 and 204.
**Python**: `admesh._stages.distmesh.distmesh2d_admesh` starts at `k = 0` and keeps the same tests.
**Substitution**: 0-based loop counter.
**Behavior diff**: density control runs at the 76th pass, not the 75th. The best mesh comes from the last 49 passes, not the last 50.
**Impact**: only the `PTS` path, `admesh.routine.triangulate(pts, ...)`. One of 8 test meshes changed: its minimum quality is 0.65, and 0.69 with the MATLAB count.

## 2026-12-24 - distmesh - retriangulation tolerance 0.5 (difference kept)

**MATLAB**: the driver calls `distADMESH.m` (`ADmeshRoutine.m` line 272), which sets `ttol = .01` at line 38. The older `distmesh2d.m` sets `ttol = .5`.
**Python**: `admesh._stages.distmesh.distmesh2d_admesh` uses `ttol = 0.5`.
**Substitution**: none. The port follows `distmesh2d.m`.
**Behavior diff**: Python makes a new triangulation only after larger moves of the nodes.
**Impact**: only the `PTS` path. With 0.01 the minimum quality was higher in 5 of 8 test meshes and lower in none.

## 2026-12-24 - inpaint - `lsqr` instead of a direct solution (difference kept)

**MATLAB**: `13_In_Paint_NaNs/inpaint_nans.m` line 189 solves the least-squares system with `\`.
**Python**: `admesh._stages.inpaint` uses `scipy.sparse.linalg.lsqr` with its default tolerances of 1e-6.
**Substitution**: an iterative solver replaces the direct one, because SciPy has no sparse least-squares factorization.
**Behavior diff**: depths filled into a gap differ from the direct solution by up to 4e-6 for a gap of 10 by 10 cells and 1e-4 for 40 by 40 cells, on depths of 46 to 80. That is above the reference tolerance of this repository. With `atol=btol=1e-12` the last number is 5e-11.
**Impact**: `build_h(bathymetry=...)` when the bathymetry has missing values on the grid. Too small to matter for element sizes.

## 2026-04-24 - in_polygon - semantics of `inpolygon` (stage 12)

**MATLAB**: `12_In_Polygon/` holds only the binary `InPolygon.mexmaci64`, without source.
**Python**: `admesh._stages.in_polygon.in_polygon(xq, yq, xv, yv, on_tol=1e-12)`.
**Substitution**: the port follows MATLAB's own `inpolygon`: `in` is true inside and on the boundary, `on` only on the boundary.
**Behavior diff**: a point counts as on the boundary within `on_tol`. The binary was not compared.

## 2026-04-24 - boundary - `EnforceBoundaryConditions` (stage 08)

**MATLAB**: `08_Enforce_Boundary_Conditions/EnforceBoundaryConditions.m` and `create_polygon_structure.m`.
**Python**: `admesh._stages.boundary.enforce_boundary_conditions` and `create_polygon_structure`.
**Behavior diff**: integer indices in `IB` are row-major (C order) in Python and column-major in MATLAB. Pass a boolean mask to avoid the difference.

# Porting notes

Running log of MATLAB → Python substitutions and behavior differences encountered during the port. One entry per decision; newest at top.

Template:

```
## YYYY-MM-DD - <stage> - <title>

**MATLAB**: `function(args)` in `<path>.m`
**Python**: `admesh.<module>.function(args)`
**Substitution**: <what was replaced>
**Behavior diff**: <closed-vs-open boundary, tie-break, ordering, etc.>
**Impact**: <how tests / callers are affected>
```

---

## Benchmark harness (#145)

`scripts/bench_pipeline.py` is the per-stage wall-clock harness. Monkeypatches stage entry-point callables (defensive: skips on missing) to accumulate elapsed time by stage label across measured runs. Outputs per-stage seconds + percentage of total end-to-end, with "other/unaccounted" row and JSON record for CI integration.

**MVP triangulate path (default)**: distmesh-dominated. The size-field stack (curvature/medial-axis/bathymetry/tide/mesh_size) only invokes when a `build_h` size field is composed into the call; in the default MVP path (no `size_field=` arg) it is NOT invoked. Per-stage timing shows only stages that fired; unexercised stages list 0.0 sec or are omitted. Issue #99 parallelization phases (CPU vectorize/prange, batch MP, distmesh accel, GPU) each require a before/after number from this harness for ROI justification.

**Fixtures**: tier-0 in-package (UNIT_SQUARE, L_SHAPE) always present + optional WNAT (coarse h_max=0.0135) if `tests/fixtures/fort14/adcirc_examples/wnat_test.14` exists. Tier-1 (JSON/TOML domains) skipped gracefully if absent. Warmup run (excluded, triggers Numba JIT) is non-fatal; measured runs use `time.perf_counter()` median across `--runs` iterations.

---

## 2026-06-05 - octree_grid.py - Adaptive refinement bug fix (spec 021 / issue #115)

**MATLAB**: N/A, `octree_grid.py` is new Python-only code, not a MATLAB port.
**Python**: `admesh._stages.octree_grid._build_tree_recursive`
**Bug fixed**: `_build_tree_recursive` condition `d > 2.0 * node.size` only skipped far-EXTERIOR cells. Interior cells (d < 0, negative SDF) always passed the check → entire interior subdivided to h_min → O(N²)–like leaf growth at high feature-size ratios.
**Fix**: Replace exterior-only check with local-feature-size (LFS) adaptive stopping. `lfs = max(abs(d), h_min)`, `target_h = min(lfs, h_max)`. Stop subdividing when `node.size <= target_h`. This halts interior cells at the depth appropriate for their distance to the boundary.
**Impact**: ratio=1000 build time 26.8s → 6.68s, leaf count 698,644 → 77,800. All 16 octree tests pass. `_build_tree_recursive` accepts `h_max` parameter; `build_octree` passes it through.

---

## 2026-05-25 - stage 02 - CreateBackgroundGrid

**MATLAB**: `[X,Y,delta] = CreateBackgroundGrid(PTS,hmax,hmin,res)` in `02_Create_Background_Grid/CreateBackgroundGrid.m`
**Python**: `admesh._stages.background_grid.create_background_grid(domain, h0, padding=None, res=1) -> BackgroundGrid`
**Substitution**: MATLAB `vertcat(PTS.Points{:})` + min/max → `domain.bbox`. `meshgrid(xmin:delta:xmax, ...)` → `np.arange(xmin, xmax + 0.5*delta, delta)` + `np.meshgrid(..., indexing="xy")`. The bare `[X,Y,delta]` tuple is packaged as a frozen `BackgroundGrid` (fields `X`, `Y`, `delta`, `bbox`).
**Behavior diff**: MATLAB pads the box by `hmax`; this signature carries no separate coarse size, so `padding` defaults to `h0` (one cell) and is overridable. Spacing maps `hmin → h0`, so `delta = h0 / res`. The `arange` half-open upper bound `xmax + 0.5*delta` reproduces MATLAB colon inclusivity and matches `eval_sdf_grid`.
**Impact**: New callable surface only; routine.py still builds its grid via `eval_sdf_grid` (delegation deferred to a MATLAB-equipped parity run per spec 013 FR-013-5). `tests/test_background_grid.py` locks five property/contract tests now; the `atol=1e-10` MATLAB-fixture parity test stays `xfail(strict)` until the stage-02 fixture is exported (spec 013 T-013-B5). Shim `admesh/background_grid.py` re-exports both new names.

---

## Issue #11 - Ring sorting by signed area (2026-04-26)

**Fix**: `_derive_boundary_segments()` sorts rings by **signed area** (shoelace formula) instead of **node count**.

**Rationale**: Multiply-connected domains (e.g., WNAT with interior Gulf of Mexico coastline) have interior coastlines with **more nodes** than outer ocean boundary due to refinement. Sorting by node count incorrectly identified interior ring as outer boundary, causing domain bbox shrinkage and `triangulate()` failure.

**Behavior change**:
- **Before**: `rings.sort(key=len, reverse=True)`, longest ring (by node count) becomes outer
- **After**: `rings.sort(key=lambda ring: _ring_area(ring, nodes), reverse=True)`, largest ring (by signed area) becomes outer

**Impact**:
- `Domain.from_mesh(src)` recovers multiply-connected domains
- WNAT test fixture bbox matches source to within `1e-9` tolerance
- Ring ordering is **canonical** and independent of mesh node sampling
- No change to faithful-port modules; only `admesh/api.py`

**Alignment with MATLAB**: MATLAB original uses area-based sorting; this fix aligns Python port with reference implementation.

---

## v0.2 - Domain API consolidation (2026-04-26)

**Removed from public API:**
- `admesh.domain_from_polygon(rings, *, pfix, bc_segments)`: Shapely-based polygon→SDF builder
- `admesh.domain_from_sdf(sdf, bbox, *, pfix, pts, bc_segments)`: SDF callable + bbox wrapper

**Rationale:** File-based domain loading (TOML/JSON/fort.14) and the registry are the canonical entry points. Storing domain definitions as files enables version control, reproducibility, and registry integration.

**Migration:**
- Polygon domains → serialize to JSON/TOML once; reload via `load_domain_from_json()` or `load_domain_from_toml()`
- Custom SDF domains → construct `Domain(sdf=callable, bbox=(...))` directly (dataclass still exported)
- See `docs/DOMAIN_IO.md` for code examples

**Internal:** `_shapely_sdf` and `_domain_from_polygon` moved to `admesh/loaders.py` as private helpers for file-loader internals. Tests that require in-memory polygon→Domain conversion import `_domain_from_polygon` from `admesh.loaders`.

---

## v1 Pythonic layer (2026-04-25)

Pythonic API + ADCIRC fort.14 I/O surface in `admesh/api.py`, `admesh/fort14.py`, `admesh/boundary_types.py`, `admesh/size_field.py`, `admesh/viz.py`. **Strictly additive** over 13 faithful-port stage modules, Constitution Principle I unbroken. See spec `specs/001-pythonize-and-fort14-integration/` for full surface contract.

### `domain_from_polygon`: Shapely-based SDF

**Python**: `admesh.api.domain_from_polygon(rings, *, pfix=None, bc_segments=())` builds `Domain` whose `sdf` is constructed from Shapely `Polygon`. Distance to `polygon.boundary` LineString gives `|d|`; `prepared.contains(point)` flips sign for interior points.

**Substitution**: replaces ad-hoc `inpolygon` + per-edge distance loops. Shapely already transitive dependency; no new install graph cost.

**Behavior diff**: Shapely uses GEOS under the hood; tie behaviour on boundary is "point on boundary returns distance 0 with sign 0", matching `d = 0` boundary convention.

**Impact**: callers can omit explicit fixed-point lists for simple polygon domains; bbox auto-derived from outer ring extent.

### `Mesh.plot()`: lazy matplotlib import

**Python**: `admesh.viz.plot_mesh` imported only when `Mesh.plot()` called, not at module-import time. `pyproject.toml` `[viz]` extra (`matplotlib>=3.7`) is opt-in.

**Substitution**: keeps `import admesh` cheap (no matplotlib backend init) and lets headless/CI environments use package without display dependency. On `ImportError`, re-raises with message naming `admesh2D[viz]` extra.

**Behavior diff**: none vs. raw `matplotlib.pyplot.triplot`; helper adds boundary-segment coloring (per `BoundaryType`) and sets `aspect='equal'` by default.

### fort.14 I/O: convention isolation at the boundary

**Python**: `admesh.fort14.{read_fort14, write_fort14}` are the **only** code path that knows about ADCIRC's 1-based node IDs and positive-down depth convention. Every internal `Mesh` is 0-based and stores bathymetry as elevation (positive-up). Conversions:
- `node_id_disk = node_id_internal + 1`
- `depth_disk = -elevation_internal`

**Behavior diff**: `Mesh.bathymetry` of all-zeros round-trips as `None`. Real bathymetry round-trips bit-for-bit within writer's `precision=` (default 10 decimal places).

### fort.14 I/O: weir, pipe and periodic boundaries

**ADCIRC**: the land rows of some boundary types carry more than the node id. The order below is the order in which `src/mesh.F` reads them at ADCIRC commit [`452678ad`](https://github.com/adcirc/adcirc/blob/452678ad5fe5e7657b79e333820833a17b316328/src/mesh.F).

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

**Python**: `admesh.size_field.compose_size_field(builtins, user_contribs, combine, hmin, hmax)` composes `(N, 2) -> (N,)` callable. Phase 1 (built-ins) **always** uses `np.minimum.reduce` regardless of `combine`, Constitution Principle I. Phase 2 (user contributions) combined via caller's chosen reduction.

**Behavior diff**: invalid user-contribution outputs (NaN, ≤ 0, out of `[hmin, hmax]`) are clamped with `UserWarning`. More lenient than faithful-port path.

---

## 2026-04-25 - quad_prep - leg-not-hypotenuse `h` scaling (spec-004)

**MATLAB**: n/a, new module (spec-004), not a port.
**Python**: `quadmesh.quad_prep.smooth_for_quadrangulation` (moved from ADMESH to QuADMESH, ADR-002), specifically per-element scale `sigma_k = h(centroid) / sqrt(2)`.
**Substitution**: For right-isoceles target with legs `L` and hypotenuse `L * sqrt(2)`, user-supplied size field `h` is interpreted as desired **leg** length. So `sigma_k = h / sqrt(2)`. Rationale: after downstream tri-to-quad fusion, each pair of right-isoceles triangles fuses along shared hypotenuse, and resulting quad inherits **leg** as its edge length.
**Behavior diff**: None, no MATLAB analog. Convention documented per Constitution Principle II so choice is auditable. Validated via SC-003 (Pearson r ≥ 0.8 between leg lengths and `h(centroid)`).
**Impact**: Callers passing OceanMesh2D-style mesh-size function get expected behavior: triangle legs (and downstream quad edges) track `h` directly, no `sqrt(2)` rescaling needed.

## 2026-04-25 - quality - `right_iso_quality` companion metric

**MATLAB**: n/a, additive (not a port). Original `MeshQuality.m` measures equilateral-ness only.
**Python**: `admesh.quality.right_iso_quality`. Right-isoceles deviation score in `[0, 1]` per spec-004 FR-006. Per-element score = product of three terms: leg-equality, right-angle-fit, hypotenuse-fit. Mesh score = unweighted mean. Constitutionally additive: existing `mesh_quality` (equilateral target) **not** modified (Principle I).
**Behavior diff**: None to MATLAB (no analog). Metric documented in public-api.md contract. ADMESH distmesh output typically scores ~1.0 on `mesh_quality` and ~0.5 on `right_iso_quality`; spec-004 smoother trades former for latter (validated on Block_O.14: 0.977 → 0.923 for `mesh_quality`, 0.498 → 0.686 for `right_iso_quality`).
**Impact**: Downstream consumers running tri-to-quad fusion have quality metric meaningfully scoring mesh suitability.

## 2026-06-08 - background_grid - stage-02 grid construction (#78, spec 012)

**MATLAB**: `02_Create_Background_Grid/CreateBackgroundGrid.m` @ 19b2eb9, `[X,Y,delta] = CreateBackgroundGrid(PTS,hmax,hmin,res)`. Bbox padded by `hmax` each side; `delta = (1/res)*hmin`; grid `meshgrid(xmin:delta:xmax, ymin:delta:ymax)`.
**Python**: `admesh._stages.background_grid.create_background_grid(domain, h0, padding=None, res=1)` returns frozen `BackgroundGrid(X, Y, delta, bbox)`.

**Substitutions / behavior diffs**:
- `hmin` role → `h0` (grid spacing); `delta = h0/res` matches `(1/res)*hmin`.
- `hmax` pad → `padding` kwarg, default `h0`. The MATLAB signature carries a separate coarse `hmax`; this port has no second size in scope, so one cell (`h0`) of pad is the faithful minimum. A caller wanting MATLAB parity passes `padding=hmax`.
- MATLAB colon `xmin:delta:xmax` (inclusive, stops at the largest `xmin+k*delta <= xmax`) → NumPy `np.arange(xmin, xmax + 0.5*delta, delta)`. The `0.5*delta` upper-bound guard absorbs float rounding so the terminal `~xmax` node is retained. Edge case: when `(xmax-xmin)/delta` lands near an integer, the half-open arange can keep one node the colon would also keep, counts match for the unit-square fixture (13×13 at h0=0.1).
- `meshgrid(..., indexing="xy")` keeps MATLAB column-major X-along-columns layout; `(X, Y)` align with `eval_sdf_grid` for the same bbox+delta.

**Parity status (RESOLVED 2026-06-09, #78)**: all 6 `tests/test_background_grid.py` tests pass, including bit-exact MATLAB parity (`test_matlab_parity_unit_square`, `atol=1e-10`). Fixture `tests/fixtures/matlab/background_grid_unit_square.npz` generated by running the stage-02 target of `scripts/export_matlab_fixtures.m` under **GNU Octave 8.4**; the archived MATLAB source `src/matlab/admesh_library/02_Create_Background_Grid/CreateBackgroundGrid.m` runs unmodified in Octave. Port vs Octave reference agree to `max|ΔX| = 4.4e-16` (float epsilon, NumPy `arange` and the Octave/MATLAB colon emit identical doubles for the unit-square grid). `xfail(strict)` removed.
- **Exporter bug fixed in the same change**: the stage-02 `PTS_sq` used the `[0,1]²` square, but the Python `UNIT_SQUARE` domain it mirrors is the centered `[-0.5,0.5]²` (bbox `(-0.5,-0.5,0.5,0.5)`). Corrected `PTS_sq` to the centered corners so the regenerated fixture matches `create_background_grid(UNIT_SQUARE, 0.1)`.
- **Regen**: `octave --no-gui scripts/export_matlab_fixtures.m` (stage-02 block) → `.mat`; `scipy.io.loadmat` → `np.savez` to the `.npz` the test loads. MATLAB and Octave both regenerate it identically.

## 2026-06-13 - octree adaptive background grid (spec 029, additive)

**MATLAB**: n/a, no MATLAB origin. Additive accelerator, faithful to the *quadtree concept* (Samet 1990), not to any ported source. Constitution Principle I untouched: locked `background_grid.py` (uniform stage-02) stays the default.
**Python**: `admesh.octree`, struct-of-arrays vectorized quadtree. `build_octree(domain, *, h_min, h_max, oracle, …) -> Octree`; `leaf_graph`, `locate`, `interpolate` (nearest-leaf), `interpolate_smooth` (IDW), `octree_size_field(domain, oracle, *, h_min, h_max, g=0.2, gradient_limit=True)`. Wired via `triangulate(background="octree")`.

**Design decisions (spec-029 §2b/§2c, evidence-driven)**:
- **Storage**: parallel arrays (`cx,cy,size,depth,ix,iy`), integer cell coords + `(depth,ix,iy)` dict for Samet neighbor finding. No per-cell objects. Chosen over the object-tree (slow) and the flat-list branch (O(N²) `leaf_graph` defect).
- **Build**: level-synchronous, oracle called once per depth level on all active centers (batched), not per cell. On the ENPAC domain (2 ms/pt SDF) this cut oracle evals from ~29k (per-cell) to ~1k (batched).
- **Language**: pure NumPy. Measured: octree machinery is sub-second to 393k leaves; build cost is dominated by the size oracle (SDF), itself NumPy/scipy; a native rewrite would optimize the already-free layer. Numba/native stay dormant escape hatches (spec-023).
- **Gradation**: leaf-graph relaxation enforces `|h_i − h_j| ≤ g·dist` (ADMESH grading), mirroring the mesh_size.py gradient-limit concept on the irregular leaf graph.
- **Interpolation**: nearest-leaf stairstep gave SC-005 fidelity 0.076·h_max (> 0.05 gate); IDW blend over leaf + edge neighbors → 0.0296·h_max (PASS).

**Behavior diff**: `background="uniform"` (default) is byte-identical to prior behavior. `background="octree"` reproduces uniform meshes on flat size fields and matches/exceeds quality on graded fields (benchmarks/results/octree_benchmark.md).

## 2026-06-13 - inpaint_nans 1-D Laplacian column alignment (stage 13, #155)

**MATLAB**: `01_ADMESH_Library/.../inpaint_nans.m` method 0, 1-D branch (lines 109–125), builds the `[1 -2 1]` second-difference operator with row/column/value triples in matching per-row order.
**Python**: `admesh._stages.inpaint._inpaint_nans_method_0`, `if m == 1 or n == 1` branch.

**Behavior diff (port artifact, fixed)**: the COO `cols` array was assembled column-grouped (`np.concatenate([work-1, work, work+1])`) while `rows`/`data` were interleaved per-row (`np.repeat(arange(nw),3)` / `np.tile([1,-2,1],nw)`). COO maps triple `k → (rows[k], cols[k], data[k])`, so the stencil only landed on the right columns when `work` was perfectly consecutive; any gap between NaN clusters scattered the `[1,-2,1]` coefficients into wrong columns → silently-wrong inpaint on non-contiguous interior NaNs. The sibling 2-D branch already built `cols` interleaved (`np.column_stack([...]).ravel()`); the fix mirrors it. Moves the port *toward* MATLAB fidelity (the MATLAB original is correct). A linear ramp cannot expose the defect (it lies in the operator's null space); `tests/test_inpaint.py::test_inpaint_1d_noncontiguous_nans_regression` compares against an independent clean-room del² oracle on quadratic/cubic/sine fields (buggy diverged O(100), fixed matches to ~1e-10).

## 2026-10-01 - #206 housekeeping (Principle I justification)

Lint cleanup in three locked stages. Each edit removes a dead Python local or import, or silences a lint rule. No numerical path changes. The stage tests (`tests/test_distmesh.py`, `tests/test_distmesh_admesh.py`, `tests/test_inpaint.py`, `tests/test_curvature.py`) and the full suite pass unchanged.

- **`_stages/distmesh.py`: dead `N = len(p)` removed.** MATLAB `10_Distmesh_2d/distmesh2d.m` line 63 reads `N = size(p,1); % number of nodes`, and MATLAB uses `N` to build `in = ((nC+1):N)';`. The Python port never read its `N`, because it takes array lengths where it needs them.
- **`_stages/distmesh.py`: duplicate `from dataclasses import dataclass` removed** above `MeshOutput`. The same import is already at the top of the module. This is a Python-only edit with no MATLAB counterpart.
- **`_stages/inpaint.py`: dead `nan_count = len(nan_list)` removed** from `_identify_neighbors`. MATLAB `13_In_Paint_NaNs/inpaint_nans.m` (subfunction `identify_neighbors`) reads `nan_count=size(nan_list,1);`. MATLAB uses it to preallocate `nn=zeros(nan_count*talk_count,2);` and to step the fill loop. The Python port builds the same candidate set by broadcasting, so the count was unused.
- **`_stages/curvature.py`: `# noqa: E741` on `I = np.abs(D) <= 2.0 * hmin`.** MATLAB `04_Curvature_Function/CurvatureFunction.m` line 53 reads `I = abs(D) <= 2*hmin;`. The name `I` is kept for line-by-line fidelity, and a one-line comment records why.

## 2026-11-03 - Boundary relaxation (`triangulate(boundary=...)`), API layer, not a MATLAB port

`src/admesh/boundary_relax.py` and the `boundary` argument of `admesh.triangulate` are additive API-layer code. They have no MATLAB counterpart, and no `_stages/` module changed. The 13 locked stages are untouched.

- **What it does.** With `boundary="fixed"` (default), each polygon ring (`Domain.pts`, or `boundary_polygon` on a faithful-port domain) is discretized by a 1D Persson-Strang relaxation along arc length. Spacing follows the size field. All original vertices are pinned in the 1D relaxation, so it only fills the gaps between them. Original vertices and the relaxed nodes enter `pfix`, so the 2D solver never moves them. A post-pass then removes every free node with `|fd| < 0.5 h`, re-triangulates with SciPy Delaunay (keeping triangles whose centroid has `fd < 0`, dropping zero-area triangles on collinear ring runs, re-inserting ring nodes qhull omits on hull edges), and runs `fixmesh`. The boundary nodes of the output are exactly the ring nodes. Ring nodes are matched with a `1e-9` tolerance: the solver leaves about `1e-16` round-off on pinned nodes, and an earlier exact `==` compare dropped them.
- **Why.** In the free path the solver snaps free nodes onto the boundary beside pinned seeds. Its crowding guard only drops nodes within `1e-3 h0` of fixed points, which leaves slivers there.
- **Behavior diff.** `boundary="free"` reproduces the previous output (per-edge `_seed_boundary_1d` seeds). `boundary="slide"` raises `ValueError` (deferred pending benchmark). Domains without a polygon ring behave like `"free"`.
- **Known limits.** Polygon vertices closer together than `h` all stay as nodes. Hole rings come from `Domain.holes`, which the TOML, JSON and fort.14 loaders fill.
- **Lessons.**
  - Never compare solver output to pinned input with `==`. The solver leaves about `1e-16` round-off on pinned nodes. The first fixed-mode post-pass used `d_ring == 0.0` and dropped 3 to 4 ring nodes per mesh. Match pinned nodes with a tolerance (`1e-9` here).
  - Do not add a function-local `import warnings` inside `triangulate`. It shadows the module import for the whole function body and raises `UnboundLocalError` on an earlier `warnings.warn` call.

## 2026-12-24 - mesh_size - `build_h` pads the background grid by `hmax`

**MATLAB**: `02_Create_Background_Grid/CreateBackgroundGrid.m` lines 42-45 @ 19b2eb9 take the bounding box of the points and move each side out by `hmax`.
**Python**: `admesh._stages.mesh_size.build_h`.
**Substitution**: none. `build_h` used `domain.bbox` without padding, which was a port defect. It now moves each side out by `hmax`.
**Behavior diff**: before the fix, the outermost grid lines lay on the domain boundary. The solver never updates the outermost cells, the curvature and medial axis terms use one-sided differences there, and a point past the last grid line got `hmax`. In a channel of length 1.06 and width 0.1 (`base=0.2`, `medial_scale=0.1`) the size at the end was 0.2, and 0.025 a little further in. It is now 0.026 at the end. The grid box differs from MATLAB in one respect: MATLAB pads the bounding box of the boundary points, and `build_h` pads `domain.bbox`, which the caller chooses.
**Impact**: every size field made by `build_h` with at least one active term changes near the edge of the box, and so do its meshes. The grid is larger by `2 * hmax` in each direction. With the default spacing `base / 4` that is 8 cells. A spacing far below `hmax` costs more: on a 2 by 1 domain with `hmax=2` and a spacing of 0.0025 the grid grew from 0.32 to 4.8 million cells, the peak memory from 38 to 557 MB. Callers of the medial axis stage outside `build_h` (`triangulate(medial_method="grid")`) keep their own box.
**Tests**: `tests/test_mesh_size.py::test_build_h_gives_the_fine_size_at_the_edge_of_the_box` and `::test_build_h_samples_the_grid_of_the_matlab_driver`. The second one compares with `create_background_grid`, which `tests/test_background_grid.py` checks against a MATLAB file.

## 2026-12-24 - mesh_size - `build_h` passes the signed distance to the solver

**MATLAB**: `ADmeshRoutine.m` line 228 passes the signed distance `D`, negative inside, to `09_Mesh_Size/MeshSizeFunction.m`, and line 54 there passes it to `MeshSizeIterativeSolver(h0, D, hmax, hmin, g, delta)`. The C code updates a cell when `D <= 4*hmin`, which holds for every interior cell.
**Python**: `admesh._stages.mesh_size.build_h`.
**Substitution**: none. `build_h` passed `np.abs(D)`, which was a port defect. `solve_iter` itself is unchanged.
**Behavior diff**: with `np.abs(D)` the solver skipped every interior cell farther than `4*hmin` from the boundary, so a size jump in open water stayed. A depth step in a 3 by 2 basin (`base=0.2`, `g=0.2`) gave a size gradient of 4.3 on the solver grid. It is now 0.200003, and the stopping rule of the solver allows 0.2004. Both numbers are the upwind gradient of the C code at the grid nodes inside the domain.
**Impact**: every size field made by `build_h` with an active term can change in the interior. Sizes never increase, so meshes get the same number of nodes or more.
**Tests**: `tests/test_mesh_size.py::test_build_h_limits_gradient_far_from_the_boundary`.

## 2026-12-24 - medial_axis - an empty medial axis means infinite distance

**MATLAB**: `05_Medial_Axis/MedialAxisFunction.m` line 85, `MAD = double(bwdist(MA))*abs(Y(1)-Y(2))`. `bwdist` of a mask without any true pixel is `Inf`, so `LFS/R` is limited to `hmax` and the medial term changes nothing.
**Python**: `admesh._stages.medial_axis.apply_medial_axis`.
**Substitution**: SciPy `distance_transform_edt` returns finite distances for such a mask, so Python needs its own branch. That branch used `hmax` as the distance, which was a port defect. It now uses `np.inf`.
**Behavior diff**: with `hmax` as the distance, the size near the boundary became `hmax/R`, or `hmin` if that is larger, on every shape without a medial axis. A disk is one: thinning and the removal of isolated pixels leave nothing of its centre. The unit disk with `h_max=0.25`, `h_min=0.05` and `medial_method="grid"` had 74 nodes. It now has 55, the same mesh as without the medial term.
**Impact**: `triangulate(medial_method="grid")` and `build_h(medial_scale=...)` on shapes without a medial axis on the grid. Shapes with an axis do not use this branch: a square and an L shape keep their meshes (112 and 169 nodes).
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

Before `build_h` padded its grid, the sizes at widths 0.20 and 0.25 were 0.173 and 0.179. Matching the MATLAB driver on padding therefore made this difference visible. A smaller `grid_delta` narrows the range of widths that is affected.

## 2026-12-24 - distance, background_grid - one grid node past the box (difference kept)

**MATLAB**: `02_Create_Background_Grid/CreateBackgroundGrid.m` line 54, `xmin:delta:xmax` stops at or before `xmax`.
**Python**: `admesh._stages.distance.eval_sdf_grid` and `admesh._stages.background_grid.create_background_grid`.
**Substitution**: `np.arange(xmin, xmax + 0.5*delta, delta)`.
**Behavior diff**: this corrects the stage 02 entry of 2026-06-08, which says that the range equals the MATLAB one. It has one node more when the last partial cell is longer than half a cell: length 1.03 with spacing 0.05 gives 21 nodes in MATLAB and 22 in Python.
**Impact**: none measured. On a grid padded by `hmax` the extra node changed the size inside the domain by at most 2e-15. It is useful for callers that do not pad, because it covers the edge of the box.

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

# Changelog

All notable changes to this project will be documented in this file.

## [Unreleased]

### Added

- Lines inside the mesh (#186): `Domain.from_polygon(outline, constraints=[line, ...])` makes channels, levees and other lines into mesh edges. `Mesh.constraints` lists their nodes. With an `h_min`, tight bends get smaller elements. See [Lines inside the mesh](docs/lines-inside-the-mesh.md).
- Raw coastlines: `triangulate(simplify="auto")` fits the coast to the element size before meshing. Channels, spits and islands too small for an element are left out, straits between larger waters stay open, and the coast gets about one point per element.

- Smaller elements in shallow water: `triangulate(domain, shallow=(0.88, 200))` multiplies the sizes by 0.88 at the shore and by 1 where the water is 200 deep or deeper. The depths come from `Domain.bathymetry`. In a test with the M2 tide, with the same number of nodes, the error was 9 % smaller.

### Changed
- **New mesh generator.** `triangulate` now triangulates once and then moves only the nodes that are not in place yet. At the end it repairs flat triangles and corners. Meshes differ from those of 1.3.0. In the evals in `benchmarks/evals`, a mesh of 1.15 million nodes takes about 6 seconds instead of 296. For the generator of 1.3.0, pass `solver="classic"`. That one also still runs without Numba, with `boundary="free"`, and where the outline crosses itself.
- `solver="classic"` is faster on meshes of 2,000 points and more, because it now has its own Delaunay triangulation for the solver loop (#216). On the Western North Atlantic test domain with `boundary="fixed"`, the time fell from 6.7 to 3.5 seconds for 5,000 nodes, from 136 to 35 seconds for 98,000, and from 21 to 7 minutes for a million. The first large mesh after an installation takes about 6 seconds more, once, to compile.
- Those meshes can differ slightly from the ones of 1.3.0. Quality and the number of elements stay about the same. Set `ADMESH_DELAUNAY=scipy` in the environment to get the mesh of 1.3.0. Smaller meshes do not change.

## [1.3.0] - 2026-12-24

### What you must do
Do these steps with 1.3.0 installed. 1.2.0 does not have the new names in them.
- **Old `.msh` files with depths.** `.msh` files now hold [depth](https://github.com/domattioli/ADMESH/blob/main/docs/api/io.md#depth), positive down, like `fort.14` and CHILmesh. ADMESH 1.2.0 and earlier wrote elevation, the opposite sign. Read those files with `read_msh(path, z="elevation")`. Without the argument, `read_msh` reads depth and warns about a file that does not say its sign. `Mesh.bathymetry` is still elevation, positive up. Other programs that read `.msh` files from ADMESH now get the opposite sign.
- **New `.msh` files in an old ADMESH.** Do not read `.msh` files from 1.3.0 with 1.2.0 or earlier: the boundary codes and the sign of the depths come out wrong.
- **`fort.14` files with depth 0.** In 1.2.0 and earlier, `triangulate()` returned no depths, so the file of a new mesh has depth 0 at every node unless you set `Mesh.bathymetry`. Check old files.
- **Boundary sections to repair.** In 1.2.0 and earlier, `triangulate()` could write the boundary node numbers of the old mesh into the new one, usually when the new mesh was finer. This concerns domains from `Domain.from_mesh` or a registry name. The fault did not touch nodes and triangles, so [converting](https://github.com/domattioli/ADMESH/blob/main/docs/api/io.md#files-from-admesh-120-and-earlier) the file repairs it. If `read_fort14` refuses the file, which can happen with files from 0.6.1 and earlier, make the mesh again.
- **Boundary code 0 for the coast.** ADCIRC defines 0 as mainland and 1 as island. `triangulate()` now gives the outer coast code 0 (before: 1); islands keep code 1. Every ring now repeats its first node as its last node. The new codes do not change nodes and triangles, or segments that you declare in `Domain.bc_segments`. ADCIRC gives both codes the same walls, and old `fort.14` files still load. [Convert](https://github.com/domattioli/ADMESH/blob/main/docs/api/io.md#files-from-admesh-120-and-earlier) an old file before you add an open boundary to it, or before you use it with ADMESH+, adcircpy, pyschism, OCSMesh or SCHISM with WWM.
- **Code that must change.**
  - If it joins the last node of a segment to the first, for example with `np.roll`, drop the repeated node first.
  - Find open ocean with `segment.is_open`, not `bc_type == BoundaryType.OPEN`: code 0 is also the coast.
  - `BoundaryType.MAINLAND` keeps its value 1, which ADCIRC uses for islands. For a coast use `OUTER_COAST` (0).
- **Old meshes at large coordinates such as UTM.** Make them again with 1.3.0. Nodes could be lost, triangles could overlap, and with `boundary="free"` or a domain from `Domain.from_mesh` boundary nodes could miss the outline.

### Changed behaviour
- A mesh made from another mesh or from a `fort.14` file has the depths of its source, interpolated linearly.
- `write_fort14` warns when `Mesh.bathymetry` is not set. The writers and `triangulate` warn about NaN or infinite depths.
- `write_fort14` and `write_msh` write 10 decimals instead of 6. They raise a `ValueError` when a triangle or a boundary segment names a node that does not exist.
- `.msh` labels: a coast with code 0 is `land`, an island with code 1 `island_slip` (was `mainland`). Old labels are read as before.
- `Domain.from_mesh(mesh).bc_segments` has code 0 on the coast and 1 on islands. `print(mesh)` calls them `LAND` and `ISLAND`.
- `Domain.from_mesh`, `load_domain_from_fort14` and `write_msh` warn when they drop the data of weirs, pipes and periodic boundaries.
- `triangulate` raises a `ValueError` for invalid sizes (also `h_max=0`), `initial_points`, `Domain.pfix` and `quality_gate`. It warns when `h_min` is above `h_max` or the bounding box does not hold the outline. The quality gate is a check of the finished mesh: smallest quality 0.30 and mean quality 0.60 by default. `quality_gate=None` turns it off.
- `boundary="free"` warns when triangles reach across a gap narrower than the elements, and when the mesh covers less than 75 % of the domain.
- `boundary="fixed"`, the default, keeps every `Domain.pfix` point that lies in the domain. The quality gate can therefore raise where it passed before.
- An `h_max` too large for the domain gives a coarse mesh with `boundary="fixed"`, which the quality gate can refuse, and a `ValueError` with `boundary="free"`.
- `read_fort14` raises `Fort14ParseError` for NaN or infinite coordinates, an element that names a node twice, and a count too large for the memory (was `MemoryError`).
- `read_msh` refuses NaN and infinite x and y, warns about cells that it skips, and raises `GmshParseError` when a file has surface cells but no 3-node triangle.
- `balance_valence_triangles` flips fewer edges: no flip lowers the smallest quality, adds a triangle with a quality below 0.3, or removes an edge of a boundary segment. `BalanceConfig(quality_gate=0.05)` gives the old gate; the default is now `None`.
- Invalid sizes (NaN, infinite, zero or negative) from `size_field` or `user_contribs` become `h_max`, with a warning. Exception: with `h_min` set, zero and negative sizes from `user_contribs` become `h_min`.
- In `compose_size_field` with neither `hmin` nor `hmax`, invalid sizes from `user_contribs` become infinity ("no limit here"), not 1.0.
- Most errors in a domain file raise a `ValueError` that names the ring. If the registry cannot be reached, a `RegistryUnavailableError` is raised. The registry token is no longer sent on to a redirect address.

### Added
- `admesh.quality_measures(nodes, elements)` gives the skew quality and the scaled Jacobian of each triangle. `print` shows minimum, median, mean, the share below 0.3 and the number of broken triangles. Other mesh tools report the same two measures. `mesh_quality`, `Mesh.quality` and `quality_gate` do not change; `print(mesh)` now names their measure: 2 x inradius / circumradius.
- `Domain.from_polygon(rings)` builds a domain from coordinates in memory: the outline first, then one ring per island.
- `admesh.mesh_boundaries(nodes, elements)` returns the closed boundary rings of a triangle mesh with their ADCIRC codes.
- `triangulate(gradation=0.1)` lets element sizes change by at most 0.1 over a distance of 1. It acts on `size_field`, `user_contribs` and `medial_method`. `channel_refine` and `background="octree"` always have such a limit, 0.2 by default; `gradation` replaces it.
- `BalanceConfig(relax=True)` also moves the nodes around a flipped edge, so more flips keep the quality. `triangulate(balance_valence=True)` applies it to the finished mesh.
- `BoundaryType` names `OUTER_COAST` (0), `ISLAND_FREE_SLIP` (1), `ISLAND_NO_SLIP` (11) and `OUTER_COAST_NATURAL` (20). The old names stay.
- `read_fort14` and `write_fort14` keep the data of weirs (IBTYPE 3, 13, 23, 4, 24, 64), pipes (5, 25) and periodic boundaries (94), in the new `BoundarySegment` fields `back_nodes`, `heights` and `coeffs`. NVEL includes the paired nodes of weirs and pipes. A row that lacks a column gives a warning, and its segment keeps the node ids only.
- The browser app can draw a domain with islands, mesh it, and download the mesh as `fort.14` or `.msh`, or the domain as JSON (#242).
- `admesh.description` builds a mesh and `fort.14` from a [JSON description](https://github.com/domattioli/ADMESH/blob/main/docs/domain-description.md) of a coastal shape (#241).
- `admesh.viz.to_chilmesh` passes on depths and boundary segments. The `viz` extra accepts CHILmesh 2.

### Changed meshes
The mesh can differ from before for:
- Builds with the C++ extension, such as the Linux and macOS wheels of 1.2.0. They now give the mesh of builds without it (#247).
- Domains at large coordinates such as UTM.
- Domains with several separate parts. `Domain.from_mesh` keeps every part, and the bounding box covers every ring.
- `size_field` or `user_contribs` finer than `h_max`. Elements were larger than asked for, for example 4 times with a size of 0.2 and `h_max=1`, so the same script now gives more of them. If the smallest size needs too much memory, a larger one is used and a warning names both.
- `h_min` without `h_max`. It refined the boundary; now it is only a lower bound. For small elements at the boundary give a `size_field`.
- `medial_method`. `"octree"` and `"vdt"` refine narrow channels that they missed, and `"octree"` no longer refines wide round or square domains too much. Apart from rounding, `"vdt"` no longer depends on the unit of length. `"grid"` no longer refines the boundary of shapes without a medial axis, such as a disk. Without `h_max` all three work in any unit. With `"vdt"`, channels narrower than 0.3 times `h_max` can still keep coarse spots.
- `channel_refine=True`. A shape without narrow channels or corners is no longer refined everywhere: with `boundary="free"` a disk of radius 1 with `h_max=0.2` has 88 nodes instead of about 3700.
- `build_h`, which `channel_refine` uses with `boundary="free"`. It limits the size gradient in the whole interior, not only near the boundary: a depth step in open water gives a gradual change of size and more nodes. It pads its grid by `hmax` on every side, so a grid spacing far below `hmax` needs more memory. With `curvature_scale`, channels 4 to 5 grid cells wide get elements 3 to 4 times smaller than the MATLAB formula gives ([porting notes](https://github.com/domattioli/ADMESH/blob/main/docs/PORTING_NOTES.md)).
- `simplify`, slightly.
- `background="octree"`. Points on the far edge of the box got a wrong size.

### Faster
- `triangulate` is 1.65 to 2.5 times as fast on the Western North Atlantic test mesh (#216) and needs far less memory on large outlines. The fast loop gives the same mesh, bit for bit, as the reference loop (`ADMESH_ACCEL=0`).
- `limit_gradient`, `channel_refine` and `background="octree"` are much faster when a small size lies in a large box.

### Fixed
- `read_fort14` reads files that end after their elements, without a boundary section, and warns. The boundaries come from the edges of the mesh: coast 0, island 1. A file that ends inside its nodes, its elements or a boundary it has announced is still an error.
- `read_fort14` accepts any integers as element ids, with a warning, and node numbers, counts and boundary codes written as `12.000000`. The code of an open boundary in that form was read as 0. The mesh numbers its elements in the order of the file, as before.
- The source package installs on a computer that has Eigen but no working C++ compiler. The build stopped there.
- When all `initial_points` lie outside the domain, the error of `triangulate` names them.
- `.msh` files hold the closing edge of each boundary ring, and keep boundary codes, open and land blocks, and node order.
- `balance_valence_triangles` no longer returns clockwise, overlapping or duplicate triangles. An unused last node no longer raises `IndexError`.
- Valence functions treat every node on the rim as a boundary node, also when no segment names it.
- Boundary rings that touch at a single node no longer depend on the node numbering.
- A `simplify` tolerance larger than an island no longer fails. Islands behind a cape that it cuts off are dropped with a warning.
- `import admesh` works on a read-only file system. It raised `RuntimeError: cannot cache function '_solve_iter_nb'`.
- `limit_gradient` no longer runs forever on NaN or infinity. NaN raises a `ValueError`.
- `combine=np.maximum.reduce` works with `user_contribs`.
- An `on_iter` callback that writes into its arrays no longer changes the mesh.
- `read_fort14` skips blank lines and accepts Fortran `D` exponents. Mesh files that are not UTF-8 load. `fort.14` domains accept clockwise elements. TOML domains use every fixed-point table.
- `triangulate_batch([])` returns an empty list. `Mesh.equals` is `False` for an object that is not a mesh, and treats two NaN depths as equal.
- Browser app: downloads have the name of the mesh on show, and example edge lengths no longer carry over to other domains.

## [1.2.0] - 2026-12-10

### Fixed
- #240: `triangulate(channel_refine=True)` no longer depends on 1e-15 noise in the boundary coordinates. The channel size field snaps to a power-of-two lattice, uses a medial term with grid spacing `h_min/2`, then `limit_gradient(g=0.2)`. Square, 200 vertices per side, noise 1e-15, `h_max=0.1`, 20 seeds: node counts were 301 to 431, now 145 on every seed (minimum quality 0.731). Convex pentagon: 550 nodes with `channel_refine=True` against 163 with False before; both 163 now. The Chesapeake figure from the original report was not re-checked (its crop box, `h_max` and source mesh are not in the repository), so it is unverified.
- #234: CONTRIBUTING.md, benchmarks/README.md and benchmarks/DESIGN.md say Python 3.11, the package minimum, not 3.10.
- #226: the three `npx wrangler` lines in `.github/workflows/web.yml` pin `wrangler@4.160.1`, the version of the last successful run.
- #225: no test named Baranja Hill remains (removed in 57d41d6); the slow suite passes.
- #224: not nondeterministic. Two fresh runs of `scripts/bench_medial.py` agree on WNAT; the two figures in the report came from different rows of one old table. The note in `benchmarks/medial_vdt.md` is corrected and the hard-coded paths in `scripts/bench_medial_axis.py` are relative.
- #223: not reproduced on WNAT or on 297 valid synthetic polygons (every pinch found came from a self-crossing input ring). The fixed-boundary post-pass now uses a constrained triangulation (`src/admesh/_cdt.py`), so ring segments are mesh edges by construction; node counts on WNAT are unchanged.

### Added
- A fixed-boundary ring that crosses itself now emits a `UserWarning` ("self-intersection at x=..., y=..."). It does not raise. `boundary="free"` is unchanged.
- Optional Numba force kernel for the distmesh step (`src/admesh/_accel/distmesh_force.py`, `admesh.api.use_force_kernel("numba")`). Off by default; bit-identical to the NumPy step.
- `benchmarks/bench_speed.py` (#244): times each compute path in a fresh process with one untimed warm-up and writes `benchmarks/results/speed.json`. WNAT, `h_max=0.5`, median of 3: NumPy 5.34 s, C++ 4.40 s (1.22x), Numba 4.98 s (1.07x). ENPAC ratios are not meaningful (run spread exceeds the gap). The unmeasured C++ speedup figures in `docs/BENCHMARK_DELIVERABLE.md` and `src/admesh/_cpp/README.md` are labelled as targets.

### Parked (issues stay open)
- #216: no allowed route reaches 2.0x on WNAT. The force step is 14.4 percent of the run, so a force-only speedup is bounded by 1.17x. The C++ step reaches 1.22x but its mesh differs from the NumPy mesh by up to 0.384 in node position (parity not met); the Numba kernel is 1.07x.
- #218: the trigger (SDF grid stage above 30 percent of `triangulate()` time) is not met; `eval_sdf_grid` takes 0.0 percent on the default and `channel_refine=True` calls.
- #217: the trigger (`solve_iter` above 20 percent) is met only for opt-in `channel_refine=True` on WNAT (26.5 percent); the default call takes 0.0 percent.

## [1.1.0] - 2026-11-11

`quadmesh.quad_prep` is not yet on PyPI. Until QuADMESH publishes it, install QuADMESH from its repository (https://github.com/domattioli/QuADMESH) to use `smooth_for_quadrangulation`.

### Removed
- **BREAKING:** `admesh.quad_prep` (`smooth_for_quadrangulation`, public since 0.5.1) and the unreleased `admesh.quad_layers` prototype moved to QuADMESH. There is no deprecation shim. `admesh.smooth_for_quadrangulation` no longer exists. New import: `from quadmesh.quad_prep import smooth_for_quadrangulation` (install QuADMESH from its repository until it publishes `quad_prep` on PyPI). `admesh.quality.right_iso_quality` stays in ADMESH. The removal ships in 1.1.0. See ADR-002.

### Changed
- Minimum Python is now 3.11. Python 3.10 reached end of life in October 2026. The `tomli` fallback dependency is removed.
- `Domain.from_mesh` (fort.14 and registry domains) and the TOML/JSON loaders compute the signed distance exactly with vectorized shapely 2. The old fort.14 distance used a resampled ring and was off by up to about diag/1000 near the coast; the inside test ran per point. Full Chesapeake Bay fixed-mode run: 228 s -> 50 s. Free-mode meshes of these domains change slightly.
- `triangulate()` defaults to `boundary="fixed"`. Meshes of polygon domains now differ from 1.0.6 output: every input boundary vertex is kept exactly, the nodes between them are spaced by a 1D relaxation along the boundary that follows the size field, and the boundary nodes of the output are exactly those nodes. Pass `boundary="free"` to reproduce the 1.0.6 behaviour for domains built directly with `pts`. Domains from the TOML, JSON and fort.14 loaders now carry their boundary rings, so in `"free"` mode they also get per-edge boundary seeds, which 1.0.6 did not add.
- Domains from the TOML, JSON and fort.14 loaders carry their outer ring (`Domain.pts`) and inner rings (`Domain.holes`). In fort.14 files, closed land segments of type 1, 11 or 21 after the first become holes.
- Fixed mode warns and falls back to free behaviour when a domain has no boundary ring.
- Registry domains carry the same outer and hole rings as fort.14 domains, so `boundary="fixed"` works on them.
- fort.14 rings come from the mesh boundary loops (largest loop outer, rest holes), not from land-segment flags. A land segment is open where the ocean boundary is, and closing it with a chord pinned nodes inside the water (Baranja Hill fixed-mode min quality 0.000, now 0.369).
- Fixed mode re-adds any pinned ring node the solver drops, so output boundary nodes always equal the ring nodes.

### Fixed
- Fixed mode no longer produces zero-area triangles on dense straight boundaries. The zero-area filter now scales with `h_max` instead of the refined spacing, and channel refinement is opt-in (`channel_refine=True`), so default fixed-mode meshes use a uniform size field.

### Added
- `admesh.boundary_relax`: 1D DistMesh relaxation of closed boundary rings (`relax_ring`, `relax_rings`, `ring_arclength`). Corners and input vertices are pinned. `init="random"` starts from a random node layout.
- `Domain.holes`: optional tuple of inner rings, default empty. Fixed mode relaxes and pins each hole ring.
- `triangulate(channel_refine=...)`: in fixed mode with no `size_field`, builds a channel-aware field when `channel_refine=True` (off by default; `build_h` medial + curvature terms, sizes `h_min` (default `h_max/8`) to `h_max`, then `limit_gradient`). Narrow channels get interior nodes instead of bank-to-bank slivers (Chesapeake crop: q<0.3 triangles 114 -> 6). Ignored when `h_min >= h_max`, with a user size field, or when a cost guard finds the grid too large (warns).
- `triangulate(simplify=tol)`: in fixed mode, thins input boundary vertices before pinning (Douglas-Peucker, then a minimum spacing of `tol`). Kept vertices are a subset of the input. Off by default; fixed mode warns when input edges are shorter than 0.25 h. Block_O min quality 0.03 -> 0.71.
- `triangulate(boundary=...)` accepts `"fixed"` and `"free"`. `"slide"` raises `ValueError` until a benchmark shows it is needed.
- `admesh.size_field.limit_gradient(fh, bbox, g=0.2)`: applies the gradient limit over the whole bounding box. The `build_h` limiter only acts within `4*hmin` of the boundary, so jumps from the medial term escape it. On the demo polygon, min quality rises from 0.19 to 0.68.
- `scripts/render_boundary_relax.py` renders the 1D relaxation and the 2D solve as an MP4.

## [1.0.6] - 2026-10-12

### Fixed
- The sdist now contains the C++ sources in `src/admesh/_cpp/`. The 1.0.5 sdist had none, so `pip install` failed with `no such file or directory: 'src/admesh/_cpp/distmesh_cpp.cpp'` on any platform without a matching wheel, for example Python 3.14 or Windows.
- Wheels are built for Python 3.14 (cp314) on Linux x86_64 and macOS arm64. macOS x86_64 has no cp314 wheel because llvmlite publishes none for it. Windows wheels are still deferred; Windows installs build from the sdist.

### Added
- The publish workflow fails if the sdist does not contain `src/admesh/_cpp/distmesh_cpp.cpp`.

## [1.0.5] - 2026-10-11

### Changed
- The registry client now defaults to the public Valence API (https://valence-api.iqh766c2.workers.dev). `VALENCE_API_URL` is an optional override; only `VALENCE_TOKEN` is required.
- The registry client sends an explicit `User-Agent: admesh-registry/1` header. Cloudflare blocks the default `Python-urllib` agent with error 1010.
- The registry functions call the token-gated Valence HTTP API. Set `VALENCE_TOKEN` (and `VALENCE_API_URL` when no default URL applies). Without a token they raise `RegistryAuthError` and make no network request. An unreachable or failing API raises `RegistryUnavailableError`.
- `load_domain_with_metadata` returns only `name` and `sha256`.
- `list_available_domains` returns names only; every value is an empty string.
- `mesh_id` is ignored and warns when it is not the default.
- `triangulate()` with a bare registry slug now raises the registry error with the slug in the message, instead of falling through to the file loader.

### Removed
- The former registry package dependency and the `registry` extra. Installing admesh2D no longer installs Valence code.
- The "Mesh Registry" project URL.

## [1.0.0] - 2026-10-02

### Added
- `triangulate(..., on_iter=None)` forwards a progress callback to DistMesh. It is called once per iteration with the iteration index, the node positions and the triangles, and it does not change the mesh.
- The browser app draws the mesh live while the points move and reports the iteration and point count.

### Fixed
- The polygon signed-distance function is much faster without Numba, as in the browser. A per-cell table of candidate segments replaces the brute-force search, and cells and sign rows are grouped by candidate count so little work is spent on padding. The output is bit-identical. On WNAT (h_min 0.3, h_max 0.5, uniform) meshing takes 1.2 s natively instead of 24.3 s, and 3.9 s in Pyodide instead of 46.3 s.
- The browser app now grades element size instead of meshing uniformly at h_max. The target edge length is h_min at the boundary and grows by 0.2 per unit distance up to h_max, and `medial_method="grid"` also refines narrow channels. A blank h_min means h_max / 10. The WNAT example now uses h_min 0.2 and h_max 2.0: 8358 elements with edges from 0.23 to 0.72 (10th to 90th percentile), where h_max 2.0 alone gave 378 elements of nearly equal size. The boundary distance for this grading is sampled once on a grid and interpolated, and the example meshes in 7.6 s in Pyodide.

## [1.0.0b1] - 2026-10-01

First 1.0 pre-release. The public API in `admesh.__all__` is fixed for 1.x.

### Changed
- Version 1.0.0b1, with the `Development Status :: 4 - Beta` classifier.
- The 14 `admesh.<stage>` compatibility modules are kept for all of 1.x; removal is no earlier than 2.0. The canonical import path is `admesh._stages.<stage>`.
- `docs/api` now documents every name in `admesh.__all__`, including `triangulate_batch` and the Gmsh I/O functions. `tests/test_public_api_docs.py` keeps `__all__`, the README and `docs/api` in agreement.

### Added
- `triangulate(..., medial_method=None)` adds an optional channel-width size contribution. `"grid"` uses the medial-axis grid method of the 2012 port, `"octree"` the octree leaf graph, and `"vdt"` the vector distance transform with corner pruning of Kang and Kubatko (2024, https://doi.org/10.5194/gmd-17-1603-2024), in the new module `admesh.medial_vdt`. The default `None` leaves output unchanged, and the locked stage modules are not modified. `scripts/bench_medial.py` compares the three methods on WNAT and ENPAC; `"vdt"` stays opt-in because it does not beat both baselines on every criterion (results in `benchmarks/medial_vdt.{json,md}`).
- A registry mesh that is registered but not hosted (for example, a license that does not allow a hosted copy) now fails with a not-hosted error before any download is attempted, on releases of the former registry package that define it. Its message names the mesh and says it is not hosted. Older releases keep their behaviour.
- Valence manifest 0.4-ready; 0.3 still supported. Registry lookups run through `admesh._valence_compat`, which picks the group API, the manifest object or the Domain-only API by feature detection. `list_available_domains()` now also lists Collections, and aliases and Collections load by name. Domain metadata reports both `continent` and `region`, and mesh metadata both `format` and `type`.
- `triangulate_batch(domains, n_jobs=None, **kwargs)` meshes several domains on a process pool (#99 P2). Results come back in input order and are bit-identical to a serial `triangulate` loop. On 8 WNAT meshes (94,777 nodes each) 8 workers run 5.09x faster than the serial loop; small meshes gain less because each worker takes about 0.5 s to start.
- `scripts/bench_batch.py --wnat` runs the P2 gate: at least 4.0x at 8 workers on 8 WNAT meshes. Results and figure in `benchmarks/results/batch_wnat.{json,png}`.

### Fixed
- `scripts/bench_batch.py` warms the Numba cache before timing the serial baseline. A cold baseline had inflated the speedup reported in 8f1e67b (2.91x).

## [0.6.1] - 2026-07-14

Packaging and CI patch on 0.6.0. No change under `src/`.

### Fixed
- Distributed wheel builds no longer pass `-march=native` (#195).
- The cibuildwheel test environment installs binary numba and llvmlite (#196) and no longer builds scipy from source (#190).
- `publish.yml` has a single top-level permissions block (#193) and accepts a manual `workflow_dispatch` (#191).

### Added
- `SECURITY.md` (#194).
- A viz-interop CI lane, so the CHILmesh and Matplotlib tests run (#197).

### Documentation
- README benchmark figure corrected from 26.7x to 26.6x (#189).

## [0.6.0] - 2026-07-05

### Added
- Octree size-field production (spec-029): vectorized SoA octree backend, leaf-graph gradient limiting, IDW smooth interpolation for curvature/medial-axis fallback, WNAT/ENPAC benchmark integration.

### Changed
- Benchmark standard migration: WNAT → ENPAC 2003 (#154) for Tier-2 evaluation; ENPAC timing baseline, quality targets, and fixture set now canonical.
- Documentation: parallel-branches history corrected (#185); rolling PR `development → main` formalized (#182).

### Fixed
- Test suite: consolidate additive-layer tests, resolve skip debt (#184); correct `inpaint_nans` 1-D Laplacian column alignment (#155).

## [0.5.1] - 2026-06-15

First PyPI release since 0.2.1, consolidates the unreleased 0.3–0.5 development line.

### Changed
- Dependency pins: the former registry package pin raised to `>=0.4.2`; `[viz]` `chilmesh>=1.1,<2 → >=1.2.1,<2`.
- Source archives (git archive / sdist / GitHub-release tarball / Zenodo) exclude agent + dev-process files via `.gitattributes` `export-ignore`.

### Fixed
- `__version__` corrected `0.2.1 → 0.5.1` (had drifted from `pyproject.toml`).

### Notes
- Consolidated since 0.2.1: octree size-field, registry redirect to its current name, README canonicalization, ENPAC standard-benchmark migration (#154), `bench_wnat.py` canonical-loader fix (#158).

## [0.2.1] - 2026-05-18

### Documentation
- README overhaul (issue #66): Why-ADMESH section, 13-stage pipeline table, `BoundaryType` IBTYPE table, 3-line Status snapshot, single deduplicated badge row, table of contents, absolute image URL for PyPI rendering.
- Quickstart API correction: `admesh.domain_from_polygon(...)` (did not exist) replaced with the real surface, `admesh.domains.UNIT_DISK`, `admesh.api.Domain(sdf=..., bbox=...)`, `Domain.from_mesh(...)`, and the `triangulate("path.14", ...)` string overload.
- `CITATION.cff` added at repo root. Software-release citation via Zenodo DOI `10.5281/zenodo.20264101`; algorithm citation via preferred-citation block pointing at the 2012 Ocean Dynamics paper.
- README Citation section now distinguishes algorithm-paper vs software-release citations.

### Fixed
- Resync `admesh/__init__.py` `__version__` to match `pyproject.toml` (drifted to `0.1.0` during the spec-009 R1 tag-gate hygiene pass).
- `.github/workflows/publish.yml` referenced `secrets.PYPI_TOKEN` but the repo secret is named `PYPI_API_TOKEN`; the empty-password substitution caused twine 403 on the v0.2.0 release. Now references the correct name. (Landed in 0.2.0 hotfix during the release; recorded here for the changelog trail.)

No code changes vs 0.2.0, drop-in safe for existing callers.

## [0.2.0] - 2026-05-18

### Added
- Valence balancing via edge flipping (`admesh/valence.py`): issue #27
- `initial_points` warm-start parameter for `triangulate()`: issue #45
- Convergence diagnostics in `distmesh2d` (oscillation + stagnation detection): issue #47
- Restored ADMESH-variant distmesh code (`MeshOutput`, `SizeFn`, `distmesh2d_admesh`)
- Tier-1 / Tier-2 acceptance tests for size-field stack structural validity: issue #10
- Holistic test suite audit (`TEST-AUDIT.md`): issue #59
- Cross-repo sync contract and dev tooling auto-install

  > Correction (2026-09-26): `TEST-AUDIT.md` is no longer in this repository; audit records are kept outside this repository. The session-start hook and its script were untracked on 2026-09-24 and are local tooling, not part of the package.

### Fixed
- 1D boundary seeding for `Domain` path on notched-rectangle geometry: issue #2
- `h_min` / `h_max` parameters now propagate into the size field even when no user contributions are supplied, issue #37
- `Domain.from_mesh()` produces a proper SDF for real-world ADCIRC meshes: issues #38, #39

### Documentation
- `pfix` bit-exact preservation contract: issue #46
- Planning artifacts for Gmsh I/O integration (spec 008): issue #5
- Planning for PyPI namespace claim: issue #13
- `CONSTITUTION.md` covering specs 001-008: issue #57
- Scripts audit + cleanup recommendations: issue #42

### Infrastructure
- Single-branch policy: all routine fixes land on `daily-issue-fixing`
- Synced governance pin to the v2.1 manifest

## [0.1.0] - 2026-04-27

### Added
- Issue #10 fix: Polygon SDF with winding-number testing for multiply-connected domains
- Convergence detection in distmesh to prevent hanging on pathological size fields
- GitHub release skill with automatic credential and metadata detection
- PyPI publish skill with retry logic and verification
- Diagnostic infrastructure for mesh generation issues
- Support for real-world ADCIRC coastal mesh fixtures (Tier-1, Tier-2)

### Fixed
- Domain.from_mesh() SDF construction for accurate boundary distance computation
- Distmesh oscillation and timeout issues through stagnant iteration detection
- Size-field stack domain overshoot on multiply-connected domains

### Documentation
- Complete specification for issue #10 fix
- Implementation plan and 28-task decomposition
- Diagnostic harness and profiler modules
- Release automation guides

### Technical Details
- Replaced bbox-based SDF heuristic with proper winding-number algorithm
- Added convergence detection with 20-iteration stagnation threshold
- Automated release workflow with non-interactive skill implementations

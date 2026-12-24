# Changelog

All notable changes to this project will be documented in this file.

## [Unreleased]

### Added
- `admesh.quality_measures(nodes, elements)` gives the skew quality and the scaled Jacobian of each triangle. `print` shows minimum, median, mean, the share below 0.3 and the number of broken triangles. Other mesh tools report the same two measures. `mesh_quality`, `Mesh.quality` and `quality_gate` do not change; `print(mesh)` now names their measure: 2 x inradius / circumradius.

### Fixed
- `read_fort14` reads files that end after their elements, without a boundary section, and warns. The boundaries come from the edges of the mesh: coast 0, island 1. A file that ends inside its nodes, its elements or a boundary it has announced is still an error.
- `read_fort14` accepts any integers as element ids, with a warning, and node numbers, counts and boundary codes written as `12.000000`. The code of an open boundary in that form was read as 0. The mesh numbers its elements in the order of the file, as before.

## [1.3.0] - 2026-12-24

### Check the depth sign of old `.msh` files
- **`.msh` files now hold depth, positive down, like `fort.14`.** ADMESH 1.2.0 and earlier wrote elevation, the opposite sign, while CHILmesh reads and writes depth. So 10 m of water became 10 m of land when a file went from one tool to the other. `Mesh.bathymetry` keeps its meaning: elevation, positive up.
  - What to do: read a `.msh` file with depths from ADMESH 1.2.0 or earlier with `read_msh(path, z="elevation")`. Without the argument, `read_msh` reads depth, and warns about a file that does not say its sign. New files say it in a `$Comments` section, which Gmsh and CHILmesh skip.

### Redo the boundary section of these files
- `Domain.from_mesh(old_mesh)` followed by `triangulate()` could write the boundary node numbers of the OLD mesh into the new one. It happened when the new mesh had at least as many nodes as the highest old boundary number, usually when it was finer than the source. Meshes made from a registry name are included. 1.0.6, 1.1.0 and 1.2.0 have the fault; earlier releases were not checked. Nodes and triangles were right, the boundary section was not. Make such a mesh again with this version and write its `fort.14` or `.msh` file again.

### Changed behaviour
- **Boundary codes in written meshes.** `triangulate()` gives the outer coast ADCIRC code 0 (before: 1) and every island code 1 (as before). Every ring repeats its first node as its last node. This applies to `fort.14`, `.msh`, the browser app, and meshes generated from `Domain.from_mesh` or the registry. Nodes and triangles do not change. Segments declared in `Domain.bc_segments` are used as they are.
  - Why: ADCIRC defines 0 as mainland and 1 as island, and both MATLAB versions of ADMESH write it that way. ADMESH+, adcircpy, pyschism, OCSMesh and SCHISM with WWM took our coast for an island. See `docs/research/fort14-boundary-codes.md`.
  - What to do: old files still load and are not altered. Convert an old file if you add an open boundary to it or use it with such a tool; a converter is in `docs/api/io.md`. Code that joins the last node of a segment to the first, for example with `np.roll`, must drop the repeated node first. Use `segment.is_open`, not `bc_type == BoundaryType.OPEN`, to find open ocean: code 0 is also the coast.
- Gmsh labels: a coast with code 0 is written as `land` and an island with code 1 as `island_slip` (code 1 was `mainland`). Files with the old labels are read as before. ADMESH 1.2.0 and earlier do not know the new labels and replace the code by the number of the physical group.
- `print(mesh)` shows the code of each boundary and calls a coast with code 0 `LAND`, not `OPEN`.
- `Domain.from_mesh`, `load_domain_from_fort14` and `write_msh` warn once when they drop the data of weirs, pipes and periodic boundaries, because a domain and a `.msh` file cannot hold it.
- **`balance_valence_triangles` keeps the smallest quality of the mesh.** By default no flip may lower it, or add a triangle with a quality below 0.3. Before, a flip could make a triangle of quality 0.05: on the `Block_O` test mesh the minimum fell from 0.59 to 0.21. Fewer edges flip now, 4 instead of 25 on that mesh. For more flips at the same quality use the new `relax=True`; for the old behaviour pass `BalanceConfig(quality_gate=0.05)`. The default of `quality_gate` is now `None`. Edges of a boundary segment inside the mesh, such as a barrier, are no longer flipped.
- `boundary="free"` warns when triangles reach across a gap that is narrower than the elements, and when the mesh covers less than 75 % of the domain. The meshes are the same as before.
- `triangulate` checks its arguments. A size that is negative, NaN or infinite, `h_max=0`, `initial_points` that are empty, NaN or not `(K, 2)`, NaN in `Domain.pfix` and a `quality_gate` that is not a pair raise a `ValueError`. Some of these ran out of memory or gave a mesh of the boundary nodes alone. `h_min` above `h_max` and a bounding box that does not hold the outline give a warning. `quality_gate=None` turns the gate off.
- `read_fort14` raises `Fort14ParseError` for a coordinate that is NaN or infinite and for an element that names a node twice. A damaged count that asks for more than the memory gives the same error, not `MemoryError`. `read_msh` also refuses NaN and infinite x and y.
- `write_fort14` and `write_msh` raise a `ValueError` for a mesh that names a node it does not have. They wrote a file that the readers refuse.
- `read_msh` warns when it skips cells that are not 3-node triangles, 2-node lines or points, and raises `GmshParseError` when a file has surface cells but no 3-node triangle.
- A mesh made from another mesh or from a `fort.14` file has the depths of its source, linear in each source triangle. They were lost: `fort.14` files of new meshes had depth 0 at every node without a word. `Domain.from_mesh(...).bathymetry` took the value of the nearest node before.
- `write_fort14` warns when `Mesh.bathymetry` is not set, because the file then has depth 0 at every node. `triangulate`, `write_fort14` and `write_msh` warn about depths that are NaN or infinite.
- `write_fort14` and `write_msh` write 10 decimals instead of 6. In degrees, 6 decimals moved a node by up to 6 cm.
- `simplify` also moves the boundary that the solver works with to the thinned rings. Meshes made with `simplify` change slightly.

### Added
- `admesh.mesh_boundaries(nodes, elements)` returns the closed boundary rings of a triangle mesh with their ADCIRC codes: coast 0, island 1. Triangles that lie on top of each other, so that there are no closed rings, raise a `ValueError`.
- `admesh.viz.to_chilmesh` passes on depths and boundary segments. The `viz` extra accepts CHILmesh 2.
- `Domain.from_polygon(rings)` builds a domain from coordinates in memory: the outline first, then one ring per island. It takes optional `pfix` and `bbox`.
- `triangulate(gradation=...)` limits how fast element sizes grow. With `gradation=0.1` they change by at most 0.1 over a distance of 1. It acts on `size_field`, `user_contribs` and `medial_method`, and replaces the 0.2 that `channel_refine` and `background="octree"` use. On a box whose size jumps from 0.04 to 0.2, the minimum quality is 0.71 with `gradation=0.2` and 0.09 without. The default changes nothing.
- `BalanceConfig(relax=True)` moves the nodes around a flipped edge, so more flips keep the quality: all 25 on `Block_O`, with the minimum still 0.59. Boundary nodes and `fixed_nodes` stay, and depths at moved nodes are interpolated. `triangulate(balance_valence=True)` applies it to the finished mesh. No edge flips back: each flip lowers the number of missing and surplus triangles, and the solver does not run afterwards.
- `BoundaryType` has names that say what ADCIRC does with each code: `OUTER_COAST` (0), `ISLAND_FREE_SLIP` (1), `ISLAND_NO_SLIP` (11) and `OUTER_COAST_NATURAL` (20). The old names stay and mean the same codes. `MAINLAND` is code 1, an island: do not use it for a coast.
- `read_fort14` and `write_fort14` keep the data of weirs (IBTYPE 3, 13, 23, 4, 24, 64), pipes (5, 25) and periodic boundaries (94). `BoundarySegment` has three new optional fields for it: `back_nodes` (0-based paired nodes), `heights` and `coeffs`. NVEL counts the paired nodes of weirs and pipes again, so the ADCIRC weir example is written with 403 instead of 271. `Mesh.equals` compares the new fields. A row that lacks a column gives a warning, and its segment keeps the node ids only.
- #242: the browser app can draw a domain with islands by mouse, touch or keyboard, mesh it, and download `fort.14`, `.msh` or the domain as JSON.
- #241, offline part: `admesh.description` builds a mesh and `fort.14` from a small, validated JSON description of a coastal shape. A caller can plug in a text provider; none is included. See `docs/domain-description.md`.

### Changed meshes
These fixes change some meshes. Each one has a named cause below.
- Builds with the C++ extension now give the NumPy mesh (#247).
- Domains with several separate parts, because the bounding box now covers every ring.
- Domains at large coordinates such as UTM. Near the origin, 165 of 178 compared meshes are identical or differ by round-off; the other 13 keep their node counts and quality.
- `medial_method="octree"`. The default `triangulate()` path does not use it.
- Calls with a `size_field` or `user_contribs` finer than `h_max`, with `h_min` but no `h_max`, or with `medial_method` but no `h_max`.
- Meshes made with `build_h`, which includes `triangulate(channel_refine=True, boundary="free")`, and `triangulate(medial_method="grid")` on shapes without a medial axis, such as a disk.
- `triangulate(channel_refine=True, boundary="free")` starts from the smallest size in its field instead of always `h_max / 8`. A shape without narrow channels or corners is no longer refined everywhere: a disk of radius 1 with `h_max=0.2` has 88 nodes, as without `channel_refine`, instead of 3699. Channels are still resolved: a 2 x 0.15 rectangle with `h_max=0.2` has 275 nodes instead of 437. Corners are still refined too. `boundary="fixed"` changes only for domains without a polygon outline and with `background="octree"`.
- Meshes made from a mesh in several parts.
- Meshes changed by `balance_valence_triangles`.
- `medial_method="vdt"` on domains in degrees or with small round basins, and `background="octree"` in the last bit of some sizes.

### Faster
- #216: The solver loop and the placement of boundary nodes are faster. Both give the same result as before, bit for bit. Whole calls against the state before, one thread:
  - WNAT test mesh (`h_max=0.5`), `boundary="fixed"`: 7.6 to 4.6 s with the C++ extension (1.65x), 10.2 to 4.7 s without it (2.2x). `boundary="free"`: 2.5x and 2.1x. So the goal of #216, twice as fast on WNAT, is met except for `"fixed"` with the extension.
  - ENPAC outline (10,365 vertices, `h_max=1`), `boundary="fixed"`: 14.2 to 2.5 s, and 9.4 to 0.25 GB of memory.
  - Domains of a few hundred nodes take between the same time and 1.7x less.
  - `background="octree"`: a unit square with `h_max=0.2` and `channel_refine=True` takes 0.5 s instead of 31 s for 100 iterations.
  - Set the environment variable `ADMESH_ACCEL=0` to run the reference solver loop instead.

### Fixed
- `limit_gradient` no longer takes minutes when a small size lies in a large box: a 0.05 wide spot in a 10 x 10 box took 90 s and takes 1 s. `channel_refine`, `background="octree"` and `gradation` use it. Meshes made with `channel_refine` change slightly.
- The codes and the number of boundary rings no longer depend on the numbering of the nodes where rings touch at a single node.
- `simplify` larger than an island no longer ends in an error about the element size, on domains made from polygons. An island behind a cape that `simplify` cuts off is dropped with a warning.
- `size_field` and `user_contribs` finer than `h_max` are honoured. Before, the elements were 1.5 to 2.9 times as large as asked for. `h_min` alone no longer refines only the boundary. `medial_method` without `h_max` works in any unit. Invalid sizes (NaN, infinite, zero or negative) are replaced with a warning. If the smallest size needs too much memory, a larger one is used and a warning names both.
- `build_h` follows the MATLAB driver in three points where the port differed. Mesh quality mostly improves; how much depends on the shape and on the terms used.
  - It pads its background grid by `hmax` on every side. Before, points at the edge of the box could get the size `hmax` next to a fine region. With all three fixes and medial sizing, the minimum quality of the L, dumbbell, funnel and square test meshes went from 0.08-0.33 to 0.61-0.81. With curvature sizing as well, a T shape went from 0.20-0.40 to 0.22-0.43 and an ellipse from 0.19-0.58 to 0.44-0.61. A grid spacing far below `hmax` needs more memory than before.
  - It limits the size gradient in the whole interior, not only near the boundary. A depth step in open water now gives a gradual change of size, and about twice as many nodes in the test basin.
  - An empty medial axis means "infinitely far away" and no longer refines the boundary. The unit disk with `medial_method="grid"`, `h_max=0.25` and `h_min=0.05` has 55 nodes instead of 74.
  - Cost: with `curvature_scale` set, channels 4 to 5 grid cells wide now get elements 3 to 4 times smaller than the MATLAB formula gives. `docs/PORTING_NOTES.md` explains why.
- `Domain.from_mesh` keeps every part of a mesh in several parts, whatever the element winding. Remeshing the ADCIRC weir example at `h_max=3000` gives 319 nodes instead of 183; minimum quality goes from 0.543 to 0.373, because one element spans a weir gap narrower than the element size. A boundary ring that passes many corner contacts is no longer lost.
- `balance_valence_triangles` no longer returns clockwise, overlapping or duplicate triangles. It flips an edge only when the two triangles form a strictly convex quadrilateral and the new edge does not exist yet, and it keeps the node order of the input. Results are the same at UTM coordinates as near the origin. The order of nodes in flipped `elements` rows changes. An unused last node no longer raises `IndexError` in `balance_valence_triangles` and `get_valence_report`.
- `.msh` files held one line too few for each boundary ring: the closing edge was missing.
- The descriptions of `BoundaryType` match ADCIRC: 1 is an island with free slip, 11 an island without slip, 20 an outer coast without flow. Names and numbers are unchanged.
- The valence snippet in the quickstart uses the real argument and result names. The docs no longer claim a boundary valence target of 4.
- `benchmarks/bench_speed.py --shares` no longer fails when the compiled force step is not built.
- `import admesh` works where Numba can write no cache, for example in a container with a read-only file system. It raised `RuntimeError: cannot cache function '_solve_iter_nb'`.
- `limit_gradient` no longer runs forever when the size field returns NaN or infinity. Infinity means "no limit here"; NaN raises a `ValueError`.
- `compose_size_field` and `user_contribs`: a `combine` function other than the minimum no longer gets a list with infinity in it when there is no built-in field, so `np.maximum.reduce` works. An invalid value without `hmin` or `hmax` becomes infinity ("no limit here"), not 1.0. Each contribution warns once, not at every solver step.
- An `h_max` too large for the domain no longer ends in a Qhull or NumPy error. With `boundary="fixed"` the corners of the outline give a coarse mesh. `boundary="free"` raises a `ValueError` that says so.
- `medial_method="vdt"`: the result no longer depends on the unit of length (channels in degrees were not refined), and a round basin smaller than the coarsest feature width is refined. It got elements about 3 times too large. Channels between 1.2 and 2 grid cells wide (0.3 to 0.5 times `h_max`) are refined as well; most of them were missed. Narrower ones can still keep coarse spots.
- `boundary="free"`, and domains made with `Domain.from_mesh`, far from the origin: nodes sit on the outline. On a domain of size 1 at UTM coordinates they were up to 15 % of an element outside with 20 elements per side, and several elements with 40. A distance function of your own must be accurate at such coordinates itself.
- `octree_size_field`: NaN from the oracle in one place no longer makes every size NaN.
- An `on_iter` callback that writes into its arrays no longer changes the mesh.
- `Mesh.equals` treats two depths that are both NaN as equal.
- `background="octree"`: a point on the far edge of the box gets the size of the cell next to it, not of the first cell.
- Valence statistics and `balance_valence_triangles` treat every node on the rim of the mesh as a boundary node, also when no boundary segment names it. `BalanceConfig.convergence_threshold` is documented as having no effect.
- `triangulate_batch([])` returns an empty list. `Mesh.equals(x)` is `False` when `x` is not a mesh; it was `NotImplemented`, which counts as true.
- The segments of `Domain.from_mesh(mesh).bc_segments` have code 0 on the coast and 1 on islands. `print(mesh)` calls code 1 `ISLAND`.
- The pull request tests build the C++ extension and fail without it. Its tests were skipped there.
- C++ library: `read_fort14`, `write_fort14` and `load_domain` throw "not implemented". They returned an empty result without an error. The Python package does not use them.
- #247: the compiled distmesh step is bit-identical to the NumPy step, so the mesh no longer depends on whether the extension was built. Bar indices out of range and wrong array shapes now raise an error.
- Meshes at projected coordinates (UTM) no longer lose nodes or overlap. Fixed mode keeps every `Domain.pfix` point. A kept point can lower the minimum quality, so the default quality gate can now raise where it passed before.
- The bounding box of a loaded domain covers every ring, not only the first.
- `medial_method="octree"` sees every neighbouring cell, so narrow slanted channels are refined and cells no longer shrink below `h_min`. It no longer over-refines wide round or square domains.
- `.msh` files keep boundary codes, open and land blocks, and node order.
- `read_fort14` skips blank lines and accepts Fortran `D` exponents, as ADCIRC does.
- `fort.14` domains accept clockwise elements.
- Mesh files with text that is not UTF-8 load.
- Every fixed-point table in a TOML domain file is used. An invalid domain file raises a `ValueError` that names the ring.
- The registry token never follows a redirect. Transport failures raise the `RegistryError` types.
- Browser app: downloads keep the name of the mesh on show, and the edge lengths of an example no longer carry over to another domain.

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

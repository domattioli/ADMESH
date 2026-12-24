# Audit scripts and open findings, 2026-12-23

These are the throwaway scripts behind the `fix/swarm-issue-batch` branch, saved so that the checks can be repeated. They are not part of the package and no test runs them.

They are stored exactly as they ran. Several hold absolute paths of the temporary machine (`/tmp/claude-0/...`, `/home/user/ADMESH/.claude/worktrees/...`); change those first. Some need code that is only on another branch, as listed below.

| Folder | What it checks | Needs |
|---|---|---|
| `speed/` | Accelerated distmesh loop against the locked loop: timing and exact comparison (#216). Run `dump.py` before `stats.py`, `dup.py` and `qh.py`. | `feat/faster-triangulate` |
| `numerics/` | Quadtree, octree medial axis and VDT medial axis against analytic shapes. `mesh_cmp.py` prints node counts and quality per medial method. | `fix/swarm-issue-batch` |
| `parity/` | C++ force step against NumPy (#247). `mutate.py` writes broken variants of the kernel to test the tests. | `fix/swarm-issue-batch` |
| `description/` | JSON domain description: fuzzing, junk input, determinism, timing (#241). | `fix/swarm-issue-batch` |
| `mesh_files/` | `fort.14`, `.msh`, bounding box and registry client probes. Token values in `probe6.py` are made up. | `fix/swarm-issue-batch` |
| `api/` | Fixed boundary at UTM coordinates, `triangulate()` snapshots and fuzzing. | `fix/swarm-issue-batch` |
| `browser/` | Playwright flow for the drawing panel (#242), with a stubbed mesh worker, and sample drawings. | `fix/swarm-issue-batch` |

`fullsuite` runs the whole test suite in two halves side by side. `heavy` limits the machine to two such runs at once.

## Found, not fixed

The audits reported these. Nobody has confirmed them a second time, so reproduce each one before you change code.

### API and files

- `balance_valence_triangles` returned clockwise triangles in 199 of 200 fuzzed meshes and overlapping ones in 18 of 200. The valence snippet in the quickstart uses names that do not exist.
- `Domain.from_mesh` on a mesh with several separate parts left 1112 of 4978 elements outside the domain. Registry domains use this path. Remeshing such a domain keeps stale boundary ids.
- `triangulate()` writes boundary code 1 for every ring. ADCIRC reads 1 as an island, so the outer coast is labelled wrong.
- `read_msh` drops quads without a warning. Weir columns in `fort.14` are also dropped without a warning.
- `compose_size_field` without the built-in fields and with a `combine` other than min returns infinity.
- `triangulate_batch([])` raises. `Mesh.equals()` with something that is not a mesh returns a truthy value.
- An `h_max` so coarse that no lattice point falls inside the domain gives a raw NumPy or Qhull error.
- `docs/DOMAIN_IO.md` still mentions the removed `domain_from_sdf`.

### Speed and memory

- `_stages/distmesh.py` lines 191 and 727 (locked) build a dense table of nodes by fixed points; 7.3 GB was seen.
- `_Ring.project` in `boundary_relax.py` takes most of the time on ENPAC.

### Quadtree and medial axis

- `octree.py`, `locate`: a point on the far edge of the box returns leaf 0 when the box is an exact multiple of the cell (331 of 1200 edge queries).
- `medial_vdt.py`: the size is about half the exact value in a round 64-vertex basin of radius `2*h_max`, and about 3 times too coarse in a basin of radius `0.5*h_max`. The test `denom > 1e-12` depends on the length unit.

### Differences from MATLAB in the locked modules

Found by reading. The local MATLAB files were not checked against commit 19b2eb9. M is `src/matlab/admesh_library`, P is `src/admesh/_stages`.

- P/mesh_size.py:331 passes `abs(D)`. M/01/ADmeshRoutine.m:228 passes signed D, and the solver skips `D > 4*hmin` (M/09/MeshSizeIterativeSolver.c:76). MATLAB therefore limits the size gradient over the whole interior, Python only near the boundary. This affects direct `build_h` calls; the default `triangulate()` does not call it.
- P/medial_axis.py:216: an empty axis gives `hmax`; `bwdist` in M/05/MedialAxisFunction.m:85 gives infinity. Zhang-Suen thinning replaces `bwmorph` without an entry in `docs/PORTING_NOTES.md`.
- P/distmesh.py:690 has `ttol=0.5`; line 38 of `distADMESH.m`, which the MATLAB driver calls, has `.01`. Line 741 counts from 0, so density control runs one iteration late and the best-mesh window is 49 iterations, not 50. Line 378 repeats the boundary cleanup until stable; MATLAB does one pass.
- P/background_grid.py:92 and P/distance.py:42 can add a node past `xmax` (length 1.2, delta 0.7: 3 nodes, MATLAB 2).
- P/curvature.py:140 uses 4th-order differences, MATLAB 2nd-order (M/04/CurvatureFunction.m:50), and cites a porting note that does not exist.
- P/inpaint.py:154 uses `lsqr` where MATLAB uses `\`. The error was not measured.

### Continuous integration

- `tests.yml` does not install Eigen, so the C++ step is probably skipped without notice. Suggested: `sudo apt-get install -y libeigen3-dev` and `ADMESH_REQUIRE_CPP=1`.

## Not checked

- `ADmeshSubMeshRoutine.m`, and `_seed_boundary_1d` against `createInitialPointList.m`.
- `_solve_iter_py` against `_solve_iter_nb` on NaN, non-square and one-row grids.
- Browser meshing with the real Pyodide worker.

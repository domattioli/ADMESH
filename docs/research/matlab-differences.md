# Differences between the Python port and the MATLAB source

Checked on 2026-12-24 against `development` at 676dcb2. This report changes no code.

**How it was checked.** Neither MATLAB nor Octave is available here. Each MATLAB formula was
transcribed into a scratch script and run on the same input as the Python function. Results marked
"MATLAB" come from those transcriptions, not from MATLAB.

**Not checked.** The files in `src/matlab/admesh_library/` were not compared with the pinned commit
`19b2eb9`, because this session has no access to `domattioli/QuADMesh-MATLAB`.

**Paths.** `M/` is `src/matlab/admesh_library/`. `P/` is `src/admesh/_stages/`. All `P/` modules named
here are locked ports.

**Mesh notation.** "655n, q 0.54/0.966" means 655 nodes, minimum quality 0.54, mean quality 0.966.

**Reach of the default call.** `triangulate()` without a size field uses none of the size-field stages.
Its solver is `distmesh2d` in `P/distmesh.py`, a canonical Persson version that is not a port of an
ADMESH MATLAB file.

## 1. The gradient limiter skips the deep interior

| | Source | Line |
|---|---|---|
| MATLAB | `M/01_ADMESH_Routine/ADmeshRoutine.m:228` | `h  = MeshSizeFunction(h0,D,hmax,hmin,g,delta,gui.sb);` |
| MATLAB | `M/09_Mesh_Size/MeshSizeIterativeSolver.c:76` | `if( D[k] > 4*hmin) { continue; }` |
| Python | `P/mesh_size.py:331-332` | `D_abs = np.abs(D)`, then `solve_iter(h, D_abs, hmax, hmin, g, delta)` |

`D` is negative inside the domain. MATLAB passes the signed value, so the test skips only cells
outside the domain. Python passes the absolute value, so the test also skips every interior cell
further than `4*hmin` from the boundary.

**Small example.** A row of 12 interior cells with `D = -1`, spacing 0.05, `hmin = 0.05`, `g = 0.2`.
The size jumps from 0.05 to 0.20 after the third cell. The last cell is a border cell, which neither
version updates.

```text
Python  0.05 0.05 0.05 0.2  0.2  0.2  0.2  0.2  0.2  0.2  0.2  0.2
MATLAB  0.05 0.05 0.05 0.06 0.07 0.08 0.09 0.1  0.11 0.12 0.13 0.2
```

The solver itself is a correct port. With the same `D`, `solve_iter` and the transcription of the C
code differ by 0.0 on a random 40 by 31 grid.

**Size of the effect.** `build_h(base=0.2, g=0.2)`, grid spacing 0.05. The first five rows use
`medial_scale=0.1, curvature_scale=0.1`. The last row uses a 3 by 2 basin with a depth step from
5 to 95 across the middle and `bathy_scale=0.5`. Meshes come from `admesh._stages.routine.triangulate`, seed 0.

| Domain | Steepest size change, Python | MATLAB | Mean h, Python / MATLAB | Mesh, Python | Mesh, MATLAB |
|---|---|---|---|---|---|
| L shape | 0.55 | 0.22 | 1.03 | 666n, q 0.15/0.931 | 686n, q 0.14/0.928 |
| Dumbbell | 0.55 | 0.22 | 1.05 | 1125n, q 0.16/0.934 | 1158n, q 0.09/0.941 |
| Funnel | 0.27 | 0.20 | 1.00 | 506n, q 0.16/0.951 | 517n, q 0.14/0.956 |
| Disk, 96 vertices | 0.30 | 0.20 | 1.10 | 336n, q 0.74/0.949 | 381n, q 0.68/0.957 |
| Square | 0.22 | 0.19 | 1.01 | 412n, q 0.15/0.923 | 417n, q 0.19/0.917 |
| Basin with depth step | 2.15 | 0.21 | 1.52 | 473n, q 0.01/0.814 | 879n, q 0.24/0.960 |

The effect is small when only curvature and medial axis drive the size. It is large when depth does,
because a depth step can sit far from the boundary.

**Reach.**

- `triangulate()` by default: no.
- `build_h`: yes, whenever any size term is active.
- `medial_method="grid"`: no. It does not run the limiter.
- `channel_refine=True` with the default `boundary="fixed"`: no. `build_h` was not called on the L,
  dumbbell and funnel polygons.
- `channel_refine=True` with `boundary="free"`: `build_h` runs, but `limit_gradient` then limits the
  whole box again. Node counts stayed equal (307, 614, 182). Nodes moved by at most 0.003, 0.046 and 0.017
  at `h_max=0.2`.

**Recorded?** Not in `docs/PORTING_NOTES.md`. The docstrings of `limit_gradient` in
`src/admesh/size_field.py` and of `_pts_boundary_field` in `P/mesh_size.py` say that the MATLAB solver
updates only a band around the boundary. That is not how the MATLAB driver uses it.

**Recommendation: fix.** Pass `D` instead of `np.abs(D)`, and correct the two docstrings. The change
alters every mesh built with `build_h`, so it needs a before and after comparison and a porting note.

## 2. Medial axis: empty axis and thinning

### 2a. An empty medial axis

| | Source | Line |
|---|---|---|
| MATLAB | `M/05_Medial_Axis/MedialAxisFunction.m:85` | `MAD = double(bwdist(MA))*abs(Y(1)-Y(2));` |
| Python | `P/medial_axis.py:214-216` | `if not ma.any(): MAD = np.full_like(D, hmax)` |

`bwdist` of an image with no true pixel is `Inf` everywhere, so MATLAB gets `h = hmax`. Python uses
`MAD = hmax`, so `h = (|D| + hmax) / R`. At the boundary that is `hmax / R`.

**When the axis is empty.** On a round domain the flux test finds a blob at the centre. The Python
thinning shrinks the blob to one pixel. The next step removes single pixels, so nothing is left. This
happened on every disk tried: radius 0.3, 0.5, 1.0, 1.03 and 2.0, and a 96-vertex polygon.

**Small example.** Disk of radius 1, `R = 2`, `hmax = 0.2`, spacing 0.05. The feature size is 1
everywhere, so `1 / R` is above `hmax` and `h` must be 0.2.

```text
Python  h = 0.100 at the boundary, rising to 0.200 at depth 0.2
MATLAB  h = 0.200 everywhere, whether its thinning leaves an axis or not
```

**Size of the effect.** `triangulate(h_max=0.25, h_min=0.05, seed=0)`:

| Domain | No medial term | `"grid"`, Python | `"grid"`, empty axis as `Inf` |
|---|---|---|---|
| Disk, radius 1 | 55n, q 0.81/0.951 | 74n, q 0.69/0.928 | 55n, q 0.81/0.951 |
| Disk, radius 0.4 | 9n, q 0.78/0.907 | 18n, q 0.63/0.863 | 9n, q 0.78/0.907 |
| Square | 30n | 112n | 112n, same mesh quality |
| L shape | 45n | 169n | 169n, same mesh quality |

For a disk smaller than `R * hmax` neither rule is right. At radius 0.3 the correct size is 0.15. Python
gives 0.10 to 0.20, and the `Inf` rule gives 0.20.

**Reach.** Default `triangulate()`: no. `medial_method="grid"`: yes. `build_h(medial_scale=...)`: yes.
`channel_refine=True`: only with `boundary="free"`, through `build_h`; no round domain was run on that path.

**Recorded?** No.

**Recommendation: fix.** Use `np.inf` in place of `hmax`. Domains with a medial axis do not change.

### 2b. A different thinning algorithm

| | Source | Line |
|---|---|---|
| MATLAB | `M/05_Medial_Axis/MedialAxisFunction.m:82-83` | `MA = bwmorph(MA,'skel',inf');` then `MA = bwmorph(MA,'clean',inf');` |
| Python | `P/medial_axis.py:185-186` | `ma = _skeletonize_zhang_suen(ma)` then `ma = _remove_isolated(ma)` |

The Python docstring says that Zhang-Suen thinning gives "an equivalent 1-pixel skeleton with the same
preservation semantics". That is not correct. MathWorks documents that `'skel'` preserves the Euler
number ([bwmorph](https://www.mathworks.com/help/images/ref/bwmorph.html)), so an object cannot
vanish. The Python version deletes objects:

```text
2 by 2 block                              0 of 4 pixels left
diagonal line, 2 pixels wide, 12 long     1 of 23 pixels left
```

**Size of the effect.** The exact `bwmorph` algorithm cannot be reproduced here. The comparison uses a
thinning that keeps topology (`_thin` in `src/admesh/medial_vdt.py`), so these numbers show how much the
result depends on the algorithm. They are not the difference from MATLAB.

- Straight channels of width 0.2, 0.3 and 0.4 at 0, 20, 30 and 45 degrees, spacing 0.05: the mean of `h`
  divided by the exact value is 0.93 to 1.06 in Python and 0.98 to 1.14 with the topology-keeping version.
  No axis was lost.
- Square, L, dumbbell and funnel: the mean ratio between the two is 1.01 to 1.03. Single cells near
  corners differ by a factor of 0.5 to 2.4.
- Disks: the axis is lost, which leads to 2a.

This corrects an earlier claim in the audit. The deletion of small blocks is real, but it showed no harm in
channels. The harm on disks goes away with the fix in 2a.

**Reach.** The same calls as 2a.

**Recorded?** No. The docstring says that `docs/PORTING_NOTES.md` has an entry. It has none.

**Recommendation: document as intended**, and correct the docstring.

## 3. The ADMESH version of the mesh solver

These differences are in `distmesh2d_admesh`, which runs only for a `PTS` target, through
`admesh.routine.triangulate(pts, ...)`. The public `admesh.triangulate()` never calls it. The one exception
is the cleanup step in 3c, which `distmesh2d` shares.

Each variant below was made by changing one line in a scratch copy of the function. Eight cases were run:
square, L, 96-vertex disk and dumbbell, each with a uniform size (0.1) and a graded size (0.05 to 0.15), seed 0.

### 3a. Retriangulation tolerance

| | Source | Line |
|---|---|---|
| MATLAB driver | `M/01_ADMESH_Routine/ADmeshRoutine.m:272` | `gui.MESH = distADMESH(PTS,Dist,H,...)` |
| MATLAB | `M/10_Distmesh_2d/distADMESH.m:38` | `ttol    = .01;` |
| MATLAB, older file | `M/10_Distmesh_2d/distmesh2d.m:38` | `ttol    = .5;` |
| Python | `P/distmesh.py:690` | `ttol = 0.5` |

The Python function is a port of `distmesh2d.m`. The driver calls `distADMESH.m`. The two files are the
same algorithm apart from `ttol`. `distmesh2d.m` cannot run with the helper files next to it: line 56 calls
`rejectionMethod(p,phi.f,MeshFun,geps)`, but `rejectionMethod.m:1` takes two arguments.

| Case | Python, 0.5 | MATLAB, 0.01 |
|---|---|---|
| Square, uniform | 110n, q 0.60/0.963 | 126n, q 0.75/0.976 |
| L, uniform | 176n, q 0.35/0.975 | 190n, q 0.70/0.981 |
| Dumbbell, uniform | 261n, q 0.54/0.974 | 261n, q 0.75/0.976 |
| Disk, uniform | 362n, q 0.77/0.986 | 362n, q 0.84/0.988 |
| Disk, graded | 338n, q 0.72/0.982 | 338n, q 0.74/0.981 |
| Square, L and dumbbell, graded | 91n, 108n, 139n | same node count and minimum quality |

**Recorded?** No. **Recommendation: fix, low priority.** Minimum quality rose in five of eight cases and
fell in none. Only the `PTS` path changes.

### 3b. The iteration counter starts at 0

| | Source | Line |
|---|---|---|
| MATLAB | `M/10_Distmesh_2d/distADMESH.m:88` | `for k = 1:niter` |
| MATLAB | `M/10_Distmesh_2d/distADMESH.m:162`, `:204` | `mod(k,densityctrlfreq) == 0`, `if k > (niter-50)` |
| Python | `P/distmesh.py:741-742`, `:765`, `:815` | `k = 0`, `while k < niter:`, then the same tests on `k` |

Density control runs at the 76th pass, not the 75th. The best mesh is chosen from the last 49 passes, not
the last 50. In seven of eight cases nodes, triangles and quality were the same. The graded L kept 108 nodes
and its minimum quality went from 0.65 to 0.69 with the MATLAB count.

**Recorded?** No. **Recommendation: leave.** Change it only together with 3a.

### 3c. Boundary cleanup repeats

| | Source | Line |
|---|---|---|
| MATLAB | `M/10_Distmesh_2d/distADMESH.m:221`, `BoundaryCleanUp.m:64` | `T = BoundaryCleanUp(P,T,C);`, one pass that ends with `t(badT,:) = [];` |
| Python | `P/distmesh.py:399-403` | `while t.size and len(t) != prev:` around the single pass |

**Small example.** Points (0,0), (1,0), (0.5,0.02), (0.5,0.05), (0.5,1) and triangles
`[0,1,2] [0,2,3] [1,3,2] [0,3,4] [1,4,3]`. The first triangle is a sliver on the boundary. Removing it
exposes two more. MATLAB keeps 4 triangles, Python keeps 2.

**Effect on real meshes: not reproduced.** One pass and repeated passes gave the same mesh in all eight cases
above. The step also runs in the default `triangulate()` (`P/distmesh.py:300`). In 100 default calls (5 domains,
2 sizes, 5 seeds, both boundary modes) it removed no triangle at all.

**Recorded?** In the docstring of `_boundary_cleanup`, not in `docs/PORTING_NOTES.md`.
**Recommendation: document as intended.**

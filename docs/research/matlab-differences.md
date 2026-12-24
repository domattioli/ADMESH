# Differences between the Python port and the MATLAB source

Checked on 2026-12-24 against `development` at 676dcb2. Line numbers refer to that commit.

**Update, 2026-12-24.** Sections 1, 2a and 4b are fixed. "Python" in those sections, and in the table of narrow
channels in 4c, means the code before the fixes. `docs/PORTING_NOTES.md` has an entry for each fix and for
each difference that stays, with new numbers for the narrow channels.

**How it was checked.** Neither MATLAB nor Octave is available here. Each MATLAB formula was
transcribed into a scratch script and run on the same input as the Python function. Results marked
"MATLAB" come from those transcriptions, not from MATLAB. The scripts are not in the repository.

**Not checked.** The files in `src/matlab/admesh_library/` were not compared with the pinned commit
`19b2eb9`, because this session has no access to `domattioli/QuADMesh-MATLAB`.

**Paths.** `M/` is `src/matlab/admesh_library/`. `P/` is `src/admesh/_stages/`. All `P/` modules named
here are locked ports.

**Mesh notation.** "655n, q 0.54/0.966" means 655 nodes, minimum quality 0.54, mean quality 0.966.

**Reach of the default call.** `triangulate()` without a size field uses none of the size-field stages.
Its solver is `distmesh2d` in `P/distmesh.py`, a canonical Persson version that is not a port of an
ADMESH MATLAB file.

## Summary

| Section | Difference | Size of the effect | Recommendation |
|---|---|---|---|
| 1 | `build_h` does not limit the size gradient far from the boundary | Up to 10x too steep with a depth step; mesh of 473 instead of 879 nodes | Fix |
| 2a | An empty medial axis counts as `hmax`, not infinity | 74 instead of 55 nodes on a disk | Fix |
| 2b | Zhang-Suen thinning replaces `bwmorph` | Mean `h` within 7% of exact in channels | Document |
| 3a | `ttol` is 0.5, the MATLAB driver uses 0.01 | Lower minimum quality in 5 of 8 cases, `PTS` path only | Fix, low priority |
| 3b | The iteration counter starts at 0 | One of 8 meshes changed | Leave |
| 3c | Boundary cleanup repeats | Not reproduced in a mesh | Document |
| 4a | The grid can have one node past the box | None measured (2e-15) | Document |
| 4b | The grid is not padded by `hmax` | Minimum quality 0.08 to 0.33 instead of 0.20 to 0.72 with `build_h` | Fix |
| 4c | Curvature uses a 4th-order stencil | More accurate on disks; too fine in channels 4 cells wide | Document |
| 4d | `lsqr` at default tolerance replaces `\` | Up to 1e-4 on depths of 46 to 80 | Fix, low priority |

None of these changes a default `triangulate()` mesh.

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
above. The step also runs in the default `triangulate()` (`P/distmesh.py:300`). In 100 `triangulate()`
calls (5 domains, 2 sizes, 5 seeds, both boundary modes) it removed no triangle at all.

**Recorded?** In the docstring of `_boundary_cleanup`, not in `docs/PORTING_NOTES.md`.
**Recommendation: document as intended.**

## 4. Background grid, curvature and gap filling

### 4a. One node past the box

| | Source | Line |
|---|---|---|
| MATLAB | `M/02_Create_Background_Grid/CreateBackgroundGrid.m:54` | `[X,Y] = meshgrid(xmin:delta:xmax,ymin:delta:ymax);` |
| Python | `P/background_grid.py:92`, `P/distance.py:42` | `xs = np.arange(xmin, xmax + 0.5 * delta, delta)` |

The MATLAB range stops at or before `xmax`. The Python range goes one node further when the last partial
cell is longer than half a cell.

```text
length 1.2,  spacing 0.7    MATLAB  2 nodes, last 0.70    Python  3 nodes, last 1.40
length 1.03, spacing 0.05   MATLAB 21 nodes, last 1.00    Python 22 nodes, last 1.05
length 1.2,  spacing 0.5    3 nodes in both
```

**Size of the effect.** On a grid padded as in MATLAB, the extra node changed `h` inside the domain by at most
2e-15 (L, dumbbell and disk with `build_h`, spacing 0.047). On the unpadded Python grid it is useful, because it
covers the edge of the box (see 4b).

**Reach.** Every caller of `eval_sdf_grid`: `build_h`, `medial_method="grid"`, `channel_refine=True` with
`boundary="free"`, and `PTS.from_domain`. Default `triangulate()`: no.

**Recorded?** Partly. `docs/PORTING_NOTES.md` (stage 02) records the substitution, but says that it reproduces
MATLAB's inclusive range. That fails when the last partial cell is longer than half a cell. The matching count
in the note is for one unit-square fixture.

**Recommendation: document as intended.** This corrects the earlier claim, which rated the extra node as a
defect. The missing padding matters, not the extra node.

### 4b. No padding around the box

| | Source | Line |
|---|---|---|
| MATLAB | `M/02_Create_Background_Grid/CreateBackgroundGrid.m:42-45` | `xmin = min(points(:,1))-hmax;` and the same for the other three sides |
| Python | `P/mesh_size.py:275` | `X, Y, D = eval_sdf_grid(domain.fd, domain.bbox, delta)` |
| Python | `P/mesh_size.py:341` | `bounds_error=False, fill_value=hmax` |

MATLAB builds the grid on a box that is larger by `hmax` on every side. `build_h` uses the bare box. Any point
outside the last grid node then gets `h = hmax`. The mesh solver asks for such points, because nodes can
leave the domain before they are pulled back. The outermost grid cells are also never gradient limited.

**Small example.** Channel of length 1.06 and width 0.1, `build_h(base=0.2, medial_scale=0.1)`, at a point 0.004
from the right end. The spacing is 0.05, so the last grid node is at 1.05.

```text
Python                      h = 0.200
Python, padded by hmax      h = 0.026
```

**Size of the effect.** `build_h(base=0.2, medial_scale=0.1, curvature_scale=0.1)` with its default spacing, mesh
from `admesh._stages.routine.triangulate(h0=0.025)`. Minimum quality for seeds 0 to 4:

| Domain | Python | Padded by `hmax` |
|---|---|---|
| L shape | 0.15 0.15 0.13 0.15 0.08 | 0.68 0.71 0.72 0.64 0.60 |
| Dumbbell | 0.16 0.18 0.12 0.16 0.16 | 0.69 0.71 0.63 0.68 0.70 |
| L shape, turned 20 degrees | 0.15 0.29 0.32 0.15 0.33 | 0.20 0.59 0.53 0.59 0.47 |
| Dumbbell, turned 20 degrees | 0.16 0.08 0.22 0.22 0.23 | 0.64 0.53 0.57 0.60 0.65 |

Node counts are about the same in both columns. For the two unturned domains, moving outside points
back into the box before the lookup gives the same gain (0.58 to 0.73). So the fill value is the cause there.
For the turned domains that change does nothing, and only padding helps.

**Reach.**

- Default `triangulate()`: no.
- `build_h`: yes, as shown.
- `channel_refine=True` with `boundary="free"`: the mesh changes, but quality showed no clear gain. Over the same
  domains and seeds, the minimum quality was 0.17 to 0.59 without padding and 0.17 to 0.64 with it.
- `channel_refine=True` with the default `boundary="fixed"`: no, not for polygon domains.
- `medial_method="grid"`: this path also uses the bare box, but moves outside points to the edge of the grid.
  One seed on the two turned domains gave 249 and 498 nodes without padding, 255 and 516 with it.

**Recorded?** No. The stage 02 note covers only the padding of `create_background_grid`, which `build_h`
does not call.

**Recommendation: fix.** Pad the box by `hmax` inside `build_h`. Of all the differences in this report, this one
does the most harm to mesh quality. It was missing from the earlier audit report.

### 4c. A higher-order curvature stencil

| | Source | Line |
|---|---|---|
| MATLAB | `M/04_Curvature_Function/CurvatureFunction.m:50` | `kappa = abs(divergence(X,Y,gradD.x./m,gradD.y./m));` |
| Python | `P/curvature.py:142-144` | `dnx_dx, _ = grad_sdf(nx, delta)`, `_, dny_dy = grad_sdf(ny, delta)`, `kappa = np.abs(dnx_dx + dny_dy)` |

`divergence` uses 2nd-order differences over 3 cells. `grad_sdf` uses 4th-order differences over 5 cells.

**Size of the effect on disks.** Largest curvature error in the band `|D| <= 2*hmin`, with `hmin = 0.025`,
`hmax = 0.2`, `K = 20`:

| Radius | Spacing | Python | MATLAB | `h`, Python / MATLAB |
|---|---|---|---|---|
| 1.0 | 0.05 | 0.00% | 0.20% | 0.999 to 1.002 |
| 0.3 | 0.05 | 0.40% | 2.81% | 0.988 to 1.019 |
| 0.3 | 0.025 | 0.03% | 0.66% | 0.997 to 1.005 |
| 0.1 | 0.025 | 12.3% | 12.9% | 0.998 to 1.000 |
| 0.1 | 0.0125 | 1.2% | 4.8% | 0.992 to 1.000 |

**Size of the effect in narrow channels.** The direction to the boundary flips at the centreline of a channel.
Both stencils read that flip as high curvature, and the wider one reads it from further away. Straight
channels, true curvature 0, `build_h(base=0.2, curvature_scale=0.1)` with its default spacing 0.05. The mean
`h` in the middle section should be close to the 0.18 of the wide channels:

| Width | Python | Python, padded | MATLAB formula, padded |
|---|---|---|---|
| 0.10 | 0.025 | 0.026 | 0.027 |
| 0.15 | 0.084 | 0.027 | 0.028 |
| 0.20 | 0.078 | 0.044 | 0.158 |
| 0.25 | 0.172 | 0.079 | 0.173 |
| 0.30 | 0.177 | 0.179 | 0.179 |

So a channel 4 cells wide gets elements about half the size that MATLAB would give. Channels 2 to 3 cells wide are
too fine in both.

**Reach.** Default `triangulate()`: no. `medial_method="grid"`: no. `build_h(curvature_scale=...)`: yes.
`channel_refine=True`: only with `boundary="free"`.

**Recorded?** No. The comment at `P/curvature.py:140-141` says that `docs/PORTING_NOTES.md` has a note. It has none.

**Recommendation: document as intended**, and mention the narrow channels. The fix in 4b makes this effect
larger at widths of 0.15 to 0.25, so measure the two together.

### 4d. Gap filling with a loose solver tolerance

| | Source | Line |
|---|---|---|
| MATLAB | `M/13_In_Paint_NaNs/inpaint_nans.m:189` | `B(nan_list(:,1))=fda(k,nan_list(:,1))\rhs(k);` |
| Python | `P/inpaint.py:154` | `x = lsqr(sub, sub_rhs)[0]` |

`\` solves the least-squares system directly. `lsqr` iterates and stops at a relative tolerance of 1e-6.

**Size of the effect.** Square block of missing cells in a smooth depth field with values from 46 to 80,
compared with a direct least-squares solution of the same system:

| Block | Largest error |
|---|---|
| 3 by 3 | 9e-14 |
| 10 by 10 | 4e-6 |
| 20 by 20 | 2e-5 |
| 40 by 40 | 1e-4 |

These errors do not matter for a mesh. They are above the repository's reference tolerance of 1e-8 for blocks
from 10 by 10 up. With `atol=1e-12, btol=1e-12` the 40 by 40 error falls to 5e-11.

**Reach.** Only `build_h(bathymetry=...)` when the bathymetry has missing values on the grid.

**Recorded?** No. The 2026-06-13 note about this module covers another defect.

**Recommendation: fix, low priority.** Tighten the two tolerances.

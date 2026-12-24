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

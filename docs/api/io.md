# I/O: ADCIRC `fort.14` and Gmsh

ADMESH reads and writes ADCIRC v55 `fort.14` and Gmsh 2.2 ASCII `.msh`.

## Depth

`Mesh.bathymetry` is elevation, positive up: water 10 m deep is `-10`. Files hold
depth, positive down, as ADCIRC defines it: the same node has `10` in `fort.14` and
in `.msh`. The readers and writers change the sign, so do not change it yourself.
CHILmesh uses the same sign in its files.

- A new mesh takes its depths from `Domain.bathymetry`. `Domain.from_mesh` and
  `load_domain_from_fort14` fill it from the old mesh, linear in each triangle.
- `write_fort14` warns when a mesh has no depth, because the file then holds
  depth 0 at every node.
- ADMESH 1.2.0 and earlier wrote elevation to `.msh`, the opposite sign. Files of
  this version say in a `$Comments` section that they hold depth. `read_msh` warns
  about a file with values and without that line. Pass `z="elevation"` for a file
  from ADMESH 1.2.0 or earlier, and `z="depth"` for one from CHILmesh or another
  tool that writes depth.

## Boundary codes of generated meshes

`triangulate()` labels the boundary rings of a new mesh with ADCIRC's codes
(`IBTYPE`):

| Ring | Code | Meaning in ADCIRC | Gmsh label |
|---|---|---|---|
| outer coast of each part | 0 | external boundary, no flow through the wall, free slip | `land` |
| island | 1 | internal boundary, no flow through the wall, free slip | `island_slip` |

- Each ring repeats its first node as its last node. ADCIRC closes only island
  codes itself, so an open list with code 0 would leave a gap in the coast.
- The direction of a ring decides its code: counterclockwise is coast,
  clockwise is island. A ring that touches itself at a single node gets one
  code, from the sign of its whole area.
- `admesh.mesh_boundaries(nodes, elements)` gives the same rings and codes for any
  triangle mesh.
- No open ocean is written. To add one, split the coast ring into an open
  segment (`is_open=True`) and a land segment with code 0 that starts and ends
  at the ends of the ocean.
- Segments that you declare in `Domain.bc_segments` are used as they are.
- `BoundaryType(0)` is named `OPEN`. Use `segment.is_open` to find open ocean,
  because `segment.bc_type == BoundaryType.OPEN` is also true for the coast.

### Files from ADMESH 1.2.0 and earlier

Older versions wrote code 1 on every ring, also on the coast, and did not repeat
the first node. Nodes and triangles are the same. Such files still load, and
`read_fort14` followed by `to_fort14` returns them unchanged. ADCIRC closes a
ring with code 1 itself, so an unedited file still describes the same walls.

The conversion below also repairs a boundary section that holds the node numbers
of another mesh, a fault of 1.2.0 and earlier. If `read_fort14` refuses the
file, make the mesh again. For a `.msh` file use `read_msh` and `to_msh` in the
same way, with `z="elevation"` in `read_msh` if the file has depths.

Convert an old file before you add an open boundary to it, or before you use it with
tools that tell coast from islands by the code, such as SCHISM with WWM,
adcircpy, pyschism, OCSMesh or ADMESH+. Do not use this on files with open
boundaries or weirs:

```python
import dataclasses
import admesh

mesh = admesh.read_fort14("old.14")
rings = admesh.mesh_boundaries(mesh.nodes, mesh.elements)
dataclasses.replace(mesh, boundaries=rings).to_fort14("new.14")
```

If your own code joins the last node of a segment to the first, for example with
`np.roll(segment.node_ids, -1)`, drop the repeated node before that. The evidence
behind the codes is in [the research note](../research/fort14-boundary-codes.md).

## ADCIRC `fort.14`

### read_fort14

::: admesh.read_fort14

### write_fort14

::: admesh.write_fort14

### Fort14ParseError

::: admesh.Fort14ParseError

## Gmsh 2.2

### read_msh

::: admesh.read_msh

### write_msh

::: admesh.write_msh

### GmshParseError

::: admesh.GmshParseError

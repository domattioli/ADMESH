# I/O: ADCIRC `fort.14` and Gmsh

Round-trip read and write for the ADCIRC v55 `fort.14` mesh format and the
Gmsh 2.2 ASCII `.msh` format.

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

Convert an old file if you add an open boundary to it, or if you use it with
tools that tell coast from islands by the code, such as SCHISM with WWM,
adcircpy, pyschism, OCSMesh or ADMESH+. Do not use this on files with open
boundaries or weirs:

```python
import dataclasses
import numpy as np
import admesh

def signed_area(points):
    x, y = (points - points[0]).T
    return 0.5 * (x @ np.roll(y, -1) - y @ np.roll(x, -1))

mesh = admesh.read_fort14("old.14")
rings = []
for segment in mesh.boundaries:
    ids = segment.node_ids
    code = 0 if signed_area(mesh.nodes[ids]) > 0 else 1  # counterclockwise is coast
    if ids[0] != ids[-1]:
        ids = np.append(ids, ids[0])
    rings.append(admesh.BoundarySegment(node_ids=ids, bc_type=code, is_open=False))
dataclasses.replace(mesh, boundaries=tuple(rings)).to_fort14("new.14")
```

Your own code may need a change too. If it joins the last node of a segment to
the first, for example with `np.roll(segment.node_ids, -1)`, drop the repeated
node before that. The evidence behind the codes is in
[the research note](../research/fort14-boundary-codes.md).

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

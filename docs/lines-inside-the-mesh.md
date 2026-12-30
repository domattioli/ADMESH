# Lines inside the mesh

`Domain.constraints` holds lines inside the domain, such as the center line of a channel or the crest of a levee. `triangulate()` puts nodes on each line and makes every piece between two nodes an edge of the mesh.

```python
import numpy as np
import admesh

outline = [(0, 0), (10, 0), (10, 6), (0, 6)]
x = np.linspace(0, 10, 200)
channel = np.column_stack([x, 3 + np.sin(x)])
levee = [(2, 1), (6, 1)]

domain = admesh.Domain.from_polygon(outline, constraints=[channel, levee])
mesh = admesh.triangulate(domain, h_max=0.5)

for chain in mesh.constraints:
    print(len(chain), "nodes from", mesh.nodes[chain[0]], "to", mesh.nodes[chain[-1]])
```

`Domain` is frozen. To add lines to an existing domain, make a copy: `dataclasses.replace(domain, constraints=lines)`.

## Rules

- Each line is an `(N, 2)` array with at least two different points. The domain needs an outline and `boundary="fixed"`, the default.
- Ends and sharp corners become nodes. Between them, the spacing follows the element size, so the other points of the line need not become nodes. The line may shift by up to a tenth of the element size, which removes the steps of a line traced on a raster.
- Lines that cross share a node there. The part of a line outside the domain is cut off with a warning.
- A line that ends closer than half an element to the shore or to another line is joined to it.
- `Mesh.constraints` has one array of node ids for each piece between two ends or junctions. Files do not store it, and meshes made from this mesh do not have it.
- If a line cannot be made of mesh edges, `triangulate()` raises a `ValueError` that names the place.

## Smaller elements at bends

With an `h_min`, the element size on a line is half the radius of its curve, but not below `h_min`. Away from the line the size grows by `gradation` per unit of length (default 0.2). Without an `h_min` the lines do not change the element size.

## Quality

Lines that run much closer together than the element size, or that meet at a small angle, force thin triangles. The quality gate can then raise; pass `quality_gate=None` to accept them. A warning names one place where lines come too close.

## Source of the idea

Kang and Kubatko (2024), [doi:10.5194/gmd-17-1603-2024](https://doi.org/10.5194/gmd-17-1603-2024), space nodes on such lines by curvature and let the lines refine the mesh around them. This is an independent implementation. ADMESH+, their MATLAB program, also finds the lines in elevation data; ADMESH does not.

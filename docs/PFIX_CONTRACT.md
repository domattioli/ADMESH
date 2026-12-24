# Fixed points

Every point in `Domain.pfix` that lies in the domain is a node of the mesh, with exactly the same coordinates (one exception with a free boundary is below). Use it for places that must keep their position when the domain is meshed again, such as an inlet, a gauge or the end of a structure.

```python
import admesh

outline = [(0, 0), (2, 0), (2, 1), (0, 1)]
domain = admesh.Domain.from_polygon(outline, pfix=[(1.0, 0.5)])
mesh = admesh.triangulate(domain, h_max=0.1)

assert (mesh.nodes == (1.0, 0.5)).all(axis=1).any()
```

`Domain` is frozen. To add points to an existing domain, make a copy: `dataclasses.replace(domain, pfix=points)`. `triangulate()` has no `pfix` argument.

## Rules

- The shape is `(K, 2)`. A single point may be a flat pair. Values that are not finite raise a `ValueError`.
- The solver never moves a fixed point, and `balance_valence` keeps it too.
- Points outside the domain are left out without a message.
- With `boundary="free"` the solver can also leave out a point that is much closer than the element size to the boundary or to another fixed point. With `boundary="fixed"` it keeps every one.
- The place of a fixed point in `mesh.nodes` is not defined. Find it by its coordinates.
- Two fixed points much closer than the element size, or one close to the boundary, make thin triangles. The quality gate can then raise; pass `quality_gate=None` to accept them.
- `pfix` holds coordinates only. If `Domain.bathymetry` is set, a fixed point gets its depth from there, like every node.

With `boundary="fixed"`, the default, all vertices of the outline and of the islands are fixed points as well.

## Tests

`tests/test_from_polygon.py`, `tests/test_api_triangulate.py` and `tests/test_structural_fuzz.py` check the coordinates bit for bit.

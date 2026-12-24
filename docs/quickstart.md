# Quickstart

This page walks through the most common ADMESH workflows: triangulating a
polygon, round-tripping an ADCIRC `fort.14`, composing a custom size
field, and loading a domain from the registry.

## Setup

```python
import admesh
import numpy as np
```

All examples assume ADMESH ≥ 0.1.0.

## Triangulate a polygon

The simplest workflow: define a polygon by its vertex ring, call
`triangulate`, and read out the mesh.

```python
# Unit square with one hole.
outer = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
hole = np.array([[0.4, 0.4], [0.6, 0.4], [0.6, 0.6], [0.4, 0.6]])

domain = admesh.Domain.from_polygon([outer, hole])

mesh = admesh.triangulate(domain, h_max=0.05)

print(mesh.n_nodes, mesh.n_elements)
print("min quality:", mesh.quality.min())
```

The first ring is the outline, every further ring an island. For a single ring
pass the array itself. [`admesh.load_domain_from_json`](api/loaders.md) reads the
same rings from a file. The `admesh.Domain` constructor accepts a signed-distance
callable directly when you want full control.

## Round-trip an ADCIRC `fort.14`

```python
src = admesh.read_fort14("examples/coast.14")
src.to_fort14("examples/coast_out.14")

roundtripped = admesh.read_fort14("examples/coast_out.14")
assert src.equals(roundtripped, atol=1e-6)
```

`fort.14` files hold coordinates and depths with six decimals, hence the
tolerance; the default is `atol=1e-10`. `Mesh.equals` compares connectivity and
boundary segments exactly. The `Fort14ParseError` exception carries
`line_no / expected / actual` for any malformed input.

Weirs, pipes and periodic boundaries keep their data: `BoundarySegment` has
`back_nodes` (the 0-based node across), `heights` and `coeffs` (one row per
node). They are `None` for every other boundary.

## Build a `Domain` from an existing mesh

When you have a mesh and want to re-triangulate it with new size-field
defaults, use `Domain.from_mesh`:

```python
src = admesh.read_fort14("coastal_fixture.14")
domain = admesh.Domain.from_mesh(src)

fresh = admesh.triangulate(domain, h_min=10.0, h_max=200.0)
```

`Domain.from_mesh` extracts the outer boundary ring of every separate part
of the mesh and any interior holes, then builds a Shapely-backed SDF
plus a bathymetry interpolant from the source mesh's depth values. The
new mesh gets its depths from that interpolant, linear in each triangle of
the source. The boundary segments of the new mesh are derived from the new mesh, not
copied from the source.

## Custom size-field contribution

Pass a callable that maps `(N, 2)` points to `(N,)` desired edge lengths.
Multiple contributions can be combined via `compose_size_field`.

```python
import admesh
import numpy as np

domain = admesh.Domain.from_polygon([(0, 0), (6000, 0), (6000, 4000), (0, 4000)])

def refine_near_inlet(points):
    """Tighten edges near the inlet at x=1500, down to 50 m."""
    return np.clip(50.0 + 0.2 * np.abs(points[:, 0] - 1500.0), 20.0, 500.0)

def refine_near_island(points):
    """Tighten edges within 100 m of a circular island at (3000, 2000)."""
    d = np.linalg.norm(points - np.array([3000.0, 2000.0]), axis=1)
    return np.clip(20.0 + 0.5 * (d - 100.0), 20.0, 500.0)

mesh = admesh.triangulate(
    domain,
    h_min=20.0,
    h_max=500.0,
    user_contribs=(refine_near_inlet, refine_near_island),
    combine=np.minimum.reduce,  # take the tightest contribution at each point
)
```

The default `combine` is `np.minimum.reduce`, at every point, the tightest
of the contributions wins. Pass `np.add` or `np.maximum.reduce` to change
the policy.

Sizes that jump from small to large give poor triangles at the jump. Pass
`gradation` to limit how fast they grow: with `gradation=0.1` the element size
changes by at most 0.1 over a distance of 1.

```python
mesh = admesh.triangulate(domain, h_max=500.0, size_field=my_sizes, gradation=0.1)
```

## Load from the registry

> ⚠️ **Status as of 2026-05-15**: registry loaders are documented but the
> adapter is broken against the former registry package 0.3.x (see
> [issue #64](https://github.com/domattioli/ADMESH/issues/64)). Use file
> loaders below until the fix lands.

When the adapter is repaired, the registry workflow will be:

```python
# Discover available domains.
for mesh_id, desc in sorted(admesh.list_available_domains().items()):
    print(f"{mesh_id}: {desc}")

# Load a registered domain by id.
domain = admesh.load_domain_from_registry("BaranjaHill")
mesh = admesh.triangulate(domain)

# Or load with source metadata.
domain, meta = admesh.load_domain_with_metadata("BaranjaHill")
print(f"License: {meta.get('license')}, contributor: {meta.get('contributed_by')}")
```

## Load from a local `fort.14` or polygon file

```python
# fort.14 — full ADCIRC mesh, including boundary types.
domain = admesh.load_domain_from_fort14("examples/coast.14")

# JSON — polygon rings + fixed points.
domain = admesh.load_domain_from_json("examples/inlet.json")

# TOML — same content, TOML-formatted.
domain = admesh.load_domain_from_toml("examples/inlet.toml")
```

See [Domain loaders](api/loaders.md) for the JSON / TOML schemas.

## Pre-quad smoother

The pre-quadrangulation smoother moved to QuADMESH in 1.1.0
([ADR-002](adr/ADR-002-quad-prep-moves-to-quadmesh.md)). `quad_prep` is not yet
on PyPI, so install QuADMESH from its repository
(https://github.com/domattioli/QuADMESH) and import
`from quadmesh.quad_prep import smooth_for_quadrangulation`.
`admesh.right_iso_quality` stays in ADMESH.

## Valence balancing (issue #27)

After triangulation, you may want to balance the number of triangles
meeting at each node (the *valence*). The default targets valence 6 at
interior nodes. Boundary nodes have no target.

```python
config = admesh.BalanceConfig(max_iterations=3)
result = admesh.balance_valence_triangles(mesh, config)
balanced = result.mesh
print(f"Flipped {result.edges_flipped} edges in {result.iterations} passes")
print(f"Interior valence after: mean={result.stats_after.mean_val:.2f}")
```

No flip lowers the smallest quality of the mesh or adds a triangle with a quality below 0.3. With
`BalanceConfig(relax=True)` the nodes around a flipped edge move as well, which
allows more flips; boundary nodes stay in place. `triangulate(...,
balance_valence=True)` does the same to a mesh as it is generated. Both work on
the finished mesh, because the solver would undo the flips.

See [`BalanceConfig`](api/valence.md) for tuning the target.

## Visualization

Install the `[viz]` extra (`pip install admesh2D[viz]`) for the matplotlib
adapter:

```python
import matplotlib.pyplot as plt
from admesh.viz import plot_mesh

fig, ax = plt.subplots(figsize=(8, 6))
plot_mesh(mesh, ax=ax)
plt.show()
```

## Where to go next

- **[API Reference](api/triangulate.md)**: every public symbol documented.
- **[Porting notes](PORTING_NOTES.md)**: how the MATLAB stages map to
  Python, with recorded behavior differences.
- **[Contributing](https://github.com/domattioli/ADMESH/blob/development/CONTRIBUTING.md)**: dev setup, branch contract,
  filing issues.

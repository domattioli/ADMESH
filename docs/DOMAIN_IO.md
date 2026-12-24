# Domain I/O and Registry Integration

ADMESH loads a mesh domain from a TOML file, a JSON file, a fort.14 mesh, or the registry. `admesh.triangulate()` takes a file path, a registry name or a `Domain`.

## Quick Start

### Load from a file

```python
import admesh

mesh = admesh.triangulate("my_domain.toml", h_max=0.1)
mesh = admesh.triangulate("my_domain.json", h_max=0.1)
mesh = admesh.triangulate("existing_mesh.14", h_max=0.05)
```

A name that ends in `.14`, has no folder and is not a local file is looked up in the registry. A mistyped file name therefore gives a registry error.

### Use coordinates in memory

```python
outline = [(0, 0), (4, 0), (4, 2), (0, 2)]
island = [(1.0, 0.8), (1.5, 0.8), (1.5, 1.2), (1.0, 1.2)]
domain = admesh.Domain.from_polygon([outline, island])
mesh = admesh.triangulate(domain, h_max=0.25)
```

### Draw a domain in the browser

[admesh.domattioli.com](https://admesh.domattioli.com/) lets you draw a domain, mesh it and download the fort.14 file without installing Python.

1. Press **Draw a domain**.
2. Set **Units per grid square**, so that the drawing area has the size you need. `h_min` and `h_max` use the same unit.
3. Click to place the points of the outer boundary. Click the first point to close it.
4. Optional: draw islands inside the boundary in the same way. An island stays empty in the mesh.
5. Press **Mesh**, then **Download fort.14**.

You can drag a point, select and delete it, or undo a change. **Type or edit coordinates** does the same work from the keyboard. The page checks the drawing first and says what to fix, for example a boundary that crosses itself.

The lower left corner of the drawing area is (0, 0). The fort.14 file has zero depth. The outer coast has ADCIRC code 0 and every island has code 1 ([boundary codes](api/io.md#boundary-codes-of-generated-meshes)). Set the depths and any open boundary before you run a model.

**Download domain (.json)** saves the drawing in the [JSON format](#json-format) below, so Python can mesh the same domain:

```python
mesh = admesh.triangulate("drawn-domain.json", h_max=60)
mesh.to_fort14("drawn-domain.14")
```

## File Format Specifications

### TOML Format

File `domain.toml`:

```toml
[domain]
name = "example"
description = "Rectangle with one island"
bbox = [-85.0, 20.0, -60.0, 40.0]  # optional, computed from the rings; must hold the whole outline

# Outer boundary ring (required)
[[domain.rings]]
coords = [
    [-85.0, 20.0],
    [-60.0, 20.0],
    [-60.0, 40.0],
    [-85.0, 40.0],
]

# Interior islands (optional, repeat for multiple islands)
[[domain.rings]]
coords = [
    [-75.0, 25.0],
    [-70.0, 25.0],
    [-70.0, 30.0],
    [-75.0, 30.0],
]

# Fixed mesh vertices (optional, may be repeated; useful for re-entrant corners)
[[domain.fixed_points]]
coords = [[-85.0, 20.0], [-60.0, 40.0]]

# Metadata (optional)
[metadata]
version = "1"
contributed_by = "Your name"
license = "CC-BY-4.0"
source_url = "https://example.org/your-domain-source"
```

Load it with:

```python
domain = admesh.load_domain_from_toml("domain.toml")
```

### JSON Format

JSON holds the same fields at the top level. Each ring is a list of points, and there is no metadata section.

File `domain.json`:

```json
{
  "name": "example_domain",
  "bbox": [-1.0, -1.0, 1.0, 1.0],
  "rings": [
    [[-1, -1], [1, -1], [1, 1], [-1, 1]],
    [[-0.25, -0.25], [0.25, -0.25], [0.25, 0.25], [-0.25, 0.25]]
  ],
  "fixed_points": [[-1, -1], [1, 1]]
}
```

Load it with:

```python
domain = admesh.load_domain_from_json("domain.json")
```

### Fort.14 Format

The loader takes the domain boundary from an ADCIRC v55 fort.14 mesh, so that you can mesh it again at another resolution:

```python
domain = admesh.load_domain_from_fort14("existing_mesh.14")

coarse_mesh = admesh.triangulate(domain, h_max=0.5)
fine_mesh = admesh.triangulate(domain, h_max=0.02)
```

The rings come from the edges of the mesh, not from the boundary lists in the file. A ring inside another one is an island. A mesh in several separate parts keeps all its parts.

The file may end after its elements, or after a count of zero open boundaries. `read_fort14` then takes the boundaries from the edges of the mesh and warns.

A domain cannot hold weirs, pipes and periodic boundaries. The loader warns when the file has their data (paired nodes, heights, coefficients), because a mesh generated from the domain lacks it. `read_fort14` and `write_fort14` keep it.

## Registry Integration

Registry access calls the Valence HTTP API. No extra package is needed.

1. Set `VALENCE_TOKEN` to your access token.
2. Set `VALENCE_API_URL` when the built-in default does not apply.

Without a token, registry calls raise `RegistryAuthError` and make no network request.

```python
import admesh

# List the mesh names (the values of the dictionary are empty strings).
print(list(admesh.list_available_domains()))

# Load a domain.
domain = admesh.load_domain_from_registry("rectangular_mesh_triangle1.14")
mesh = admesh.triangulate(domain, h_max=0.1)

# The same in one step.
mesh = admesh.triangulate("rectangular_mesh_triangle1.14", h_max=0.1)

# With metadata: the name and the content hash.
domain, meta = admesh.load_domain_with_metadata("rectangular_mesh_triangle1.14")
print(meta["name"], meta["sha256"])
```

## Conventions

- Coordinates are (x, y) pairs, typically longitude/latitude for geographic domains.
- Node indices are 0-based.
- The bounding box is (xmin, ymin, xmax, ymax). The default `h_max` is its diagonal divided by 20.
- The signed distance is negative inside the domain, positive outside and zero on the boundary.
- [Fixed points](PFIX_CONTRACT.md) are optional.

## Error Handling

```python
import admesh

# File not found
try:
    domain = admesh.load_domain_from_toml("missing.toml")
except FileNotFoundError:
    print("Domain file not found")

# Invalid format
try:
    domain = admesh.load_domain_from_json("bad_domain.json")
except ValueError as e:
    print(f"Invalid domain: {e}")

# Registry not available
try:
    domain = admesh.load_domain_from_registry("some-mesh")
except admesh.registry.RegistryAuthError:
    print("Set VALENCE_TOKEN")
except admesh.registry.RegistryNotFoundError:
    print("Mesh not found in registry")
except admesh.registry.RegistryUnavailableError:
    print("Registry API unavailable")
```

`triangulate()` raises `ValueError` when a TOML or JSON file is missing.

## Built-in test domains

`admesh.domains` holds test shapes as signed distance functions. Except for `NOTCHED_RECTANGLE` they have no ring, so `triangulate` warns and uses a free boundary:

```python
import admesh.domains

domain_obj = admesh.domains.UNIT_SQUARE
domain = admesh.Domain(sdf=domain_obj.fd, bbox=domain_obj.bbox)
```

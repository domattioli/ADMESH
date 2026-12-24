# Domain descriptions

Write down a simple coastal shape in a small JSON format, and ADMESH turns it into a mesh and a `fort.14` file. A person can write the format by hand. A language model can write it too.

This is the offline half of "natural language to `fort.14`" ([issue #241](https://github.com/domattioli/ADMESH/issues/241)). ADMESH does not contain a model, does not call one, and needs no key or network for anything on this page.

## Example

The text "a circular bay 10km wide with a barrier island to the east" can be written as:

```json
{
  "units": "km",
  "outer": {"shape": "circle", "diameter": 10},
  "islands": [
    {
      "shape": "ellipse",
      "length": 4,
      "width": 0.8,
      "heading": 0,
      "position": {"direction": "east", "distance": 3}
    }
  ],
  "h_max": 0.5
}
```

The text does not give the size of the island, its distance from the centre, or the edge length. Whoever writes the description must choose them. Here the island is 4 km long from north to south, 0.8 km wide, and 3 km east of the centre.

Save the example as `bay.json` and mesh it:

```python
import json
from admesh.description import mesh_from_description

with open("bay.json") as f:
    mesh = mesh_from_description(json.load(f))

mesh.to_fort14("bay.14")
print(mesh.n_nodes, mesh.n_elements)  # 428 772
```

The mesh has two boundaries: the coast (64 nodes, code 0) and the island (20 nodes, code 1). Each list repeats its first node at the end. The lowest triangle quality is 0.73 and the mean is 0.98. Exact counts can change with the ADMESH version.

## Format

Every field is checked. An unknown field is an error.

| Field | Needed | Meaning |
|---|---|---|
| `units` | yes | `"m"` or `"km"`. Applies to every length and coordinate. |
| `outer` | yes | The outer shape. See below. |
| `islands` | no | A list of at most 50 shapes, each with a position. |
| `h_max` | no | Edge length in open water. Default: the diagonal of the outer shape's bounding box divided by 20, or the width of the narrowest shape if that is smaller. |
| `h_min` | no | Smallest edge length. When given, edges shrink towards it where the water is narrow. Without it, all edges are close to `h_max`. |

### Shapes

| `shape` | Other fields |
|---|---|
| `"circle"` | `diameter` (the full width, not the radius) |
| `"ellipse"` | `length`, `width`, `heading` |
| `"rectangle"` | `length`, `width`, `heading` |
| `"polygon"` | `vertices`: 3 to 1000 `[x, y]` points, in order around the shape |

- `length` and `width` are full sizes, not half sizes.
- `heading` is the compass direction of the length, in degrees clockwise from north: 0 is north-south, 90 is east-west.
- Lengths go from 1 m to 10,000 km. Coordinates go up to 10,000 km from the origin.

### Where things are

x points east and y points north. An outer circle, ellipse or rectangle has its centre at (0, 0). A polygon uses its own coordinates.

An island that is not a polygon needs a `position`, in one of two forms. Both give the centre of the island.

- `{"direction": "east", "distance": 3}`: measured from the centre of the outer shape. For an outer polygon, that is its centroid. The directions are `north`, `northeast`, `east`, `southeast`, `south`, `southwest`, `west` and `northwest`.
- `{"x": 3, "y": 0}`: coordinates.

A second example, with a polygon outline and both edge lengths:

```json
{
  "units": "m",
  "outer": {"shape": "polygon", "vertices": [[0, 0], [9000, 0], [9000, 6000], [3000, 7000], [0, 5000]]},
  "islands": [
    {"shape": "circle", "diameter": 1000, "position": {"x": 2000, "y": 2000}},
    {"shape": "rectangle", "length": 2000, "width": 600, "heading": 45, "position": {"direction": "east", "distance": 1500}}
  ],
  "h_min": 150,
  "h_max": 600
}
```

### Checks on the whole shape

- Each island lies fully inside the outer shape, and islands do not overlap.
- Every gap between two islands, or between an island and the coast, is at least `h_min` (or `h_max` without `h_min`).
- Every shape is at least `h_max` wide. Neighbouring polygon points are at least a quarter of `h_max` apart.
- The mesh stays under about 50,000 nodes, with at most 1,500 on the boundaries.

### Errors

`DescriptionError.errors` holds one line per problem. Each line names the field and says what is allowed. For example, a description with `"radius": 5` in place of the diameter gives:

```text
outer.radius: unknown field; allowed fields here: shape, diameter
outer.diameter: missing; give a number, the full width of the circle (twice the radius)
```

The field checks run first. The checks on the whole shape run once every field is right.

## What the compiler does

1. It converts every length to metres and rounds coordinates to the micrometre, which is what `fort.14` stores. The same shape in km and in m gives the same file.
2. It draws circles and ellipses with straight edges of at most `h_max`, at least 8 per shape. The length and width stay exact. The area is a little smaller than that of the true curve.
3. It builds an `admesh.Domain` and calls `admesh.triangulate` with a fixed seed. The same description gives the same bytes on the same machine and ADMESH build.
4. It gives the outer boundary ADCIRC code 0 (mainland) and every other boundary code 1 (island with free slip). For an island without slip, replace its segment by one with code 11 (`BoundaryType.ISLAND_NO_SLIP`).

The advisory quality gate of `triangulate` is off here, because a sharp corner in the outline limits triangle quality. Look at `mesh.quality.min()` before you use a mesh. For other meshing options, take the domain and call `triangulate` yourself:

```python
import admesh
from admesh.description import compile_description

compiled = compile_description(data)
mesh = admesh.triangulate(compiled.domain, h_max=compiled.h_max, boundary="free")
```

## How a provider plugs in

A provider is a function that you write and pass in. It takes text and returns a description.

```python
from admesh.description import description_from_text, mesh_from_description

def provider(text, previous, errors):
    # First call: previous is None and errors is ().
    # Retry: previous is the rejected answer and errors says what was wrong.
    # Call your model here and return its JSON answer as a dict.
    ...

data = description_from_text("a circular bay 10km wide ...", provider, max_attempts=3)
print(data)  # look at it before you mesh it
mesh = mesh_from_description(data)
```

- `description_from_text` checks each answer. It sends a bad answer back with the errors, up to `max_attempts` calls (3 by default, 5 at most). After that it raises `DescriptionError`.
- It returns the description, not the mesh, so that a person can check the sizes the model chose.
- There is no default provider. A call without one raises an error that says so.
- An error inside the provider, such as a lost connection, is passed on and not retried.
- The text is limited to 4,000 characters.
- An answer is only ever read as data. Nothing in it is run as code, opened as a file or fetched.

## What is not done

- No model provider, prompt or JSON schema for one.
- No command line tool and no web page.
- No water depth. `fort.14` gets a depth of 0 at every node.
- No open ocean boundary. The whole outer boundary is mainland, so a tidal model needs its open boundary set by hand.
- No inlets, channels, piers or shapes joined together. Draw them as a polygon.
- No longitude and latitude. Coordinates are plain metres.

The names on this page are in `admesh.description`. They are not in the top-level `admesh` namespace, because that namespace is covered by the version guarantee and this format can still change.

## Open choices

These need a decision before the text half is built.

1. **Provider.** Which model service, or a local model, or several behind this same function.
2. **Key.** Where the key lives: an environment variable on the user's machine, or a server that ADMESH runs. A key must never be in a web page.
3. **Cost cap.** One request makes at most 5 calls and sends at most 4,000 characters of user text. A daily or per-user limit is still needed if ADMESH pays.
4. **Where users meet it.** A command line tool, the web demo, or Python only.
5. **Missing sizes.** Whether the model fills in sizes that the text leaves out, as in the example above, or asks the user for them.

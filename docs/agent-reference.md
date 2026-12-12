# ADMESH agent reference

Moved from AGENTS.md. Read before changing layout, porting MATLAB code or adding files.

## Repository layout

```text
src/admesh/
├── _stages/              # 13 locked MATLAB-faithful stages + 3 Python-only modules
├── _cpp/                 # optional C++ distmesh accelerator
├── api.py                # Domain, Mesh, BoundarySegment, triangulate
├── fort14.py             # ADCIRC fort.14 I/O
├── gmsh.py               # Gmsh 2.2 ASCII I/O
├── loaders.py            # TOML, JSON, fort.14, and registry domains
├── size_field.py         # size-field composition
├── octree.py             # adaptive background grid
├── registry.py           # external domain registry adapter
├── valence.py            # triangle valence balancing
└── <stage>.py            # compatibility shims for _stages modules
tests/
├── test_<stage>.py
└── fixtures/             # matlab/ (.npz per case), fort14/, octree/, meshes/
scripts/
├── export_matlab_fixtures.m
├── bench_*.py
└── render_*.py
docs/
├── PORTING_NOTES.md
├── DOMAIN_IO.md
└── adr/
```

## Porting conventions

- Map one MATLAB function to one snake-case Python function. Keep private helpers
  structurally recognizable.
- Every ported function docstring cites its MATLAB path and pinned source commit.
- Replace toolbox functions with SciPy, Shapely, or NumPy equivalents and record
  behavior differences such as boundary inclusion, ordering, and tie-breaking.
- Translate MATLAB `end` to `-1` or `len(x) - 1`. Translate inclusive
  `x(i:j)` to the correct half-open Python slice after subtracting one.
- Treat numerical divergence as a defect. Do not widen tolerances to hide it.
- Add third-party dependencies to `pyproject.toml` explicitly.

Common substitutions:

| MATLAB | Python |
|---|---|
| `inpolygon(...)` | `admesh.in_polygon.in_polygon(...)` |
| `delaunay(x, y)` | `scipy.spatial.Delaunay(np.c_[x, y]).simplices` |
| `griddata(...)` | `scipy.interpolate.griddata(...)` |
| `bwdist(...)` | `scipy.ndimage.distance_transform_edt(...)` |
| `struct(...)` | dataclass or dictionary, chosen per module |
| varying-length cell array | `list[np.ndarray]` |

## Project references

- `docs/PORTING_NOTES.md`: MATLAB substitutions and behavior differences.
- `docs/DOMAIN_IO.md`: domain formats and loading API.
- `docs/adr/`: architecture decisions, including the CHILmesh boundary.
- `.github/labels.yml`: label taxonomy (type, priority, status, request, functional classes).

Related repositories are
[`QuADMesh-MATLAB`](https://github.com/domattioli/QuADMesh-MATLAB),
[`CHILmesh`](https://github.com/domattioli/CHILmesh),
[`ADMESH-Domains`](https://github.com/domattioli/ADMESH-Domains), and
[`DomI`](https://github.com/domattioli/DomI).

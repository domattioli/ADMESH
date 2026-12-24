# ADMESH

**A**dvanced, automatic, unstructured **MESH** generator for 2D shallow-water
models such as ADCIRC. This package is a Python version of the MATLAB ADMESH of
Conroy, Kubatko and West ([2012](#citing)).

ADMESH takes a 2D domain and returns a triangular mesh. The domain can be a
polygon ring (or rings with holes), an ADCIRC `fort.14` file, or a registry id.

- The 13 stage modules are ports of the MATLAB library. The
  [porting notes](PORTING_NOTES.md) list the differences.
- The package reads and writes ADCIRC `fort.14` and Gmsh 2.2 ASCII `.msh`.
  Loaders build a `Domain` from TOML, JSON or `fort.14` files.
- `triangulate_batch` meshes several domains in parallel worker processes.
- Numba compiles the hot kernels. An optional C++ accelerator runs the distmesh
  relaxation; without it, the package uses the Python and Numba code.
- [admesh.domattioli.com](https://admesh.domattioli.com/) runs the package in
  the browser. Files stay on your computer.

## Install

```bash
pip install admesh2D                 # core: NumPy, SciPy, Numba, Shapely
pip install "admesh2D[viz]"          # + chilmesh for mesh.plot()
```

The PyPI distribution is `admesh2D`. The import name is `admesh`.
Requires Python 3.11 or newer. From a clone: `pip install -e ".[dev]"`.

## First mesh

```python
import admesh

domain = admesh.load_domain_from_fort14("coast.14")
mesh = admesh.triangulate(domain)
mesh.to_fort14("out.14")
```

The [Quickstart](quickstart.md) has more examples.

## API

| Function                     | Returns         | Purpose                                  |
|------------------------------|-----------------|------------------------------------------|
| [`triangulate`](api/triangulate.md) | `Mesh`         | Build a triangular mesh on a `Domain` |
| [`Mesh`](api/types.md), [`Domain`](api/types.md), [`BoundarySegment`](api/types.md), [`BoundaryType`](api/types.md) | dataclasses | Core data types |
| [`read_fort14` / `write_fort14`](api/io.md) | `Mesh` / file | ADCIRC `fort.14` round-trip |
| [`compose_size_field`](api/size_field.md) | `SizeFieldFn` | Combine multiple size-field contributions |
| [`mesh_quality`](api/quality.md) | float, float, array | Lowest, mean and per-element equilateral quality |
| [`right_iso_quality`](api/quality.md) | float | Right-isosceles score of the mesh |
| [`quality_measures`](api/quality.md) | `QualityMeasures` | Skew quality and scaled Jacobian, to compare with other tools |
| [`load_domain_from_fort14`, `..._json`, `..._toml`, `..._registry`](api/loaders.md) | `Domain` | Build a `Domain` from a file or the registry |
| [`balance_valence_triangles`](api/valence.md) | `BalanceResult` | Edge-flip pass to balance node valence |

The 13 ported stage modules (`admesh.curvature`, `admesh.distmesh`,
`admesh.medial_axis`, etc.) can be imported directly, but carry no semver
guarantee on internal signatures.

## Project state

- Current release 1.3.0 (2026-12-24); see the [changelog](https://github.com/domattioli/ADMESH/blob/main/CHANGELOG.md). The names in the public API stay for 1.x; the changelog lists every change in behaviour.
- License: Apache-2.0.
- Source: [github.com/domattioli/ADMESH](https://github.com/domattioli/ADMESH).

## Citing

If ADMESH contributes to a publication, please cite the original paper:

> Conroy, C. J., Kubatko, E. J., & West, D. W. (2012). ADMESH: an
> advanced, automatic unstructured mesh generator for shallow water
> models. *Ocean Dynamics*, 62, 1503–1517.
> [doi:10.1007/s10236-012-0574-0](https://doi.org/10.1007/s10236-012-0574-0)

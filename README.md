<h1 align="center">
  <img src="https://raw.githubusercontent.com/domattioli/ADMESH/main/docs/assets/hero/admesh_delbay_hero.gif" alt="Animation of a Delaware Bay mesh in three stages: starting points, truss relaxation as in DistMesh, then Laplacian smoothing, which is not part of the package. Element color tracks quality from magenta (poor) to cyan (equilateral)." width="100%">
</h1>

<p align="center"><sub>The last stage of the animation, Laplacian smoothing, is not part of the package.</sub></p>

<p align="center">
  <strong>An ADvanced, automatic unstructured MESH generator for 2D shallow-water models</strong>
</p>

<p align="center">
  <strong><a href="https://scholar.google.com/citations?user=IBFSkOcAAAAJ&hl=en">Dominik Mattioli</a><sup>1†</sup>, Colton Conroy, Dustin West, <a href="https://scholar.google.com/citations?user=mYPzjIwAAAAJ&hl=en">Ethan Kubatko</a><sup>2</sup></strong><br>
  <sup>†</sup>Corresponding author | <sup>1</sup>Unaffiliated | <sup>2</sup>Ohio State University (<a href="https://ceg.osu.edu/computational-hydrodynamics-and-informatics-laboratory"><img src="https://img.shields.io/badge/The%20CHIL-a7b1b7?labelColor=ba0c2f&logo=data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iNCIgeT0iMiIgd2lkdGg9IjE2IiBoZWlnaHQ9IjIwIiByeD0iNyIgZmlsbD0iI2ZmZmZmZiIvPjxyZWN0IHg9IjguNSIgeT0iNyIgd2lkdGg9IjciIGhlaWdodD0iMTAiIHJ4PSIzIiBmaWxsPSIjYmEwYzJmIi8+PC9zdmc+" alt="CHIL"></a>)
</p>

<p align="center">
  <a href="https://pypi.org/project/admesh2D/#history"><img src="https://img.shields.io/github/v/release/domattioli/ADMESH?include_prereleases&label=release" alt="Latest release, including pre-releases"></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/python-3.11%2B-blue" alt="Python 3.11+"></a>
  <a href="https://github.com/domattioli/ADMESH/actions/workflows/tests.yml"><img src="https://github.com/domattioli/ADMESH/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <a href="https://github.com/domattioli/ADMESH/issues"><img src="https://img.shields.io/github/issues/domattioli/ADMESH.svg" alt="Open issues"></a>
  <a href="https://doi.org/10.5281/zenodo.20264085"><img src="https://zenodo.org/badge/DOI/10.5281/zenodo.20264085.svg" alt="DOI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache%202.0-blue.svg" alt="License"></a>
</p>

ADMESH takes a 2D domain, such as a coast with islands, and returns a triangular mesh for shallow-water models such as ADCIRC. The domain can be a polygon, an existing `fort.14` file or a mesh from the Valence registry. ADMESH reads and writes `fort.14` and Gmsh 2.2 files. The [browser app](https://admesh.domattioli.com/) runs it without an installation.

## Table of Contents

[Installation](#installation) | [Quick start](#quick-start) | [Valence registry](#meshes-from-the-valence-registry) | [How it works](#how-it-works) | [Limitations](#limitations) | [Status & Roadmap](#status--roadmap) | [Citation](#citation) | [Documentation and license](#documentation-and-license)

## Installation

```bash
pip install admesh2D                 # Python 3.11 or newer
pip install "admesh2D[viz]"          # + chilmesh for mesh.plot()
```

The PyPI distribution is `admesh2D`; the import name is `admesh`. (`pip install admesh` installs an unrelated STL library.)

## Quick start

```python
import admesh
from admesh import domains

# Built-in domain, uniform sizing at h_max.
mesh = admesh.triangulate(domains.NOTCHED_RECTANGLE, h_max=0.2)
mesh.to_fort14("notched.14")
```

With your own outline, and small elements near the coast:

```python
outline = [(0, 0), (40, 0), (40, 20), (0, 20)]
island = [(10, 8), (15, 8), (15, 12), (10, 12)]
domain = admesh.Domain.from_polygon([outline, island])

def size(points):  # size field: the wanted edge length at each point
    return 0.5 + 0.2 * abs(domain.sdf(points))  # sdf: distance to the coast, negative inside

mesh = admesh.triangulate(domain, h_max=2.0, size_field=size)
```

To re-mesh an existing ADCIRC grid at a new resolution:

```python
old = admesh.read_fort14("legacy.14")
mesh = admesh.triangulate(admesh.Domain.from_mesh(old), h_max=2000.0)  # metres here
```

This prints a warning: the new coast follows the old one only to within about one element. The new mesh has no open ocean boundary; [add it](docs/api/io.md#boundary-codes-of-generated-meshes) before an ADCIRC run.

`h_max` is the target edge length in the unit of the coordinates, which is degrees for a grid in longitude and latitude. The default is 1/20 of the diagonal of the bounding box. `h_min` is the smallest size that a size field, `medial_method` or `channel_refine` can ask for. Without them it matters only if you leave out `h_max` and `h_min` is larger than the default `h_max`. `mesh` is a `Mesh` with `nodes`, `elements`, `boundaries`, optional `bathymetry` and per-element `quality`.

`bathymetry` is elevation, positive up; `fort.14` and `.msh` files hold depth, positive down. A mesh without it is written with depth 0; only the `fort.14` writer warns.

Other built-in domains: `UNIT_SQUARE`, `UNIT_DISK`, `L_SHAPE`, `ANNULUS`. [`docs/quickstart.md`](docs/quickstart.md) has more examples. [`docs/api/index.md`](docs/api/index.md) lists every function.

### Meshes from the Valence registry

Valence is a mesh service that needs a token. Sign in with GitHub at https://valence-api.iqh766c2.workers.dev . A GitHub account at least 30 days old gets a token at once. Copy it: it is shown only once. Each token allows 500 downloads per day and expires after one year.

```bash
export VALENCE_TOKEN=<your token>
```

```python
import admesh
domain = admesh.load_domain_from_registry("rectangular_mesh_triangle1.14")
mesh = admesh.triangulate(domain)
```

`admesh.list_available_domains()` lists the mesh names. See the [Registry API contract](docs/registry-api-contract.md).

## How it works

`triangulate()` places the nodes with the `distmesh2d` truss relaxation and validates the mesh. An optional size field takes the smallest of the sizes from curvature, medial axis (channel width), bathymetry and tide, on a uniform or octree background grid. The 13 stages are ported from the MATLAB library; [`docs/PORTING_NOTES.md`](docs/PORTING_NOTES.md) lists the differences.

Two branches of ADMESH descend from the [2012 original](https://github.com/coltonjconroy/ADMESH) by [Colton Conroy](https://github.com/coltonjconroy) et al. The original group's MATLAB line is ADMESH+ v3 ([OSU-CHIL/ADMESH](https://github.com/OSU-CHIL/ADMESH); [10.5281/zenodo.10009711](https://doi.org/10.5281/zenodo.10009711)), maintained by [Younghun Kang](https://github.com/Younghun-Kang) and [Ethan Kubatko](https://ceg.osu.edu/people/kubatko.3). This repository, by [Dominik Mattioli](https://github.com/domattioli), is the 2012 library in Python, with the MATLAB source alongside at [`src/matlab/`](src/matlab/).

Numba kernels cut the Western North Atlantic benchmark from 1257.5 s (v0.2.1) to 47.2 s (v0.5.0). `triangulate_batch` meshes several domains 5.09x faster on 8 workers than a serial loop. Method and tables: [`docs/BENCHMARK_DELIVERABLE.md`](docs/BENCHMARK_DELIVERABLE.md).

## Limitations

- Triangles only, in 2D. For quads use [QuADMESH](https://github.com/domattioli/QuADMESH); for 3D or anisotropy use Gmsh.
- The element size is `h_max` everywhere unless you give a size field, `medial_method` or `channel_refine=True` (finer elements in narrow channels). Sizes from depth and tide are not used by default.
- The method is the 2012 algorithm. The vector-distance-transform medial axis of [Kang & Kubatko (2024)](https://doi.org/10.5194/gmd-17-1603-2024) is the opt-in `medial_method="vdt"`; their 1D–2D constraint extraction is not implemented.
- Generated meshes carry no weirs and no open ocean boundary. Reading and writing a `fort.14` file keeps the paired nodes, heights and coefficients of weir, pipe and periodic boundaries; meshing its domain anew or writing `.msh` drops them with a warning.
- Bathymetry is carried over from a source mesh or taken from `Domain.bathymetry`, a function that gives the elevation at each point; other meshes have none.
- One process per mesh, CPU only.
- The browser app runs without Numba, so large meshes take longer than in Python.

## Status & Roadmap

Current release: 1.3.0 (2026-12-24); see [CHANGELOG](CHANGELOG.md). The names in the public API (`admesh.__all__`) stay for 1.x; the changelog lists every change in behaviour. The `admesh.<stage>` compatibility modules stay through 1.x and are removed no earlier than 2.0.

- **Now:** comparison with ADMESH+ v3 and GMesh from the published papers ([#186](https://github.com/domattioli/ADMESH/issues/186)).
- **Next:** faster single meshes ([#216](https://github.com/domattioli/ADMESH/issues/216)) and a study of grid stages on the GPU ([#218](https://github.com/domattioli/ADMESH/issues/218)).
- **Later:** meshes from a text description ([#241](https://github.com/domattioli/ADMESH/issues/241)); integration with [QuADMESH](https://github.com/domattioli/QuADMESH) (quads) and [CHILmesh](https://github.com/domattioli/CHILmesh) (mesh data structure and smoothing).

## Citation

- Algorithm: Conroy, C.J., Kubatko, E.J. & West, D.W. (2012). ADMESH: an advanced, automatic unstructured mesh generator for shallow water models. *Ocean Dynamics* 62, 1503–1517. <https://doi.org/10.1007/s10236-012-0574-0>
- This software: Mattioli, D.O., Conroy, C.J., West, D.W., Kubatko, E.J. (2026). ADMESH: automatic unstructured triangular mesh generator for 2D shallow-water models (Python). Zenodo. <https://doi.org/10.5281/zenodo.20264085>
- Upstream MATLAB line: Kang, Y. & Kubatko, E.J. (2024). An automatic mesh generator for coupled 1D–2D hydrodynamic models. *Geoscientific Model Development* 17, 1603–1625. <https://doi.org/10.5194/gmd-17-1603-2024>

Version-specific DOIs are on the [Zenodo record](https://doi.org/10.5281/zenodo.20264085).

## Documentation and license

- More pages: [`docs/DOMAIN_IO.md`](docs/DOMAIN_IO.md), [`docs/adr/`](docs/adr/), [`docs/gallery/`](docs/gallery/).
- Issues and pull requests are welcome on [GitHub](https://github.com/domattioli/ADMESH); see [`CONTRIBUTING.md`](CONTRIBUTING.md). To share a `fort.14` mesh, see [`docs/share-your-mesh.md`](docs/share-your-mesh.md).

<!-- ack -->
**Acknowledgement.** Code added after the original MATLAB port was written using AI coding tools built on Anthropic and OpenAI models. All 13 ported stages have tests; for one of them (background grid) the repository holds MATLAB output to compare with.
<!-- /ack -->

**License.** Apache-2.0; a port of the MIT-licensed ADMESH (see [`NOTICE`](NOTICE)). A non-binding request about AI training is in [`AI-TRAINING.md`](AI-TRAINING.md).

# ADMESH

Python port of `01_ADMESH_Library` from [`domattioli/QuADMesh-MATLAB`](https://github.com/domattioli/QuADMesh-MATLAB) at commit `19b2eb9f078a648daec3fd40d5d4c6e072f467ac`. Published as `admesh2D`, imported as `admesh`. Generates triangular meshes for 2D shallow-water models and reads and writes ADCIRC `fort.14` and Gmsh 2.2 files. Layout, porting conventions, substitution table and related repositories are in [docs/agent-reference.md](docs/agent-reference.md); read it before changing layout or porting code.

## Hard rules

1. The 13 original stage modules under `src/admesh/_stages/` are locked faithful ports. They must remain numerically equivalent to the pinned MATLAB source. Any change needs a written justification and MATLAB reference tests. New behavior belongs in the additive API layer. `_stages/` also holds three Python-only modules that are not MATLAB ports and are not locked: `domains.py`, `octree_grid.py`, and `octree_medial.py`.
2. Python uses 0-based indices. Convert MATLAB indexing explicitly and record non-obvious substitutions in `docs/PORTING_NOTES.md`.
3. MATLAB column-major behavior matters only at input and output boundaries. Internal arrays use normal NumPy layout.
4. MATLAB reference fixtures are read-only in Python. Regenerate them only from the pinned MATLAB source with `scripts/export_matlab_fixtures.m`.
5. The supported path must work without a C++ toolchain. `src/admesh/_cpp/` is an optional accelerator and falls back to the Python and Numba implementation.
6. Do not delete mesh fixtures or reference data.
7. Treat numerical divergence as a defect. Do not widen tolerances to hide it.

## Install, test, and run

```bash
pip install -e ".[dev]"
pytest tests/ -q             # slow tests excluded by pyproject.toml
pytest tests/ -q -m slow
matlab -batch "run('scripts/export_matlab_fixtures.m')"   # refresh fixtures; needs MATLAB
```

`triangulate()` accepts a `Domain`, a TOML or JSON polygon file, an existing `fort.14`, or a registry slug. Removed v0.1 helpers such as `domain_from_polygon()` and `domain_from_sdf()` must not be restored as public API. For coordinates in memory use `Domain.from_polygon(rings)`, the supported public constructor. Otherwise construct a `Domain` directly or use the loaders in `docs/DOMAIN_IO.md`.

`src/admesh/_stages/mesh_size.py` keeps a readable `_solve_iter_py()` and a Numba `_solve_iter_nb()`. They must agree to `atol=1e-10` on fixed input. `solve_iter()` uses Numba by default and accepts `use_numba=False` for debugging.

## Testing

- Keep one `tests/test_<stage>.py` file per faithful-port stage.
- MATLAB reference arrays live in `tests/fixtures/matlab/` (one `.npz` per case). Other fixtures: `tests/fixtures/fort14/`, `tests/fixtures/octree/`, `tests/fixtures/meshes/`.
- Default reference tolerance is `atol=1e-8, rtol=1e-6`. Document any exception.
- The binding mesh gate is structural validity: positive-area triangles, points inside the domain, and a watertight boundary.
- `quality_gate=(0.30, 0.60)` is an advisory smoke default, not an invariant. Use `(0.0, 0.0)` when a design requires disabling the check.
- `fort.14` is the only boundary where ADCIRC 1-based node IDs and positive-down depth are converted. Internal mesh indices are 0-based and elevations are positive-up.

## Branches and governance

The working branch is `development`. Releases go through a pull request from `development` to `main`. Never push directly to `main` and never force-push a shared branch. Name a feature branch `<type>/<slug>` (fix, feat, docs, chore, refactor, test), which needs no override; check existing local and remote branches first and do not create duplicate task branches.

Downstream consumer of [`domattioli/DomI`](https://github.com/domattioli/DomI). Universal rules live in DomI `.claude/policies/`; there is no pin to check.

## Commit attribution (operator rule, 2026-10-01)

No agent Co-Authored-By trailers or 'Generated with' lines in this repo's commits or PRs.

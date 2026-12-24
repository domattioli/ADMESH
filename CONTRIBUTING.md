# Contributing to ADMESH

## Dev setup

```bash
git clone https://github.com/domattioli/ADMESH.git
cd ADMESH
pip install -e ".[dev]"
```

ADMESH needs Python 3.11 or newer. For plotting, install `".[dev,viz]"` instead.

## Running tests

```bash
# Standard lane (matches CI)
pytest -m "not slow" -q

# Slow tests on real-world fixtures
pytest -m slow -q

# Specific file or test
pytest tests/test_api_triangulate.py -v
pytest tests/test_distmesh.py::test_distmesh2d_unit_square_coarse -v

# With coverage
pytest --cov=admesh --cov-report=term-missing
```

See [`tests/TESTING.md`](tests/TESTING.md) for the markers and the fixture layout.

## Branch contract

- Start your branch from `development` and name it `<type>/<slug>`, for example
  `fix/gmsh-labels`. Types: fix, feat, docs, chore, refactor, test. Never push
  to `main`.
- Never force-push to `main`, `development`, or any branch with an
  open pull request from another contributor.
- Never use `--no-verify`, `--no-gpg-sign`, or any other flag that skips
  git hooks unless a maintainer approves it in a comment on the PR.

## Filing an issue

Report bugs, feature requests and gaps in the documentation at
[github.com/domattioli/ADMESH/issues](https://github.com/domattioli/ADMESH/issues).
For a bug, include a minimal example, what you expected, what happened, the
ADMESH version (`python -c "import admesh; print(admesh.__version__)"`), and
your OS and Python version.

## Code style

- Run `ruff check src/admesh tests` and `ruff format src/admesh tests` before
  committing.
- Run `mypy src/admesh` to check types. It does not block a pull request.

## Porting rules

ADMESH is a Python port of `01_ADMESH_Library` from
[`domattioli/QuADMesh-MATLAB`](https://github.com/domattioli/QuADMesh-MATLAB)
at commit `19b2eb9f078a648daec3fd40d5d4c6e072f467ac`. These rules apply to
every change:

- The 13 original stage modules under `src/admesh/_stages/` are locked
  faithful ports. A change to one needs a written numerical justification and
  passing MATLAB reference tests. Most of these skip until you export the
  fixtures with `scripts/export_matlab_fixtures.m`. New behavior goes in the
  additive API layer.
  `domains.py`, `octree_grid.py` and `octree_medial.py` in that directory are
  Python-only and are not locked.
- Map one MATLAB function to one snake-case Python function. Each ported
  function's docstring cites its MATLAB path and the pinned commit.
- Python uses 0-based indices. Convert MATLAB indexing explicitly and record
  non-obvious substitutions and any divergence in `docs/PORTING_NOTES.md`.
- MATLAB column-major order matters only at input and output boundaries.
  Internal arrays use normal NumPy layout.
- Treat numerical divergence from the MATLAB reference as a defect. Do not
  widen tolerances to hide it. The default reference tolerance is
  `atol=1e-8, rtol=1e-6`.
- MATLAB reference fixtures under `tests/fixtures/` are read-only. Regenerate
  them only from the pinned MATLAB source with
  `scripts/export_matlab_fixtures.m`. Never delete mesh fixtures or reference
  data.
- The supported install path must work without a C++ toolchain. The C++
  accelerator in `src/admesh/_cpp/` is optional and falls back to Python and
  Numba.
- 1-based node numbers and positive-down depth are converted only where
  `fort.14` and `.msh` files are read and written. Internal mesh indices are 0-based and
  elevations are positive-up.

## Commit messages

- Prefer the conventional-commits style: `feat: ...`, `fix: ...`, `chore: ...`,
  `docs: ...`, `test: ...`, `refactor: ...`.
- Reference the issue: `Resolve #NN: ...` or `Refs #NN: ...`.
- Feature-spec commits: `spec NNN ${PHASE}: ...` (e.g. `spec 009 R1: ...`).

## Pull requests

- Target `development`, not `main`.
- Run `pytest tests/ -q` before you open it. The test workflow runs only on pull
  requests to `main` or when started by hand.
- Include a "Test plan" section in the body, or say that the PR changes only
  documentation.
- Link the issue with `Closes #NN` in the description.

## Share your mesh

To share a `fort.14` mesh, see [docs/share-your-mesh.md](docs/share-your-mesh.md).

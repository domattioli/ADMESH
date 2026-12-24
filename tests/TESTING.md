# Testing ADMESH

```bash
git clone https://github.com/domattioli/ADMESH.git
cd ADMESH
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

```bash
# Fast tests: the default, as in .github/workflows/tests.yml
pytest -q

# All tests, as in .github/workflows/tests-slow.yml
pytest -q -o "addopts=-ra"

# Coverage report, also written to coverage.json
pytest --cov=admesh --cov-report=json --cov-report=term-missing -q

# Slowest 10 tests
pytest --durations=10 -q

# Single file or test
pytest tests/test_api_triangulate.py -v
pytest tests/test_distmesh.py::test_fixmesh_removes_duplicate -v
```

## Markers

`slow` is the only marker, declared in `pyproject.toml`. It is for tests that
need real coastal fixtures (≥1 MB) or a long time. `pyproject.toml` leaves these
tests out by default.

Tests that need MATLAB `.npz` fixtures or `chilmesh` skip themselves when these
are missing.

## Fixtures

- `tests/fixtures/fort14/`: `fort.14` files; sources are in its `README.md`.
- `tests/fixtures/matlab/`: MATLAB output for the background grid, the only
  MATLAB fixture that is committed. The exporter writes the other stages to
  `tests/fixtures/<stage>/`.
- `tests/fixtures/octree/` and `tests/fixtures/meshes/`: reference data for the
  octree tests, and a `fort.14` mesh.

To make the MATLAB fixtures again, run in MATLAB:

```matlab
addpath(genpath('/path/to/ADMESH/src/matlab/admesh_library'))
cd /path/to/ADMESH
run('scripts/export_matlab_fixtures.m')  % writes .mat files
```

then `python scripts/mat_to_npz.py` to convert them to `.npz`.

## Tests of the ported stages

The stage modules are tested in two ways, in `tests/test_matlab_port.py` and in
one `tests/test_<stage>.py` per stage:

1. Values derived by hand from the MATLAB algorithm. These always run.
2. Comparison with MATLAB output. These skip when the fixture is missing.

`assert_valid_mesh(p, t, fd, geps)` in `tests/conftest.py` checks that a mesh has
positive areas and lies in the domain.

## CI

- `.github/workflows/tests.yml` runs `pytest -m "not slow" -q --tb=short` with
  Python 3.11 on pull requests to `main` and on manual dispatch. It installs
  Eigen and sets `ADMESH_REQUIRE_CPP=1`, so a missing C++ extension fails there
  and skips on your machine.
- `.github/workflows/tests-slow.yml` runs all tests with Python 3.11 and 3.12 on
  Monday 04:00 UTC, on `v*` tags and on manual dispatch.

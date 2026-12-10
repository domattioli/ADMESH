# C++ Extensions for ADMESH v1.0.0 (Alpha)

Target: pybind11-wrapped C++ distmesh2d solver using Eigen for iterative point placement.

## Architecture

- `distmesh_cpp.cpp` — main solver loop (Eigen matrix operations)
- `distmesh_module.cpp` — pybind11 binding layer
- `CMakeLists.txt` — build config

## Integration path

1. Build: `pip install -e . --no-build-isolation` (triggers `setup.py` → pybind11 build)
2. Runtime: `distmesh.py` detects `_cpp.distmesh` and dispatches to C++ path if available
3. Fallback: pure-Python Numba path if C++ not compiled (default on `main`)

## Performance

Targets (not met, never measured):

- distmesh2d: 46.5s (Numba) -> 12.0s (C++) = 3.875x improvement
- Total WNAT: 47.2s -> 12.7s = 3.7x improvement

Measured (`benchmarks/results/speed.json`, `benchmarks/bench_speed.py --runs 3`, 2026-12-10, WNAT `h_max=0.5`): median 5.34 s with NumPy, 4.40 s with C++, a ratio of 1.22x. The C++ mesh differs from the NumPy mesh by up to 0.384 in node position, so it does not pass the parity check and the ratio does not count as a verified speedup.

## Status

Pre-alpha. Branch: `cpp-distmesh` (development only, not shipped on PyPI until v1.0.0 stable).

# Optional C++ force step for distmesh

A pybind11 extension that computes one distmesh force-balance step. It is an accelerator only: the mesh is bit-identical to the one from the NumPy step, so the result does not depend on whether the extension was built.

## Files

- `distmesh_module.cpp`: the force step and its pybind11 binding. It works on raw NumPy buffers and does not use Eigen.
- `__init__.py`: `distmesh2d_step()`, which calls the extension or an equal NumPy fallback.
- `CMakeLists.txt`: optional standalone build. `pip` does not use it.
- `distmesh_cpp.cpp`: unused Eigen prototype. `setup.py` compiles it into the extension, but nothing calls it. It is the only reason the build needs the Eigen headers.
- `admesh_binding.cpp`, `pipeline.cpp`: unused stubs. No build includes them.

## How it is used

1. Build: `pip install -e .` compiles the extension when pybind11 and the Eigen headers are present, and skips it without an error otherwise. `ADMESH_REQUIRE_CPP=1` makes a missing dependency an error. `ADMESH_NO_CPP=1` skips the extension.
2. Run time: `admesh/_stages/distmesh.py` imports `_distmesh_cpp.distmesh2d_step` and uses it in both distmesh loops.
3. Fallback: the inline NumPy step in the same file.

To see which step is active: `python -c "from admesh._cpp import HAS_CPP_DISTMESH; print(HAS_CPP_DISTMESH)"`.

## Parity with NumPy

distmesh retriangulates on a movement threshold, so a difference in the last bit of one node can grow into a different mesh (#247). The comment at the top of `distmesh_module.cpp` lists the rules that keep the step bit-identical. `tests/test_cpp_parity.py` checks them on single steps and on whole meshes. The tests skip when the extension is missing; run them with `ADMESH_REQUIRE_CPP=1` to make that a failure.

## Performance

One step on 5,143 random points and 14,100 bars (Linux x86_64, shared machine, 400 calls, 2026-12-23): median 0.21 ms with the extension, 3.6 ms with NumPy. End to end the gain is small, because the force step was about 14 percent of a NumPy run on WNAT. For whole-mesh timings run `python benchmarks/bench_speed.py --runs 3`.

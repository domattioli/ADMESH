# Speed measurements

All times on this page are measured, on the Western North Atlantic (WNAT) domain unless a line says otherwise. The other benchmark commands, and the larger ENPAC 2003 benchmark (272,913 nodes), are in [`benchmarks/README.md`](https://github.com/domattioli/ADMESH/blob/main/benchmarks/README.md).

- [One mesh: NumPy and C++ force step](#one-mesh-numpy-and-c-force-step)
- [Numba kernels: 1257.5 s to 47.2 s](#numba-kernels-12575-s-to-472-s)
- [Batch meshing: 5.09x faster on 8 workers](#batch-meshing-509x-faster-on-8-workers)

## One mesh: NumPy and C++ force step

Measured 2026-12-10 on Apple Silicon with Python 3.12.13: `triangulate()` with `h_max=0.5`, median of 3 runs.

| Force step | Time | Speedup |
|---|---|---|
| NumPy | 5.34 s | 1.00x |
| C++ (optional) | 4.40 s | 1.22x |

The C++ time belongs to a different mesh: node positions differed from the NumPy mesh by up to 0.38. The run is older than the fix for that fault ([#247](https://github.com/domattioli/ADMESH/issues/247)). The two steps are now bit-identical (`tests/test_cpp_parity.py`). The force step is about 14 percent of the run time, so a faster force step cannot give more than 1.17x.

```bash
python benchmarks/bench_speed.py --runs 3 --shares
```

All runs are in [`speed.json`](https://github.com/domattioli/ADMESH/blob/main/benchmarks/results/speed.json).

## Numba kernels: 1257.5 s to 47.2 s

The signed-distance kernel and the `solve_iter` smoother were compiled with Numba in v0.5.0. End-to-end generation is 26.6x faster than in v0.2.1. The settings were `hmin=0.05`, `g=0.10`, `niter=120`. The date was not recorded.

| | v0.2.1 | v0.5.0 (Numba) |
|---|---|---|
| domain load and signed-distance build | 0.018 s | 0.017 s |
| signed distance on the grid | 1.464 s | 0.271 s |
| distmesh (points and relaxation) | 1255.0 s | 46.5 s |
| total | 1257.5 s | 47.2 s |
| nodes / elements | 49,377 / 93,655 | 49,377 / 93,642 |
| mean element quality | 0.963 | 0.962 |

The C++ force step ran the same case in 29.1 s (committed 2026-05-27, also before that fix). The time per stage is in [`version_comparison.md`](https://github.com/domattioli/ADMESH/blob/main/benchmarks/results/version_comparison.md).

Pass one `--ref <git-ref>=<label>` per version. There is no `v0.5.0` tag, so this command names `v0.5.1`:

```bash
python benchmarks/compare_versions.py --hist \
    --ref v0.5.1=v0.5.1 --ref current=dev \
    --mesh tests/fixtures/fort14/adcirc_examples/wnat_test.14 \
    --domain benchmarks/data/wnat_onur_boundary.json \
    --hmin 0.05 --g 0.10 --niter 120
```

Known fault: the script does not look in the `src/` folder of the version that it checks out. For `v0.5.1` and later it times the installed ADMESH instead of the given version.

## Batch meshing: 5.09x faster on 8 workers

`triangulate_batch` meshes several domains in parallel. The test used 8 WNAT meshes (94,777 nodes each, `h_min=0.05`, `h_max=0.10`, `max_iter=120`) on a 10-core Apple Silicon machine (4 performance and 6 efficiency cores). Times are the median of 3 runs, committed 2026-10-01. Every batch mesh is bit-identical to the serial result.

| Workers | Time for 8 meshes | Speedup | Seconds per mesh |
|---|---|---|---|
| 1 (serial loop) | 218 s | 1.00x | 27.3 |
| 2 | 133 s | 1.65x | 16.6 |
| 4 | 80 s | 2.74x | 10.0 |
| 8 | 43 s | 5.09x | 5.4 |

Each worker process needs about 0.5 s to start, so small meshes gain less. With built-in example domains of about 6,900 nodes, 8 meshes reach 2.0x and 32 meshes reach 3.8x. For a few small meshes, a plain loop is faster.

![Batch speedup on WNAT compared with small meshes, with parity and quality checks](https://raw.githubusercontent.com/domattioli/ADMESH/main/benchmarks/results/batch_wnat.png)

```bash
PYTHONPATH=src python scripts/bench_batch.py --wnat    # about 25 min
```

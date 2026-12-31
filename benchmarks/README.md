# Benchmarks

Run every command from the repository root, after `pip install -e ".[dev]"`.

| Command | What it times |
|---|---|
| `python benchmarks/bench_speed.py` | `triangulate()` on WNAT and ENPAC with NumPy, C++ and Numba; writes `benchmarks/results/speed.json` |
| `python benchmarks/evals/run.py` | a fixed set of meshes, scored for quality, speed and memory and compared with the last run; see [evals](evals/README.md) |
| `python benchmarks/bench_enpac.py` | the large-domain standard, see below |
| `python benchmarks/bench_wnat.py` | the smaller WNAT-Onur domain |
| `python scripts/bench_pipeline.py --runs 1 --fixtures square,lshape` | the time per stage; `--json PATH` saves the record |
| `python scripts/bench_batch.py --wnat` | `triangulate_batch` against a serial loop, about 25 minutes |
| `python scripts/bench_medial.py` | the three `medial_method` options; writes `benchmarks/medial_vdt.md` and `.json`; the ENPAC rows need `ADMESH_ENPAC_14=<path to the .14 file>` |
| `python benchmarks/compare_versions.py --help` | the stage times of several ADMESH versions |

[`exact_coast/`](exact_coast/README.md) compares ADMESH with other mesh
generators. The input domains are in `data/`, and earlier results are in
[`results/`](results/).

Numba compiles on the first call. `bench_speed.py` and `bench_pipeline.py` run
once before they measure, so that call is not counted.

## Large-domain standard — ENPAC 2003 (#154)

The standard large-domain benchmark is ENPAC 2003
(`EasternPacific_ENPAC2003.14` — 272,913 nodes / 531,680 elems, continental-scale
Eastern Pacific, 59.3°×41.9°).

- `python benchmarks/bench_enpac.py` times the domain load, the signed-distance
  evaluation and a coarse full `triangulate()`, and reports the mesh quality.
- It reads `benchmarks/data/enpac_boundary.json` (240 KB, the 10,365-node outer
  ring of the `.14` file). The `.14` file itself (29 MB) is in the Valence
  registry, not in this repository.
- WNAT-Onur (`benchmarks/bench_wnat.py`, about 7k nodes) is the lighter smoke
  test.

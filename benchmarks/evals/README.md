# Evals

A fixed set of meshes that shows whether a change makes ADMESH better or worse.
Run it before and after a change to the mesh generator:

```bash
python benchmarks/evals/run.py            # a few minutes; adds one line to history.jsonl
python benchmarks/evals/run.py --show     # the last run against the one before
python benchmarks/evals/run.py --full     # also a million nodes and finer raw coasts
python benchmarks/evals/run.py --solver fast
python benchmarks/evals/run.py --only raw,river --no-save
```

Commit the change first, so that the line in `history.jsonl` names it. A `+` after the commit
means that `src/` had changes that were not committed. The exit code is 1 when a score got worse.

## Cases

| Cases | What they test |
|---|---|
| `wnat_test`, `great_lakes`, `wnat_onur`, `enpac`, each `-40` and `-80` | Raw coasts with more detail than the elements can show. The number is the size of the domain in elements. |
| `baranja-6k`, `baranja-100k`, `notch-7k` | Clean outlines, one element size. The number is the node count. |
| `graded-bay` | Elements that grow by a factor of six. |
| `river-lines` | A river and a levee that must be mesh edges. |

Add cases to `cases.py`, but do not change one: its history would stop being comparable.

## Scores

Lengths are in units of the element size that the case asks for.

| Score | Meaning | Better |
|---|---|---|
| usable mesh | Worst triangle at least 0.3 and mean at least 0.6 (the default gate of `triangulate`), 99 % of the triangles in one connected part, no edge in three triangles, water area within 15 %, lines kept | yes |
| worst triangle, mean quality | 2 r / R, 1 for an even triangle | higher |
| time step | Smallest triangle height, 1 for an even triangle of the asked size. An explicit tide model can take steps in proportion to it. | higher |
| coast off by | Distance from the mesh boundary to the given coast, 95th percentile | lower |
| area off by | Relative error of the water area | lower |
| lines kept | Share of the lines that follow mesh edges | higher |
| size off by | Median relative error of the edge lengths | lower |
| seconds | One thread, fastest of two runs, after compiling | lower |
| memory added | Peak memory minus the memory before the call (Linux only) | lower |

Quality does not depend on the machine. Times do, so each run also times a fixed piece of work, the
`yardstick`, and times are compared after division by it. This corrects roughly, not exactly: judge a
change in speed by two runs on the same machine. `WORSE` in `run.py` holds the change of each score
that counts as better or worse.

## Other mesh generators

`run.py --rivals` runs Gmsh, Triangle and JIGSAW (`pip install gmsh triangle jigsawpy`) on the same
cases and writes `rivals.json`. When that file is there, a run also prints how often ADMESH is level
with the best of them or ahead.

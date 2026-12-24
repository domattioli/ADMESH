#!/bin/bash
# snapcmp.sh <name>: snapshot <name>/src and compare with base.pkl
S=/tmp/claude-0/s/555865376264/scratchpad; cd $S/api-audit; . $S/venvs/api-audit/bin/activate
[ -f base.pkl ] || $S/heavy env NUMBA_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=base/src python snap.py base.pkl
$S/heavy env NUMBA_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=$1/src python snap.py $1.pkl
python cmp.py base.pkl $1.pkl

#!/bin/bash
# runsuite.sh <branch> <fast|slow>: suite on an exported copy, so the worktree can move on
S=/tmp/claude-0/s/555865376264/scratchpad; W=/home/user/ADMESH/.claude/worktrees/agent-aec27416036a0b648
N=$(echo $1 | tr / _)_$2; D=$S/api-audit/run/$N; mkdir -p $D
git -C $W archive $1 | tar -x -C $D
find $W/src -name '*.so' -printf '%P\n' | while read f; do cp $W/src/$f $D/src/$f; done
. $S/venvs/api-audit/bin/activate; cd $D; export PYTHONPATH=$D/src
python -c "import admesh;print(admesh.__file__)"
$S/fullsuite $S/api-audit/logs/$N $2

#!/bin/bash
S=/tmp/claude-0/s/555865376264/scratchpad; R=/home/user/ADMESH/.claude/worktrees/agent-afe59d8b62e58f6fa
export ADMESH_NO_SHARE_HINT=1 NO_PROXY=127.0.0.1
node $S/draw/server.cjs $R $S/venvs/draw/bin/python 8765 & P=$!; sleep 1
timeout 200 node $S/draw/flow2.cjs; rc=$?; kill $P; exit $rc

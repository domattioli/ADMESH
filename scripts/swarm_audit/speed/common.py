import sys, warnings, os
warnings.simplefilter("ignore")
sys.path.insert(0, "/home/user/ADMESH/.claude/worktrees/agent-ad549e8f6c9fc40d3/benchmarks")
import numpy as np, admesh, time
from bench_speed import _load_domain as load, CALL_ARGS
from admesh._stages import distmesh as dm
dm._HAS_CPP = False

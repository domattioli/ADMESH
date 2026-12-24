import sys; sys.argv=['x']
src=open('/tmp/claude-0/s/555865376264/scratchpad/text/exp1.py').read().split("for h in (700")[0]
exec(src)
import time as T
run("warm",[curve(5000,5000,500,2),curve(400,2000,500,2,3000,0)],h_max=500)
run("again",[curve(5000,5000,500,2),curve(400,2000,500,2,3000,0)],h_max=500)
run("cr100 narrow gap",[curve(5000,5000,500,2),curve(400,1000,500,2,4300,0)],h_max=500,h_min=100,channel_refine=True)
run("none narrow gap",[curve(5000,5000,500,2),curve(400,1000,500,2,4300,0)],h_max=500)
run("cr250",[curve(5000,5000,500,2),curve(400,2000,500,2,3000,0)],h_max=500,h_min=250,channel_refine=True)
run("cr500",[curve(5000,5000,500,2),curve(400,2000,500,2,3000,0)],h_max=500,h_min=500,channel_refine=True)
off=np.array([5e5,4.3e6]); run("utm",[curve(5000,5000,500,2)+off,curve(400,2000,500,2,3000,0)+off],h_max=500)
off=np.array([1e7,1e7]); run("1e7",[curve(5000,5000,500,2)+off,curve(400,2000,500,2,3000,0)+off],h_max=500)

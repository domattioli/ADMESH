import time, resource
exec(open('/tmp/claude-0/s/555865376264/scratchpad/text/perf.py').read().split('go("ex",ex)')[0].replace("D.MAX_NODES=1e9",""))
_go=go
def go(t,d):
    _go(t,d); print("   rss GB",round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1e6,2),flush=True)
go("ex",ex); go("grade50",{**ex,"h_max":.5,"h_min":.05})
go("thin1000",{"units":"m","outer":{"shape":"rectangle","length":10000,"width":10,"heading":0},"h_max":10})
go("thin1000x20",{"units":"m","outer":{"shape":"rectangle","length":10000,"width":200,"heading":0},"h_max":10})
go("thin5000x10",{"units":"m","outer":{"shape":"rectangle","length":50000,"width":100,"heading":0},"h_max":10})
go("h45",{**ex,"h_max":.045})

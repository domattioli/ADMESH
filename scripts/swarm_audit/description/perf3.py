import sys
exec(open('/tmp/claude-0/s/555865376264/scratchpad/text/perf2.py').read().split('go("ex",ex); go("grade50"')[0])
go("ex",ex)
a=sys.argv[1]
if a=="h50": go("h50",{**ex,"h_max":.05})
if a=="h45": go("h45",{**ex,"h_max":.045})
if a=="thin": go("thin2500x10",{"units":"m","outer":{"shape":"rectangle","length":25000,"width":100,"heading":0},"h_max":10})
if a=="grade": go("grade45",{**ex,"h_max":.5,"h_min":.045})

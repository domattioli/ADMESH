import gmsh, sys
out=sys.argv[1]
def build(name, namer, recombine=False, order=1, groups=True):
    gmsh.initialize(); gmsh.option.setNumber("General.Terminal",0); gmsh.model.add("m"); g=gmsh.model.geo
    lc=0.25
    P=[g.addPoint(x,y,0,lc) for x,y in [(0,0),(4,0),(4,3),(0,3)]]
    # curve 2 is deliberately drawn against the loop direction, as users often do
    c1=g.addLine(P[0],P[1]); c2=g.addLine(P[2],P[1]); c3=g.addLine(P[2],P[3]); c4=g.addLine(P[3],P[0])
    def isl(cx,cy,r):
        c=g.addPoint(cx,cy,0,lc); q=[g.addPoint(cx+dx*r,cy+dy*r,0,lc) for dx,dy in [(1,0),(0,1),(-1,0),(0,-1)]]
        a=[g.addCircleArc(q[i],c,q[(i+1)%4]) for i in range(4)]
        return a
    i1=isl(1,1.5,.4); i2=isl(3,1.5,.4)
    s=g.addPlaneSurface([g.addCurveLoop([c1,-c2,c3,c4]), g.addCurveLoop(i1), g.addCurveLoop(i2)])
    g.synchronize()
    if groups: namer([c4],[c1,c2,c3],i1+i2,s)
    if recombine: gmsh.model.mesh.setRecombine(2,s)
    gmsh.model.mesh.generate(2)
    if order>1: gmsh.model.mesh.setOrder(order)
    gmsh.option.setNumber("Mesh.MshFileVersion",2.2); gmsh.write(f"{out}/{name}.msh"); gmsh.finalize()
A=lambda d,c,t,n: gmsh.model.addPhysicalGroup(d,c,t,n)
def unique(o,l,i,s): A(1,o,2,"open");A(1,l,3,"mainland");A(1,i,4,"island");A(2,[s],1,"domain")
def collide(o,l,i,s): A(1,o,1,"open");A(1,l,2,"mainland");A(1,i,3,"island");A(2,[s],1,"water")
build("unique",unique); build("collide",collide); build("nogroups",None,groups=False); build("quads",unique,recombine=True); build("order2",unique,order=2)

import io, numpy as np, traceback, admesh
from admesh import read_fort14, write_fort14, read_msh, write_msh, Mesh, BoundarySegment, BoundaryType
def t(name, f):
    try: print("%-34s"%name, f())
    except Exception as e: print("%-34s"%name, "RAISES", type(e).__name__, str(e)[:170])
F="tests/fixtures/fort14/adcirc_examples/wetting_and_drying_test.14"
m=read_fort14(F)
print("fort14 segs", [(int(s.bc_type), s.is_open, s.node_ids.size) for s in m.boundaries])
b=io.StringIO(); write_msh(m,b); b.seek(0); g=read_msh(b)
print("gmsh   segs", [(int(s.bc_type), s.is_open, s.node_ids.size) for s in g.boundaries])
b=io.StringIO(); write_fort14(g,b); L=b.getvalue().splitlines(); i=2+g.n_nodes+g.n_elements; print("fort14 after gmsh: NOPE", L[i], "NETA", L[i+1])
base="t\n2 4\n1 0 0 1\n2 1 0 1\n3 1 1 1\n4 0 1 1\n1 3 1 2 3\n2 3 1 3 4\n"
def r(s): 
    x=read_fort14(io.StringIO(s)); return [(int(q.bc_type),q.is_open,q.node_ids.tolist()) for q in x.boundaries], x.title, x.bathymetry
t("ok", lambda: r(base+"1\n2\n2 0\n1\n2\n1\n3\n3 0\n2\n3\n4\n"))
t("blank after NOPE=0", lambda: r(base+"0\n\n0\n1\n4\n4 0\n1\n2\n3\n4\n"))
t("blank between sections", lambda: r(base+"1\n2\n2 0\n1\n2\n\n1\n3\n3 0\n2\n3\n4\n"))
t("blank before counts", lambda: r(base.replace("t\n","t\n\n")+"0\n0\n0\n0\n"))
t("D exponents", lambda: r(base.replace("3 1 1 1","3 1.0D+00 1.0d0 1.0D+01")+"0\n0\n0\n0\n"))
t("commas", lambda: r(base.replace("2 4\n1 0 0 1","2, 4\n1, 0, 0, 1")+"0\n0\n0\n0\n"))
t("neg seg count", lambda: r(base+"1\n2\n-2 0\n1\n2\n0\n0\n"))
t("neg NOPE", lambda: r(base+"-1\n2\n0\n0\n"))
t("CRLF", lambda: r((base+"0\n0\n1\n2\n2 1\n1\n2\n").replace("\n","\r\n")))
t("title \\x0c", lambda: r("a\x0cb"+base+"0\n0\n0\n0\n"))
t("title \\x85", lambda: r("a\x85b"+base+"0\n0\n0\n0\n"))
import tempfile,os
p=os.path.join(tempfile.mkdtemp(),"x.14")
open(p,"wb").write(("Île de Ré "+base+"0\n0\n0\n0\n").encode("latin-1"))
t("latin-1 title path", lambda: read_fort14(p).title)
t("latin-1 title bytes", lambda: read_fort14(open(p,"rb")).title)
open(p,"wb").write(("\ufeff"+base+"0\n0\n0\n0\n").encode("utf-8"))
t("BOM title", lambda: repr(read_fort14(p).title))
t("NaN", lambda: read_fort14(io.StringIO(base.replace("3 1 1","3 nan 1")+"0\n0\n0\n0\n")).nodes.tolist())
t("NVEL header short land", lambda: r(base+"0\n0\n1\n3\n3\n2\n3\n4\n"))
m0=read_fort14(io.StringIO(base+"0\n0\n0\n0\n"))
import dataclasses
def rt(mm):
    b=io.StringIO(); write_fort14(mm,b); b.seek(0); return read_fort14(b)
t("title newline", lambda: rt(dataclasses.replace(m0,title="a\nb")))
t("empty title", lambda: repr(rt(dataclasses.replace(m0,title="")).title))
t("bad elem type float", lambda: rt(dataclasses.replace(m0,elements=m0.elements.astype(float))))
t("NN too small w extra nodes", lambda: r(base.replace("2 4","2 3")+"0\n0\n0\n0\n"))
t("dup node in element", lambda: r(base.replace("1 3 1 2 3","1 3 1 1 3")+"0\n0\n0\n0\n"))
t("seg out of range write", lambda: rt(dataclasses.replace(m0,boundaries=(BoundarySegment(np.array([77]),1,False),))))

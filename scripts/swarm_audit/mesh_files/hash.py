import glob, hashlib, warnings, numpy as np, admesh; warnings.simplefilter("ignore")
for f in ["benchmarks/data/"+x+".json" for x in ("baranja_hill_boundary","great_lakes_boundary","notch_seamount_domain","wnat_onur_boundary","enpac_boundary")]+sorted(glob.glob("tests/fixtures/fort14/adcirc_examples/*.14"))+["tests/fixtures/meshes/Block_O.14"]:
    d=(admesh.load_domain_from_json if f.endswith("json") else admesh.load_domain_from_fort14)(f)
    p=np.random.default_rng(0).uniform(d.bbox[:2],d.bbox[2:],(500,2)); h=hashlib.sha256()
    for a in (np.array(d.bbox),d.pts,*d.holes,np.asarray(d.sdf(p))): h.update(np.ascontiguousarray(a,dtype=float).tobytes())
    out=h.hexdigest()[:12]
    if "baranja" in f or "Block" in f or "notch" in f:
        m=admesh.triangulate(d,h_max=(d.bbox[2]-d.bbox[0])/12,seed=0,max_iter=60,quality_gate=(0,0)); out+=f" mesh {m.n_nodes} "+hashlib.sha256(m.nodes.tobytes()+m.elements.tobytes()).hexdigest()[:12]
    print(f.split("/")[-1],out)

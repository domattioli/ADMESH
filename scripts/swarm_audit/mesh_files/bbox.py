import glob, warnings; warnings.simplefilter("ignore")
from admesh import *
import admesh
for f in sorted(glob.glob("benchmarks/data/*.json"))+sorted(glob.glob("tests/fixtures/fort14/adcirc_examples/*.14"))+["tests/fixtures/meshes/Block_O.14"]:
    import json, tempfile, os
    if f.endswith("json"):
        d=json.load(open(f)); d.pop("bbox",None); p=tempfile.mktemp(suffix=".json"); json.dump(d,open(p,"w")); dom=admesh.load_domain_from_json(p)
    else: dom=admesh.load_domain_from_fort14(f)
    print(f, repr(dom.bbox))

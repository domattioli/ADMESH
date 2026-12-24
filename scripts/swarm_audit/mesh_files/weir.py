import io, admesh
m=admesh.read_fort14("tests/fixtures/fort14/adcirc_examples/wetting_and_drying_test.14"); b=io.StringIO(); m.to_fort14(b); L=b.getvalue().splitlines()
i=2+m.n_nodes+m.n_elements
print([L[k] for k in range(len(L)) if k>=i and len(L[k].split())==2][-3:], "NVEL", [x for x in L[i+2+63+2:i+2+63+4]])
k=[k for k in range(i,len(L)) if L[k]=="63 24"][0]; print(L[k:k+3])

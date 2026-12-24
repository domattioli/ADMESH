import numpy as np
def seg(p,a,b):
    a=np.array(a,float);b=np.array(b,float);ab=b-a;t=np.clip(((p-a)@ab)/max(ab@ab,1e-300),0,1); return np.hypot(*(p-a-t[:,None]*ab).T)

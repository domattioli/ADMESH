import numpy as np, warnings, time
warnings.simplefilter('ignore')
import admesh
from admesh import Domain, triangulate
from admesh.loaders import _domain_from_polygon
from admesh.channel_field import build_channel_field
def poly(n,a=1.,b=1.): t=np.linspace(0,2*np.pi,n,endpoint=False); return np.c_[a*np.cos(t),b*np.sin(t)]

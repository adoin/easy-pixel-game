"""Two-link IK with an explicit bend hint. Coordinates are screen X right, Y down."""
from __future__ import annotations
import math
try:
    from .build_mannequin_library import solve_2bone_ik_yz
except ImportError:
    from build_mannequin_library import solve_2bone_ik_yz


def solve(root,target,first,second,pole):
    if min(first,second)<=0 or not all(math.isfinite(n) for n in (*root,*target,*pole,first,second)):
        raise ValueError("关节和骨长应为有限数，骨长必须为正。")
    x,y=map(float,root)
    dx,dy=float(target[0])-x,float(target[1])-y
    reach=math.hypot(dx,dy)
    if reach<1e-8:dx,dy=0.,1.
    else:dx,dy=dx/reach,dy/reach
    # Work at a known scale so the upstream half-pixel singularity guard is unit-independent.
    scale=100.0/(first+second)
    safe=max(reach,abs(first-second)+.501/scale)
    hinge,effector=solve_2bone_ik_yz((0,0,0),(0,-dy*safe*scale,dx*safe*scale),first*scale,second*scale)
    jx,jy=hinge[2]/scale,-hinge[1]/scale
    if (dx*jy-dy*jx)*(dx*(pole[1]-y)-dy*(pole[0]-x))<0:
        along=dx*jx+dy*jy
        jx,jy=2*along*dx-jx,2*along*dy-jy
    mid=(x+jx,y+jy); end=(x+effector[2]/scale,y-effector[1]/scale)
    return mid,end,math.dist(end,target)

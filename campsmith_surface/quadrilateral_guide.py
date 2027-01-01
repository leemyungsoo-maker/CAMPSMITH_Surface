# SPDX-License-Identifier: LGPL-2.1-or-later
"""One G0 four-sided surface with a through-guide between opposite sides.

A corrected Coons patch interpolates the four boundary curves and an
interior guide with a single continuous rectangular parameter domain.
No source curves are modified. Curves and shape validity are verified.
"""
import math
import FreeCAD as App
import Part
from .end_conditions import distance,unit
from .profile_network import _basis,_greville,TOL


def _ends(e):
    return e.valueAt(e.FirstParameter),e.valueAt(e.LastParameter)


def _near(a,b,tol=1e-6):
    return (a-b).Length<=tol


def _fraction(e,p):
    """Native normalized parameter of an interior point on a trimmed edge."""
    try:
        c=e.Curve;param=c.parameter(p)
        candidates=[param]
        if isinstance(c,(Part.Circle,Part.Ellipse)):
            candidates.extend([param-2*math.pi,param+2*math.pi])
        lo,hi=e.FirstParameter,e.LastParameter
        for q in candidates:
            t=(q-lo)/(hi-lo)
            if 1e-6<t<1-1e-6 and _near(e.valueAt(q),p,TOL):return t
    except Exception:pass
    return None


def _topology(edges,guide):
    if len(edges)!=4 or guide.isClosed() or guide.Length<=1e-6:return None
    if any(e.isClosed() or e.Length<=1e-6 for e in edges):return None
    g0,g1=_ends(guide)
    first=[(e,_fraction(e,g0)) for e in edges]
    last=[(e,_fraction(e,g1)) for e in edges]
    first=[(e,t) for e,t in first if t is not None];last=[(e,t) for e,t in last if t is not None]
    if len(first)!=1 or len(last)!=1:return None
    bottom,f0=first[0];top,f1=last[0]
    if bottom.isSame(top):return None
    others=[e for e in edges if not e.isSame(bottom) and not e.isSame(top)]
    if len(others)!=2:return None
    a,b=_ends(bottom)
    def from_point(p):
        hits=[]
        for e in others:
            ea,eb=_ends(e)
            if _near(p,ea):hits.append((e,False,eb))
            if _near(p,eb):hits.append((e,True,ea))
        return hits[0] if len(hits)==1 else None
    left=from_point(a);right=from_point(b)
    if not left or not right or left[0].isSame(right[0]):return None
    c,d=_ends(top)
    if _near(left[2],c) and _near(right[2],d):top_rev=False
    elif _near(left[2],d) and _near(right[2],c):top_rev=True;f1=1-f1
    else:return None
    return (bottom,False,f0),(top,top_rev,f1),left[:2],right[:2]


def _curve(e,rev,t,cross=None):
    if cross is not None:
        a=cross/(1-cross)
        t=a*t/(1+(a-1)*t)
    if rev:t=1-t
    return e.valueAt(e.FirstParameter+(e.LastParameter-e.FirstParameter)*t)


def quadrilateral_guide_filling(edges,internal):
    if len(edges)!=4 or len(internal)!=1:return None
    guide=internal[0];topo=_topology(edges,guide)
    if topo is None:return None
    try:import numpy as np
    except ImportError:return None
    bottom,top,left,right=topo
    def end(rec,u):return _curve(rec[0],rec[1],u,rec[2])
    def side(rec,v):return _curve(rec[0],rec[1],v)
    A,B=end(bottom,0),end(bottom,1);C,D=end(top,0),end(top,1)
    def coons(u,v):
        bilinear=A*((1-u)*(1-v))+B*(u*(1-v))+C*((1-u)*v)+D*(u*v)
        return end(bottom,u)*(1-v)+end(top,u)*v+side(left,v)*(1-u)+side(right,v)*u-bilinear
    # Preserve the original boundary even when the guide endpoints are
    # within tolerance rather than numerically identical.
    e0=_curve(guide,False,0)-end(bottom,.5);e1=_curve(guide,False,1)-end(top,.5)
    def residual(v):return _curve(guide,False,v)-coons(.5,v)-e0*(1-v)-e1*v

    # When a straight guide lies on an extreme plane, independently verify
    # that the patch does not rise above it. In particular, parallel equal
    # semicircular ends with planar sides give a constant-height crown.
    cap=None
    if isinstance(guide.Curve,Part.Line):
        g0,g1=_ends(guide)
        try:
            n=unit((g1-g0).cross(B-A))
            heights=[(p-g0).dot(n) for e in edges for p in e.discretize(65)]
            if max(heights)<=TOL:cap=(g0,n)
            elif min(heights)>=-TOL:cap=(g0,-n)
        except Exception:pass

    # The correction is exactly zero on the rim and passes through the guide.
    # Approximate the 1D functions as clamped cubic splines with a shared
    # basis. Polynomial Coons weights reproduce exactly in this basis.
    def fit_data(us,vs):
        e0s=np.array([tuple(end(bottom,u)) for u in us]);e1s=np.array([tuple(end(top,u)) for u in us])
        ls=np.array([tuple(side(left,v)) for v in vs]);rs=np.array([tuple(side(right,v)) for v in vs])
        gs=np.array([tuple(residual(v)) for v in vs]);u=np.array(us)[:,None,None];v=np.array(vs)[None,:,None]
        quad=(1-u)*(1-v)*np.array(tuple(A))+u*(1-v)*np.array(tuple(B))+(1-u)*v*np.array(tuple(C))+u*v*np.array(tuple(D))
        return (1-v)*e0s[:,None,:]+v*e1s[:,None,:]+(1-u)*ls[None,:,:]+u*rs[None,:,:]-quad+4*u*(1-u)*gs[None,:,:]

    for spans in (8,12,16,24,32,48,64,96):
        try:
            ku=[i/spans for i in range(spans+1)]
            degree=3;mult=[4]+[1]*(len(ku)-2)+[4]
            full=[k for k,m in zip(ku,mult) for _ in range(m)]
            nodes=_greville(full,degree);mat=_basis(full,degree,nodes,np)
            data=fit_data(nodes,nodes)
            coeff=np.empty_like(data)
            for k in range(3):
                coeff[:,:,k]=np.linalg.solve(mat,np.linalg.solve(mat,data[:,:,k].T).T)
            if not np.isfinite(coeff).all():continue
            poles=[[App.Vector(*map(float,q)) for q in row] for row in coeff]
            surf=Part.BSplineSurface();surf.buildFromPolesMultsKnots(poles,mult,mult,ku,ku,False,False,degree,degree)
            ts=np.linspace(0,1,501)
            # Check both the parameterized curve match and trimmed BRep.
            err=max(max((surf.value(t,0)-end(bottom,t)).Length,
                        (surf.value(t,1)-end(top,t)).Length,
                        (surf.value(0,t)-side(left,t)).Length,
                        (surf.value(1,t)-side(right,t)).Length,
                        (surf.value(.5,t)-_curve(guide,False,t)).Length) for t in ts)
            if err>TOL:continue
            if cap:
                origin,n=cap
                # Sample the entire fitted face, not only the guide line.
                zcoef=(coeff-np.array(tuple(origin)))@np.array(tuple(n))
                b=_basis(full,degree,np.linspace(0,1,181),np)
                if float((b@zcoef@b.T).max())>.001:continue
            if any(surf.getDN(u,v,1,0).cross(surf.getDN(u,v,0,1)).Length<=1e-7
                   for u in np.linspace(0,1,25) for v in np.linspace(0,1,25)):continue
            face=Part.Face(surf)
            if not face.isValid() or face.getTolerance(1)>TOL:continue
            if any(distance(p,face)>TOL for e in list(edges)+list(internal) for p in e.discretize(65)):continue
            if any(min(distance(p,e) for e in edges)>TOL for b in face.OuterWire.Edges for p in b.discretize(65)):continue
            face.check(True);return face
        except Exception:continue
    return None

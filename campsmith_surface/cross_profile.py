# SPDX-License-Identifier: LGPL-2.1-or-later
"""Smooth parametric disk constrained by two crossing diametric curve chains.

Both guides may be made of tangent-connected arcs or splines, and need not be
monotone in their planar projection. The original guides are not changed.
"""
import math
import FreeCAD as App
import Part
from .profile_network import _basis,_greville,_ordered_chain,TOL
from .end_conditions import unit,distance


def _profile(edges,center,axis,radius,normal):
    chain=_ordered_chain(edges,center-axis*radius)
    if not chain or (chain[1]-center-axis*radius).Length>1e-6:return None
    ordered=chain[0];total=sum(e.Length for e,_,_ in ordered)
    if total<=1e-7:return None
    breaks=[0.]
    for e,_,_ in ordered:breaks.append(breaks[-1]+e.Length/total)
    breaks[-1]=1.
    def original(t):
        j=next((i for i in range(len(ordered)) if t<=breaks[i+1]),len(ordered)-1)
        e,a,b=ordered[j];q=max(0.,min(1.,(t-breaks[j])/(breaks[j+1]-breaks[j])))
        if len(ordered)==1 or isinstance(e.Curve,(Part.Line,Part.Circle)):
            return e.valueAt(a+(b-a)*q)
        if q<=0:return e.valueAt(a)
        if q>=1:return e.valueAt(b)
        return e.valueAt(e.getParameterByLength(e.Length*(q if b>a else 1-q)))
    # Find the crossing with the perpendicular diametric plane.
    # Multiple crossings are deliberately unsupported in this solver.
    ts=[i/256 for i in range(257)]
    vals=[(original(t)-center).dot(axis) for t in ts]
    changes=[(ts[i],ts[i+1]) for i in range(256) if vals[i]<0<=vals[i+1]]
    if len(changes)!=1 or any(a>0>b for a,b in zip(vals,vals[1:])):return None
    low,high=changes[0]
    for _ in range(54):
        mid=(low+high)/2
        if (original(mid)-center).dot(axis)<0:low=mid
        else:high=mid
    cross=(low+high)/2
    if not 1e-6<cross<1-1e-6:return None
    # Smooth monotone Mobius map: t=0,.5,1 -> 0,cross,1. Unlike a
    # piecewise-linear map this introduces no derivative jump at the cross.
    a=cross/(1-cross)
    def mapping(t):return a*t/(1+(a-1)*t)
    def inverse(q):return q/(a-(a-1)*q)
    def point(t):return original(mapping(t))
    special=[(inverse(t),2) for t in breaks[1:-1]]
    if len(ordered)==1 and isinstance(ordered[0][0].Curve,Part.BSplineCurve):
        e,lo,hi=ordered[0]
        for k,m in zip(e.Curve.getKnots(),e.Curve.getMultiplicities()):
            t=(k-lo)/(hi-lo)
            if 1e-8<t<1-1e-8:special.append((inverse(t),min(2,max(1,m-e.Curve.Degree+3))))
    return point,special


def crossing_profile_filling(edges,guides):
    if len(edges)!=1 or len(guides)<2:return None
    rim=edges[0];c=rim.Curve
    if not rim.isClosed() or not isinstance(c,(Part.Circle,Part.Ellipse)):return None
    try:import numpy as np
    except ImportError:return None
    center=c.Center;n=unit(c.Axis);x=unit(c.XAxis);y=unit(n.cross(x))
    rx=c.MajorRadius if isinstance(c,Part.Ellipse) else c.Radius
    ry=c.MinorRadius if isinstance(c,Part.Ellipse) else c.Radius
    groups=[[],[]]
    for e in guides:
        pts=[p-center for p in e.discretize(33)]
        inx=max(abs(p.dot(y)) for p in pts)<1e-7
        iny=max(abs(p.dot(x)) for p in pts)<1e-7
        if inx==iny:return None
        groups[0 if inx else 1].append(e)
    if not all(groups):return None
    # Leave the existing monotonic single-edge network solver in charge
    # unless at least one profile is a real multi-edge chain.
    if max(map(len,groups))==1:return None
    a=_profile(groups[0],center,x,rx,n);b=_profile(groups[1],center,y,ry,n)
    if not a or not b:return None
    px,sx=a;py,sy=b
    gap=(px(.5)-py(.5)).Length
    # A tolerance of TOL applies to the crossing itself, not to the
    # distance of both curves from an arbitrarily averaged approximation.
    if gap>TOL:raise ValueError("Internal curve chains do not meet at their crossing (gap {:.6g} mm; limit 0.0001 mm).".format(gap))
    cross=(px(.5)+py(.5))/2-center
    def residual(t,p,axis,radius):
        if t<=1e-10:return 2*residual(1e-5,p,axis,radius)-residual(2e-5,p,axis,radius)
        if t>=1-1e-10:return 2*residual(1-1e-5,p,axis,radius)-residual(1-2e-5,p,axis,radius)
        v=p(t)-center-axis*(radius*(2*t-1))
        return np.array([v.dot(x),v.dot(y),v.dot(n)])/(4*t*(1-t))
    target_cross=np.array([cross.dot(x),cross.dot(y),cross.dot(n)])
    def model(p,axis,r,special,spans):
        knots=sorted(set(round(t,12) for t in [(1-math.cos(math.pi*i/spans))/2 for i in range(spans+1)]+[t for t,_ in special]+[.5]))
        mult=[4]+[max([1]+[m for t,m in special if abs(k-t)<1e-10]) for k in knots[1:-1]]+[4]
        full=[k for k,m in zip(knots,mult) for _ in range(m)]
        nodes=_greville(full,3);coef=np.linalg.solve(_basis(full,3,nodes,np),np.array([residual(t,p,axis,r) for t in nodes]))
        # Exact crossing match, with at most half the measured source gap.
        coef+=target_cross-_basis(full,3,[.5],np)[0]@coef
        extmult=[m+2 for m in mult];ext=[k for k,m in zip(knots,extmult) for _ in range(m)]
        ns=_greville(ext,5)
        return knots,extmult,ns,_basis(ext,5,ns,np),_basis(full,3,ns,np)@coef
    for spans in (8,16,24,40,64):
        try:
            ku,mu,us,bu,ru=model(px,x,rx,sx,spans)
            kv,mv,vs,bv,rv=model(py,y,ry,sy,spans)
            data=np.empty((len(us),len(vs),3))
            for i,u in enumerate(us):
                U=2*u-1
                for j,v in enumerate(vs):
                    V=2*v-1
                    data[i,j]=np.array([rx*U,ry*V,0.])+(1-U*U-V*V)*(ru[i]+rv[j]-target_cross)
            coeff=np.empty_like(data)
            for k in range(3):coeff[:,:,k]=np.linalg.solve(bu,np.linalg.solve(bv,data[:,:,k].T).T)
            if not np.isfinite(coeff).all():continue
            poles=[[center+x*float(q[0])+y*float(q[1])+n*float(q[2]) for q in row] for row in coeff]
            surf=Part.BSplineSurface();surf.buildFromPolesMultsKnots(poles,mu,mv,ku,kv,False,False,5,5)
            err=max(max((px(t)-surf.value(t,.5)).Length,(py(t)-surf.value(.5,t)).Length) for t in np.linspace(0,1,501))
            if err>TOL:continue
            regular=all(surf.getDN(u,v,1,0).cross(surf.getDN(u,v,0,1)).Length>1e-7
                        for u in np.linspace(.001,.999,25) for v in np.linspace(.001,.999,25)
                        if (2*u-1)**2+(2*v-1)**2<1)
            if not regular:continue
            uv=Part.Geom2d.Circle2d(App.Base.Vector2d(.5,.5),.5)
            for count in (8,16,4,1):
                try:
                    boundary=[uv.toShape(surf)] if count==1 else [Part.Geom2d.ArcOfCircle2d(uv,i*2*math.pi/count,(i+1)*2*math.pi/count).toShape(surf) for i in range(count)]
                    face=Part.Face(surf,Part.Wire(boundary))
                    if not face.isValid() or face.getTolerance(1)>TOL:continue
                    if any(distance(p,face)>TOL for e in [rim]+list(guides) for p in e.discretize(33)):continue
                    if any(distance(p,rim)>TOL for e in face.OuterWire.Edges for p in e.discretize(61)):continue
                    face.check(True)
                    return face
                except Exception:continue
        except Exception:continue
    return None

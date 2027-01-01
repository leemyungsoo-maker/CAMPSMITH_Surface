# SPDX-License-Identifier: LGPL-2.1-or-later
"""Parametric disk filling for one tangent-connected diametric guide.

Unlike a height field, the guide can bend back in its planar projection.
Its full vector residual (not only Z) is blended into the circular UV disk.
"""
import math
import FreeCAD as App
import Part
from .end_conditions import unit,distance

TOL=1e-4


def _ordered_chain(edges,negative):
    """Orient a nonbranched open guide from the negative rim endpoint."""
    remaining=list(edges);p=negative;ordered=[]
    while remaining:
        found=[]
        for e in remaining:
            for reverse,t in ((False,e.FirstParameter),(True,e.LastParameter)):
                if (e.valueAt(t)-p).Length<=1e-6:found.append((e,reverse))
        if len(found)!=1:return None
        e,reverse=found[0];remaining.remove(e)
        a,b=(e.LastParameter,e.FirstParameter) if reverse else (e.FirstParameter,e.LastParameter)
        if ordered:
            last,la,lb=ordered[-1]
            ta=unit(last.tangentAt(lb))*(1 if lb>la else -1)
            tb=unit(e.tangentAt(a))*(1 if b>a else -1)
            if ta.dot(tb)<math.cos(1e-4):return None
        ordered.append((e,a,b));p=e.valueAt(b)
    return ordered,p


def _basis(full,degree,params,np):
    def row(t):
        base=[float(full[i]<=t<full[i+1]) for i in range(len(full)-1)]
        if t==full[-1]:return [0.]*(len(full)-degree-2)+[1.]
        for k in range(1,degree+1):
            base=[((t-full[i])/(full[i+k]-full[i])*base[i] if full[i+k]>full[i] else 0.)+
                  ((full[i+k+1]-t)/(full[i+k+1]-full[i+1])*base[i+1] if full[i+k+1]>full[i+1] else 0.)
                  for i in range(len(base)-1)]
        return base
    return np.array([row(t) for t in params])


def _greville(full,degree):
    return [sum(full[i+1:i+degree+1])/degree for i in range(len(full)-degree-1)]


def diametric_profile_filling(edges,guides):
    if len(edges)!=1 or not guides:return None
    rim=edges[0];c=rim.Curve
    if not rim.isClosed() or not isinstance(c,(Part.Circle,Part.Ellipse)):return None
    try:import numpy as np
    except ImportError:return None
    center=c.Center;normal=unit(c.Axis);major=unit(c.XAxis);minor=unit(normal.cross(major))
    r1=c.MajorRadius if isinstance(c,Part.Ellipse) else c.Radius
    r2=c.MinorRadius if isinstance(c,Part.Ellipse) else c.Radius
    choice=None
    for y,ry,rx in ((major,r1,r2),(minor,r2,r1)):
        x=unit(y.cross(normal))
        chain=_ordered_chain(guides,center-y*ry)
        if chain and (chain[1]-(center+y*ry)).Length<=1e-6:
            if all(abs((p-center).dot(x))<1e-7 for e in guides for p in e.discretize(33)):
                choice=(x,y,rx,ry,chain[0]);break
    if choice is None:return None
    x,y,rx,ry,ordered=choice
    length=sum(e.Length for e,_,_ in ordered)
    if length<1e-7:return None
    breaks=[0.]
    for e,_,_ in ordered:breaks.append(breaks[-1]+e.Length/length)
    breaks[-1]=1.
    def guide(v):
        j=next((i for i in range(len(ordered)) if v<=breaks[i+1]),len(ordered)-1)
        e,a,b=ordered[j];t=max(0.,min(1.,(v-breaks[j])/(breaks[j+1]-breaks[j])))
        if len(ordered)==1 or isinstance(e.Curve,(Part.Circle,Part.Line)):
            return e.valueAt(a+(b-a)*t)
        if t<=0:return e.valueAt(a)
        if t>=1:return e.valueAt(b)
        return e.valueAt(e.getParameterByLength(e.Length*(t if b>a else 1-t)))
    # Keep derivative discontinuities at exact G1 chain junctions (C1 knots).
    # A single B-spline guide is sampled in its own parameter.
    special=[(t,2) for t in breaks[1:-1]]
    if len(ordered)==1 and isinstance(ordered[0][0].Curve,Part.BSplineCurve):
        e,a,b=ordered[0]
        for k,m in zip(e.Curve.getKnots(),e.Curve.getMultiplicities()):
            t=(k-a)/(b-a)
            if 1e-8<t<1-1e-8:special.append((t,min(2,max(1,m-e.Curve.Degree+3))))
    def residual(v):
        if v<=1e-10:return 2*residual(1e-5)-residual(2e-5)
        if v>=1-1e-10:return 2*residual(1-1e-5)-residual(1-2e-5)
        p=guide(v)-center
        return np.array([p.dot(y)-ry*(2*v-1),p.dot(normal)])/(4*v*(1-v))
    for spans in (12,24,40,64,96):
        try:
            knots=sorted(set(round(t,12) for t in [(1-math.cos(math.pi*i/spans))/2 for i in range(spans+1)]+[t for t,_ in special]))
            bm=[4]+[max([1]+[m for t,m in special if abs(k-t)<1e-10]) for k in knots[1:-1]]+[4]
            full=[k for k,m in zip(knots,bm) for _ in range(m)]
            nodes=_greville(full,3);model=np.linalg.solve(_basis(full,3,nodes,np),np.array([residual(v) for v in nodes]))
            mults=[m+2 for m in bm];extended=[k for k,m in zip(knots,mults) for _ in range(m)]
            vs=_greville(extended,5);rvals=_basis(full,3,vs,np)@model
            us=[0.,.5,1.];u_basis=_basis([0.]*3+[1.]*3,2,us,np);v_basis=_basis(extended,5,vs,np)
            data=np.array([[[rx*(2*u-1),ry*(2*v-1)+(1-(2*u-1)**2-(2*v-1)**2)*rvals[j,0],
                             (1-(2*u-1)**2-(2*v-1)**2)*rvals[j,1]] for j,v in enumerate(vs)] for u in us])
            coeff=np.empty_like(data)
            for k in range(3):coeff[:,:,k]=np.linalg.solve(u_basis,np.linalg.solve(v_basis,data[:,:,k].T).T)
            if not np.isfinite(coeff).all():continue
            poles=[[center+x*float(q[0])+y*float(q[1])+normal*float(q[2]) for q in row] for row in coeff]
            surf=Part.BSplineSurface();surf.buildFromPolesMultsKnots(poles,[3,3],mults,[0.,1.],knots,False,False,2,5)
            if max((guide(v)-surf.value(.5,v)).Length for v in np.linspace(0,1,501))>TOL:continue
            # A regular parameterization is required even where projection doubles back.
            regular=True
            for u in np.linspace(.001,.999,25):
                for v in np.linspace(.001,.999,25):
                    if (2*u-1)**2+(2*v-1)**2>=1:continue
                    du=surf.getDN(u,v,1,0);dv=surf.getDN(u,v,0,1)
                    if du.cross(dv).Length<1e-7:regular=False;break
                if not regular:break
            if not regular:continue
            circle=Part.Geom2d.Circle2d(App.Base.Vector2d(.5,.5),.5)
            for count in (8,16,4,1):
                try:
                    boundary=[circle.toShape(surf)] if count==1 else [Part.Geom2d.ArcOfCircle2d(circle,i*2*math.pi/count,(i+1)*2*math.pi/count).toShape(surf) for i in range(count)]
                    face=Part.Face(surf,Part.Wire(boundary))
                    if not face.isValid() or face.getTolerance(1)>TOL:continue
                    if any(distance(p,face)>TOL for e in [rim]+list(guides) for p in e.discretize(33)):continue
                    if max(distance(p,rim) for e in face.OuterWire.Edges for p in e.discretize(61))>TOL:continue
                    face.check(True);return face
                except Exception:continue
        except Exception:continue
    return None

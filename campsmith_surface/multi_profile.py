# SPDX-License-Identifier: LGPL-2.1-or-later
"""Vector Gordon interpolation for crossing, tangent-connected full chords of an elliptic rim."""
import math
import FreeCAD as App
import Part
from .profile_network import _basis,_greville,_ordered_chain,TOL
from .end_conditions import unit,distance


def _map(xs,ys):
    """C1, strictly monotone interpolation through prescribed crossing parameters."""
    ds=[(b-a)/(v-u) for u,v,a,b in zip(xs,xs[1:],ys,ys[1:])]
    if min(ds)<=0:return None
    slopes=[ds[0]]
    for i in range(1,len(xs)-1):
        a,b=xs[i]-xs[i-1],xs[i+1]-xs[i]
        w,z=2*b+a,b+2*a
        slopes.append((w+z)/(w/ds[i-1]+z/ds[i]))
    slopes.append(ds[-1])
    # Limit endpoint slopes and interval tangents to preserve monotonicity.
    for i,d in enumerate(ds):
        norm=math.hypot(slopes[i]/d,slopes[i+1]/d)
        if norm>3:
            slopes[i]*=3/norm;slopes[i+1]*=3/norm
    def value(t):
        j=next((i for i in range(len(xs)-1) if t<=xs[i+1]),len(xs)-2)
        h=xs[j+1]-xs[j];u=max(0.,min(1.,(t-xs[j])/h))
        return ((2*u**3-3*u*u+1)*ys[j]+(u**3-2*u*u+u)*h*slopes[j]+
                (-2*u**3+3*u*u)*ys[j+1]+(u**3-u*u)*h*slopes[j+1])
    return value


def _weights(xs,t):
    if not xs:return []
    if t<=xs[0]:return [1.]+[0.]*(len(xs)-1)
    if t>=xs[-1]:return [0.]*(len(xs)-1)+[1.]
    j=next(i for i in range(len(xs)-1) if t<=xs[i+1])
    u=(t-xs[j])/(xs[j+1]-xs[j]);s=u*u*(3-2*u)
    out=[0.]*len(xs);out[j]=1-s;out[j+1]=s
    return out


def _profile(group,fixed,k,center,axes,radii,np):
    r=math.sqrt(1-fixed*fixed);a,b=(1-r)/2,(1+r)/2
    origin=center+axes[1-k]*(radii[1-k]*fixed)
    chain=_ordered_chain(group,origin-axes[k]*(radii[k]*r))
    if not chain or (chain[1]-origin-axes[k]*(radii[k]*r)).Length>1e-6:return None
    ordered=chain[0];length=sum(e.Length for e,_,_ in ordered)
    if length<1e-7:return None
    breaks=[0.]
    for e,_,_ in ordered:breaks.append(breaks[-1]+e.Length/length)
    breaks[-1]=1.
    def original(q):
        j=next((i for i in range(len(ordered)) if q<=breaks[i+1]),len(ordered)-1)
        e,lo,hi=ordered[j];v=max(0.,min(1.,(q-breaks[j])/(breaks[j+1]-breaks[j])))
        if len(ordered)==1 or isinstance(e.Curve,(Part.Line,Part.Circle)):
            return e.valueAt(lo+(hi-lo)*v)
        if v<=0:return e.valueAt(lo)
        if v>=1:return e.valueAt(hi)
        return e.valueAt(e.getParameterByLength(e.Length*(v if hi>lo else 1-v)))
    # Single-spline parameter breaks are known exactly. Multi-edge
    # splines use arc-length sampling in the profile approximation.
    breaks_extra=[]
    if len(ordered)==1:
        e,lo,hi=ordered[0]
        if isinstance(e.Curve,Part.BSplineCurve):
            breaks_extra=[(v-lo)/(hi-lo) for v in e.Curve.getKnots() if min(lo,hi)<v<max(lo,hi)]
    params=[i/512 for i in range(513)]
    along=[(original(t)-center).dot(axes[k])/radii[k] for t in params]
    def crossing(f):
        indices=[i for i in range(512) if along[i]<f<=along[i+1]]
        if len(indices)!=1 or any(u>f>=v for u,v in zip(along,along[1:])):return None
        lo,hi=params[indices[0]],params[indices[0]+1]
        for _ in range(54):
            m=(lo+hi)/2
            if (original(m)-center).dot(axes[k])/radii[k]<f:lo=m
            else:hi=m
        return (lo+hi)/2
    def bind(crosses):
        xs=[a]+[(f+1)/2 for f,q in crosses]+[b]
        ys=[0.]+[q for f,q in crosses]+[1.]
        mapping=_map(xs,ys)
        if mapping is None:return None
        def invert(q):
            lo,hi=a,b
            for _ in range(48):
                m=(lo+hi)/2
                if mapping(m)<q:lo=m
                else:hi=m
            return (lo+hi)/2
        special=[a,b]+xs[1:-1]+[invert(q) for q in breaks[1:-1]+breaks_extra]
        def point(t):return original(mapping(t))
        def raw(t):
            v=point(t)-origin-axes[k]*(radii[k]*(2*t-1))
            return np.array([v.dot(ax) for ax in axes])/(r*r-(2*t-1)**2)
        h=(b-a)*1e-4
        ra,sa=raw(a+h),raw(a+2*h);rb,sb=raw(b-h),raw(b-2*h)
        la,lb=2*ra-sa,2*rb-sb
        da,db=(sa-ra)/h,(rb-sb)/h
        # Smoothly flatten the extrapolated residual outside its chord domain.
        # The guide itself is never extrapolated into the actual surface.
        width=.12
        def extrap(delta):
            z=max(0.,min(1.,delta/width))
            return width*(z-z*z+z*z*z/3)
        def residual(t):
            if t<=a+h*1e-2:return la-da*extrap(a-t) if t<a else la+da*(t-a)
            if t>=b-h*1e-2:return lb+db*extrap(t-b) if t>b else lb+db*(t-b)
            return raw(t)
        special.extend([a-width,b+width])
        return point,residual,[t for t in special if 1e-8<t<1-1e-8],a,b
    return original,crossing,bind


def multi_profile_filling(edges,guides):
    if len(edges)!=1 or len(guides)<3:return None
    rim=edges[0];c=rim.Curve
    if not rim.isClosed() or not isinstance(c,(Part.Circle,Part.Ellipse)):return None
    try:import numpy as np
    except ImportError:return None
    center=c.Center;n=unit(c.Axis);x=unit(c.XAxis);y=unit(n.cross(x));axes=(x,y,n)
    rx=c.MajorRadius if isinstance(c,Part.Ellipse) else c.Radius
    ry=c.MinorRadius if isinstance(c,Part.Ellipse) else c.Radius
    radii=(rx,ry)
    families=[[],[]]
    for e in guides:
        pts=[[(p-center).dot(ax)/r for ax,r in zip(axes[:2],radii)] for p in e.discretize(33)]
        spans=[max(p[k] for p in pts)-min(p[k] for p in pts) for k in (0,1)]
        k=0 if spans[0]>spans[1] else 1;fixed=sum(p[1-k] for p in pts)/len(pts)
        if abs(fixed)>=1-1e-6 or max(abs(p[1-k]-fixed) for p in pts)>1e-7:return None
        old=next((g for f,g in families[k] if abs(f-fixed)<1e-7),None)
        if old is not None:old.append(e)
        else:families[k].append((fixed,[e]))
    if not all(families) or sum(map(len,families))<3 or max(map(len,families))>7:return None
    families=[sorted(f,key=lambda z:z[0]) for f in families]
    fixed=[[f for f,_ in fs] for fs in families];profiles=[[],[]]
    for k,fs in enumerate(families):
        for f,group in fs:
            profile=_profile(group,f,k,center,axes,radii,np)
            if profile is None:return None
            profiles[k].append(profile)
    # Pairwise crossing coordinates and real 3D compatibility.
    cross=np.empty((len(fixed[0]),len(fixed[1]),3));params=[[[] for _ in fs] for fs in families]
    for i,v in enumerate(fixed[0]):
        for j,u in enumerate(fixed[1]):
            if u*u+v*v>=1-1e-8:return None
            a=profiles[0][i][1](u);b=profiles[1][j][1](v)
            if a is None or b is None:return None
            p=profiles[0][i][0](a);q=profiles[1][j][0](b);gap=(p-q).Length
            if gap>TOL:raise ValueError("Internal curve chains do not meet at their crossing (gap {:.6g} mm; limit 0.0001 mm).".format(gap))
            params[0][i].append((u,a));params[1][j].append((v,b))
            base=center+x*(rx*u)+y*(ry*v)
            cross[i,j]=np.array([((p+q)/2-base).dot(ax) for ax in axes])/(1-u*u-v*v)
    models=[[p[2](ps) for p,ps in zip(pf,cf)] for pf,cf in zip(profiles,params)]
    if any(m is None for fs in models for m in fs):return None
    # Independent cubic profiles share knot vectors. Gordon cardinal blending
    # gives a vector residual that agrees on each crossing chord; multiplying
    # by the disk factor enforces the exact rim.
    fixed_t=[[(v+1)/2 for v in fs] for fs in fixed]
    def axis_model(k,spans):
        add=[t for m in models[k] for t in m[2]]+fixed_t[1-k]
        knots=sorted(set(round(t,12) for t in [(1-math.cos(math.pi*i/spans))/2 for i in range(spans+1)]+add))
        mult=[4]+[2 if any(abs(t-v)<1e-10 for v in add) else 1 for t in knots[1:-1]]+[4]
        full=[t for t,m in zip(knots,mult) for _ in range(m)]
        nodes=_greville(full,3);basis=_basis(full,3,nodes,np)
        extmult=[m+2 for m in mult];ext=[t for t,m in zip(knots,extmult) for _ in range(m)]
        ns=_greville(ext,5);evals=_basis(full,3,ns,np);mat=_basis(ext,5,ns,np)
        targets=fixed_t[1-k];bc=_basis(full,3,targets,np);wc=np.array([_weights(targets,t) for t in nodes])
        cardinal=np.linalg.solve(basis,wc)
        results=[]
        for i,m in enumerate(models[k]):
            coef=np.linalg.solve(basis,np.array([m[1](t) for t in nodes]))
            desired=cross[i,:,:] if k==0 else cross[:,i,:]
            coef+=cardinal@(desired-bc@coef)
            results.append(evals@coef)
        return knots,extmult,ns,mat,np.array(results)
    for spans in (8,12,16,24,32,48,64,80,96):
        try:
            ku,mu,us,bu,ru=axis_model(0,spans);kv,mv,vs,bv,rv=axis_model(1,spans)
            wu=np.array([_weights(fixed_t[1],t) for t in us]);wv=np.array([_weights(fixed_t[0],t) for t in vs])
            data=np.einsum("aik,ja->ijk",ru,wv)+np.einsum("bjk,ib->ijk",rv,wu)-np.einsum("abk,ib,ja->ijk",cross,wu,wv)
            U=2*np.array(us)-1;V=2*np.array(vs)-1
            data*= (1-U[:,None]**2-V[None,:]**2)[:,:,None]
            data[:,:,0]+=rx*U[:,None];data[:,:,1]+=ry*V[None,:]
            coeff=np.empty_like(data)
            for k in range(3):coeff[:,:,k]=np.linalg.solve(bu,np.linalg.solve(bv,data[:,:,k].T).T)
            if not np.isfinite(coeff).all() or np.max(np.abs(coeff))>1e5*max(rx,ry):continue
            poles=[[center+x*float(q[0])+y*float(q[1])+n*float(q[2]) for q in row] for row in coeff]
            surf=Part.BSplineSurface();surf.buildFromPolesMultsKnots(poles,mu,mv,ku,kv,False,False,5,5)
            error=max((m[0](t)-surf.value(t,f)).Length if k==0 else (m[0](t)-surf.value(f,t)).Length
                      for k,fs in enumerate(models) for f,m in zip(fixed_t[k],fs)
                      for t in np.linspace(m[3],m[4],501))
            if error>TOL:continue
            if any(surf.getDN(u,v,1,0).cross(surf.getDN(u,v,0,1)).Length<1e-7
                   for u in np.linspace(.001,.999,31) for v in np.linspace(.001,.999,31) if (2*u-1)**2+(2*v-1)**2<1):continue
            uv=Part.Geom2d.Circle2d(App.Base.Vector2d(.5,.5),.5)
            for count in (8,16,4,1):
                try:
                    boundary=[uv.toShape(surf)] if count==1 else [Part.Geom2d.ArcOfCircle2d(uv,i*2*math.pi/count,(i+1)*2*math.pi/count).toShape(surf) for i in range(count)]
                    face=Part.Face(surf,Part.Wire(boundary))
                    if not face.isValid() or face.getTolerance(1)>TOL:continue
                    if any(distance(p,face)>TOL for e in [rim]+list(guides) for p in e.discretize(33)):continue
                    if any(distance(p,rim)>TOL for e in face.OuterWire.Edges for p in e.discretize(61)):continue
                    face.check(True);return face
                except Exception:continue
        except Exception:continue
    return None

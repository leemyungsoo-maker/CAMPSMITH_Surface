# SPDX-License-Identifier: LGPL-2.1-or-later
"""Regular single-face G1 cap for a planar, tangent rounded rectangle.

When all four corners have the same radius and the adjacent tangent planes
have the same inward slope, the boundary has a simple implicit equation.
A squared defining function lets the interior be fitted/faired without
perturbing the analytic boundary or its first derivative. A very small
polynomial box average then produces a C2 spline instead of propagating
line/arc curvature jumps into the cap. Accept only after checking the
original position, normals, pcurves and BOP tolerance.
"""
import math
import numpy as np
import FreeCAD as App
import Part
from .profile_network import _basis,_greville
from .precise_boundary import _trim_graph_surface


def _geometry(wire,edges,supports,tolerance):
    """Recognize the geometry, not a particular edge ordering or model."""
    if len(edges)<8 or len(edges)!=len(supports):return None
    lines=[e for e in edges if isinstance(e.Curve,Part.Line)]
    arcs=[e for e in edges if isinstance(e.Curve,Part.Circle)]
    if len(lines)<4 or len(arcs)<4 or len(lines)+len(arcs)!=len(edges):return None
    plane=wire.findPlane()
    if plane is None:return None
    w=np.array(tuple(plane.Axis));w/=np.linalg.norm(w)
    u=np.array(tuple(lines[0].tangentAt(lines[0].FirstParameter)));u-=w*(u@w);u/=np.linalg.norm(u)
    v=np.cross(w,u);frame=np.array([u,v]).T
    r=float(arcs[0].Curve.Radius)
    tol=min(1e-5,tolerance*.1)
    if r<=tol*100:return None
    if any(abs(e.Curve.Radius-r)>tol or abs(abs(np.array(tuple(e.Curve.Axis))@w)-1)>1e-7 for e in arcs):return None
    if any(max(abs(np.array(tuple(e.tangentAt(e.FirstParameter)))@frame))<1-1e-7 for e in lines):return None
    pts=np.array([tuple(p) for e in edges for p in e.discretize(129)])
    center=np.array(tuple(plane.Position))
    xy=(pts-center)@frame;lo=xy.min(axis=0);hi=xy.max(axis=0)
    center+=frame@((lo+hi)/2);half=(hi-lo)/2;cut=half-r
    if min(cut)<=tol*100 or r/min(half)<.035:return None
    xy=(pts-center)@frame
    if max(abs((pts-center)@w))>tol:return None
    if max(abs(np.linalg.norm(np.maximum(abs(xy)-cut,0.),axis=1)-r))>tol:return None
    # Full closed rounded rectangle, not a partial or self-crossing rim.
    perimeter=4*sum(cut)+2*math.pi*r
    area=4*half[0]*half[1]-(4-math.pi)*r*r
    if abs(wire.Length-perimeter)>tol*len(edges)*4:return None
    if abs(Part.Face(wire).Area-area)>tol*perimeter*2:return None
    # Every original support has the same signed inward slope. Only a
    # very tight match is eligible; general varying-G1 loops use the
    # common constrained solver. Near-vertical rims are not graphs.
    slopes=[];targets=[];directions=[]
    for e,s in zip(edges,supports):
        for t in np.linspace(e.FirstParameter,e.LastParameter,33):
            p=e.valueAt(t);n=np.array(tuple(s.normalAt(*s.Surface.parameter(p))))
            n/=np.linalg.norm(n)
            if abs(n@w)<.2:return None
            d=-np.sign((np.array(tuple(p))-center)@frame)*np.maximum(abs((np.array(tuple(p))-center)@frame)-cut,0.)
            d/=np.linalg.norm(d)
            der=-(n@frame)/(n@w)
            slopes.append(der@d);targets.append(n);directions.append(d)
    slope=float(np.mean(slopes))
    if abs(slope)<1e-5:return None
    for n,d in zip(targets,directions):
        proposed=w-frame@(d*slope);proposed/=np.linalg.norm(proposed)
        if abs(n@proposed)<math.cos(math.radians(.025)):return None
    return center,w,u,v,half,r,slope


def _fit(geom,guide):
    center,w,u,v,half,r,slope=geom
    frame=np.array([u,v]).T;cut=half-r;span=2.32*half;h0=slope*r/2
    def f(q):
        xy=(np.asarray(q)-.5)*span
        return 1.-np.sum(np.maximum(abs(xy)-cut,0.)**2,axis=-1)/r**2
    # Fourth-degree interior polynomial spline with C1 breakpoints at the
    # four line/arc junction projections. Its product with F² has exactly
    # representable degree eight. No approximate boundary interpolation.
    p=4
    ks=[np.array([0.,.5-cut[i]/span[i],.5+cut[i]/span[i],1.]) for i in range(2)]
    ms=[[p+1,p-1,p-1,p+1] for _ in ks]
    full=[np.repeat(k,m) for k,m in zip(ks,ms)]
    n,m=[len(k)-p-1 for k in full]
    def data(q):
        ff=f(q)
        B=(_basis(full[0],p,q[:,0],np)[:,:,None]*_basis(full[1],p,q[:,1],np)[:,None,:]).reshape(len(q),-1)
        return B*ff[:,None]**2,h0*ff
    auv=None
    if guide is not None:
        try:
            a,b,c,d=guide.ParameterRange
            ap=np.array([tuple(guide.valueAt(a+(b-a)*i/40,c+(d-c)*j/40))
                         for i in range(41) for j in range(41)])-center
            q=ap@frame/span+.5
            mask=(f(q)>0)&np.array([guide.isInside(App.Vector(*(x+center)),1e-5,True) for x in ap])
            q=q[mask];z=ap[mask]@w
            # The native approximation is used only to select an interior
            # dome, even if its BRep is not suitable as a modelling result.
            # It must cover the interior and have the expected bulge sign.
            if (len(z)>150 and np.any(np.linalg.norm(q-.5,axis=1)<.05) and
                    min(z*np.sign(slope))>-.02*abs(slope)*max(half) and
                    max(abs(z))<2*abs(slope)*max(half)):
                auv,az=q,z
        except Exception:pass
    if auv is None:
        # The exact boundary still defines the problem if native filling
        # cannot provide a usable guide. A low, symmetric dome is a weak
        # reference, not an additional geometric constraint.
        xy=np.array([[x,y] for x in np.linspace(-half[0],half[0],41)
                      for y in np.linspace(-half[1],half[1],41)])
        q=xy/span+.5;mask=f(q)>0;auv=q[mask];xy=xy[mask]/half
        az=slope*min(half)*.5*(1-xy[:,0]**2)*(1-xy[:,1]**2)
    C,y0=data(auv);rhs=az-y0
    rows=[C];ys=[rhs]
    count=47
    axes=[np.linspace(.5-half[i]/span[i],.5+half[i]/span[i],count) for i in range(2)]
    q=np.array([[x,y] for x in axes[0] for y in axes[1]])
    inside=f(q).reshape(count,count)>0
    Cg,zg=data(q);Cg=Cg.reshape(count,count,-1);zg=zg.reshape(count,count)
    scale=max(half)/25.
    # Penalize the variation of bending as well as bending itself on the
    # actual trimmed region, not on the arbitrary enclosing UV square.
    for nx,ny in ((2,0),(0,2),(1,1),(3,0),(0,3),(2,1),(1,2)):
        def delta(a):return np.diff(np.diff(a,nx,axis=0),ny,axis=1)
        mask=np.ones((count-nx,count-ny),dtype=bool)
        for i in range(nx+1):
            for j in range(ny+1):mask&=inside[i:i+count-nx,j:j+count-ny]
        spacing=(2*half[0]/(count-1))**nx*(2*half[1]/(count-1))**ny
        weight=.8*scale**(nx+ny)*(3 if nx+ny==3 else 1)
        rows.append(delta(Cg)[mask]*(weight/spacing));ys.append(-delta(zg)[mask]*(weight/spacing))
    # Minimize curvature jumps across the analytic knot transitions in
    # the interior. Taper the jump penalty near the rim where the exact
    # line/arc boundary naturally changes its curvature.
    for axis in range(2):
        eps=.002*scale/span[axis]
        for where in ks[axis][1:-1]:
            q=np.zeros((75,2));q[:,axis]=where
            q[:,1-axis]=np.linspace(.5-half[1-axis]/span[1-axis],.5+half[1-axis]/span[1-axis],75)
            factor=np.clip(f(q)/.1,0,1);mask=factor>0
            q=q[mask];factor=factor[mask]
            cr=[];zr=[]
            for j in (-2,-1,0,1,2):
                qq=q.copy();qq[:,axis]+=j*eps
                cc,zz=data(qq);cr.append(cc);zr.append(zz)
            cr=np.array(cr);zr=np.array(zr)
            ww=2.*scale**2*factor/(.002*scale)**2
            rows.append((cr[4]-2*cr[3]+2*cr[1]-cr[0])*ww[:,None])
            ys.append(-(zr[4]-2*zr[3]+2*zr[1]-zr[0])*ww)
    rows.append(np.eye(n*m)*.001);ys.append(np.zeros(n*m))
    coef=np.linalg.lstsq(np.concatenate(rows),np.concatenate(ys),rcond=1e-12)[0].reshape(n,m)
    # The recognized rim and normals are bilaterally symmetric. Prevent
    # tessellation/parameterization asymmetry of a native guide from
    # creating an asymmetric cap.
    coef=(coef+coef[::-1]+coef[:,::-1]+coef[::-1,::-1])*.25
    coef=coef.ravel()
    if not np.all(np.isfinite(coef)) or max(abs(coef))>20*max(half):return None
    if max(abs(C@coef-rhs))>max(.02,max(half)*.025):return None
    z=Cg.reshape(count*count,-1)@coef+zg.ravel()
    z=z[inside.ravel()]*np.sign(slope)
    if min(z)<-1e-5 or max(z)>2*abs(slope)*max(half):return None
    # Elevate F² G exactly, by separable interpolation in a spline space
    # that contains the polynomial product on every knot interval.
    degree=p+4;mults=[[degree+1,degree-1,degree-1,degree+1] for _ in ks]
    full2=[np.repeat(k,mul) for k,mul in zip(ks,mults)]
    nodes=[np.array(_greville(k,degree)) for k in full2]
    q=np.array([[x,y] for x in nodes[0] for y in nodes[1]])
    C,z=data(q);z=(C@coef+z).reshape(len(nodes[0]),len(nodes[1]))
    coeff=np.linalg.solve(_basis(full2[0],degree,nodes[0],np),
                          np.linalg.solve(_basis(full2[1],degree,nodes[1],np),z.T).T)
    return degree,ks,mults,full2,nodes,coeff,span


def _average(t,p,k,m,eps):
    """Exact symmetric box average of a piecewise-polynomial B-spline.

    Integrating raises the degree and continuity by one. A small shift
    on each side of the original knots gives a C2 surface after averaging,
    avoiding a GeomAbs_C0 offset on the raw C1 cap.
    """
    n=len(t)-p-1
    knots=[2*eps]+sorted(float(x+delta) for x in k[1:-1] for delta in (-eps,eps))+[1-2*eps]
    if min(np.diff(knots))<=1e-9:return None
    mults=[p+2]+[q for x in m[1:-1] for q in (x,x)]+[p+2]
    new=np.repeat(knots,mults);nodes=np.array(_greville(new,p+1))
    # Repeated floating-point end knots can average a few ulps outside
    # the respective end; preserve the exact clamped interpolation rows.
    nodes[0]=new[0];nodes[-1]=new[-1]
    fac=np.array([(t[i+p+1]-t[i])/(p+1) for i in range(n)])
    integ=np.vstack([np.zeros(n),np.cumsum(np.diag(fac),axis=0)])
    ti=np.r_[t[0],t,t[-1]]
    vals=(_basis(ti,p+1,nodes+eps,np)-_basis(ti,p+1,nodes-eps,np))@integ/(2*eps)
    T=np.linalg.solve(_basis(new,p+1,nodes,np),vals)
    # Normalize knot domain but retain the physical Greville positions.
    normalized=((np.array(knots)-knots[0])/(knots[-1]-knots[0])).tolist()
    return T,normalized,mults,nodes


def _surface(geom,coeff,span,knots,mults,nodes,degree):
    center,w,u,v,_,_,_=geom
    poles=[[App.Vector(*(center+u*(x-.5)*span[0]+v*(y-.5)*span[1]+w*coeff[i,j]))
            for j,y in enumerate(nodes[1])] for i,x in enumerate(nodes[0])]
    s=Part.BSplineSurface()
    s.buildFromPolesMultsKnots(poles,mults[0],mults[1],list(knots[0]),list(knots[1]),False,False,degree,degree)
    return s


def _dense_check(surf,edges,supports,tolerance,tangent_tol):
    # Independent dense sampling includes the line/arc endpoints where
    # a coarse native filling check can miss a localized deviation.
    for e,s in zip(edges,supports):
        for t in np.linspace(e.FirstParameter,e.LastParameter,241):
            pt=e.valueAt(t);uv=surf.parameter(pt)
            if (surf.value(*uv)-pt).Length>tolerance*.6:return False
            n=surf.normal(*uv);sn=s.normalAt(*s.Surface.parameter(pt))
            if abs(n.dot(sn)/(n.Length*sn.Length))<math.cos(tangent_tol*.9):return False
    return True


def rounded_rectangle_cap(wire,edges,supports,guide,tolerance,tangent_tol):
    """Strictly verified rounded-rectangle Patch; otherwise return None."""
    try:
        geom=_geometry(wire,edges,supports,tolerance)
        if geom is None:return None
        fit=_fit(geom,guide)
        if fit is None:return None
        degree,ks,mults,full,nodes,coeff,span=fit
        # Choose a small smoothing radius from the actual size and slope.
        # Verify after construction; halve the width if the measured
        # boundary/normal error is too large. No tolerance is relaxed.
        radius,slope=geom[-2:]
        width=min(radius*.02,.1*math.sqrt(tolerance*radius/abs(slope)))
        for div in (1.,2.,4.):
            try:
                avg=[_average(full[i],degree,ks[i],mults[i],width/div/span[i]) for i in range(2)]
                if any(x is None for x in avg):continue
                tu,tv=[x[0] for x in avg]
                surf=_surface(geom,tu@coeff@tv.T,span,[x[1] for x in avg],
                              [x[2] for x in avg],[x[3] for x in avg],degree+1)
                if not _dense_check(surf,edges,supports,tolerance,tangent_tol):continue
                result=_trim_graph_surface(surf,edges,supports,[1]*len(edges),tolerance)
                if result is not None:return result
            except Exception:continue
        # Exact C1 is still a valid G1 solution if a C2 average cannot be
        # made within the original tolerance; no invalid result is accepted.
        surf=_surface(geom,coeff,span,ks,mults,nodes,degree)
        if _dense_check(surf,edges,supports,tolerance,tangent_tol):
            return _trim_graph_surface(surf,edges,supports,[1]*len(edges),tolerance)
    except Exception:pass
    return None

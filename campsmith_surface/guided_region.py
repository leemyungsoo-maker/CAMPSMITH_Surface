# SPDX-License-Identifier: LGPL-2.1-or-later
"""Smooth single-face fit for a straight guide across a seven-edge region.

A two-edge end profile, two longitudinal edges and a three-edge opposite
profile define a trimmed polygonal parameter domain. A rectangular Coons
patch would propagate the corners of the three-edge profile into the
interior; instead fit a smooth spline over the polygon and trim it.
All original edges and the guide are verified at the original tolerance.
"""
import math
import FreeCAD as App
import Part
from .profile_network import _basis,TOL
from .end_conditions import distance,unit


def _ends(e):return e.valueAt(e.FirstParameter),e.valueAt(e.LastParameter)


def _order(edges,start):
    remaining=list(edges);out=[];p=start
    while remaining:
        found=[]
        for e in remaining:
            a,b=_ends(e)
            if (p-a).Length<=1e-6:found.append((e,False,b))
            if (p-b).Length<=1e-6:found.append((e,True,a))
        if len(found)!=1:return None
        e,rev,p=found[0];remaining.remove(e);out.append((e,rev))
    return out,p


def _on_chain(p,edges):return min(distance(p,e) for e in edges)<=TOL


def _topology(edges,guide):
    if len(edges)!=7 or guide.Length<=1e-5 or not isinstance(guide.Curve,Part.Line):return None
    ga,gb=_ends(guide)
    for i,left in enumerate(edges):
        if any(distance(p,left)<=TOL for p in (ga,gb)):continue
        for j,right in enumerate(edges):
            if j<=i or any(distance(p,right)<=TOL for p in (ga,gb)):continue
            groups=Part.sortEdges([e for k,e in enumerate(edges) if k not in (i,j)])
            if sorted(map(len,groups))!=[2,3]:continue
            short,long=sorted(groups,key=len)
            if _on_chain(ga,short) and _on_chain(gb,long):g0,g1,grev=ga,gb,False
            elif _on_chain(gb,short) and _on_chain(ga,long):g0,g1,grev=gb,ga,True
            else:continue
            for lrev in (False,True):
                l0,l1=_ends(left)
                if lrev:l0,l1=l1,l0
                start=_order(short,l0);end=_order(long,l1)
                if not start or not end:continue
                st,rt0=start;en,rt1=end
                r0,r1=_ends(right)
                if (rt0-r0).Length<=1e-6 and (rt1-r1).Length<=1e-6:rrev=False
                elif (rt0-r1).Length<=1e-6 and (rt1-r0).Length<=1e-6:rrev=True
                else:continue
                # The centerline must touch the first profile at its joint,
                # and the opposite profile on the middle edge.
                joint=_ends(st[0][0])[0 if st[0][1] else 1]
                if (g0-joint).Length>TOL or distance(g1,en[1][0])>TOL:continue
                mid,rev=en[1]
                try:t=(mid.Curve.parameter(g1)-mid.FirstParameter)/(mid.LastParameter-mid.FirstParameter)
                except Exception:continue
                t=1-t if rev else t
                if not 1e-5<t<1-1e-5:continue
                # Arrange left-to-right across the two end profiles.
                # Assignment of 'left' vs 'right' is arbitrary.
                def rec(item,a,b,center=None):
                    return (item[0],item[1],a,b,center)
                records=[rec(st[0],(0.,0.),(.5,0.)),rec(st[1],(.5,0.),(1.,0.)),
                         rec((right,rrev),(1.,0.),(1.,.7)),
                         rec(en[2],(.84,1.),(1.,.7)),
                         rec(en[1],(.16,1.),(.84,1.),t),
                         rec(en[0],(0.,.7),(.16,1.)),
                         rec((left,lrev),(0.,0.),(0.,.7))]
                # Wire order is bottom (left->right), up right side, then
                # reverse of each end profile element, and down left side.
                # Part.Wire/Part.sortEdges fixes edge orientations.
                return records,(guide,grev,(.5,0.),(.5,1.),None),g0,g1,rt0-l0
    return None



def automatic_center_guide(edges,rails,supports,orders):
    """Infer an optional straight ridge only for a symmetric 2+3 profile loop.

    The two input curves must be the two longitudinal rails. The proposed
    ridge joins the split profile's center to the opposite middle edge.
    Reject asymmetric, tilted, folded or incompatible configurations rather
    than prescribing a straight interior curve for arbitrary geometry.
    The returned edge is ephemeral; no document feature is created.
    """
    if len(edges)!=7 or len(rails)!=2 or any(o>1 for o in orders):return None
    try:
        left,right=rails
        remainder=[e for e in edges if not any(e.isSame(r) for r in rails)]
        groups=Part.sortEdges(remainder)
        if sorted(map(len,groups))!=[2,3]:return None
        short,long=sorted(groups,key=len)
        for lrev in (False,True):
            l0,l1=_ends(left)
            if lrev:l0,l1=l1,l0
            start=_order(short,l0);end=_order(long,l1)
            if not start or not end:continue
            st,rt0=start;en,rt1=end
            r0,r1=_ends(right)
            if not (((rt0-r0).Length<=TOL and (rt1-r1).Length<=TOL) or
                    ((rt0-r1).Length<=TOL and (rt1-r0).Length<=TOL)):continue
            g0=_ends(st[0][0])[0 if st[0][1] else 1]
            mid=en[1][0];g1=mid.valueAt((mid.FirstParameter+mid.LastParameter)/2)
            width=rt0-l0
            if width.Length<=TOL or (g1-g0).Length<=TOL:continue
            axis=unit(width);direction=unit(g1-g0)
            if abs(axis.dot(direction))>1e-6:continue
            # Reflect all seven edges in the center plane. Requiring the
            # entire input geometry to agree rules out accidental midpoint
            # coincidences and arbitrary non-symmetric freeform loops.
            def reflect(p):return p-axis*(2*(p-g0).dot(axis))
            pairs=[(left,right),(st[0][0],st[1][0]),(en[0][0],en[2][0]),(mid,mid)]
            if any(max(distance(reflect(p),b) for p in a.discretize(33))>TOL or
                   max(distance(reflect(p),a) for p in b.discretize(33))>TOL for a,b in pairs):continue
            ridge_normal=unit(direction.cross(axis))
            heights=[(p-g0).dot(ridge_normal) for e in edges for p in e.discretize(65)]
            if min(heights)<-TOL and max(heights)>TOL:continue
            # A ridge must lie in the tangent planes at its endpoints
            # whenever these are constrained; don't override user G1.
            compatible=True
            for e,s,o in zip(edges,supports,orders):
                if not o:continue
                for p in (g0,g1):
                    if distance(p,e)<=TOL:
                        normal=unit(s.normalAt(*s.Surface.parameter(p)))
                        if abs(normal.dot(direction))>math.sin(math.radians(.5)):
                            compatible=False
            if not compatible:continue
            guide=Part.makeLine(g0,g1)
            if _topology(edges,guide) is not None:return guide
    except Exception:return None
    return None


def _uv(rec,t):
    a,b=rec[2:4];return tuple(p+(q-p)*t for p,q in zip(a,b))


def _point(rec,t):
    e,rev,_,_,cross=rec
    if cross is not None: # smoothly place the actual guide crossing at u=.5
        a=cross/(1-cross);t=a*t/(1+(a-1)*t)
    return e.valueAt(e.FirstParameter+(e.LastParameter-e.FirstParameter)*(1-t if rev else t))


def _cap_projection(coeff,basis_u,basis_v,mask,normal,origin,inverse,np):
    """Active point constraints in the approximately quadratic fitting norm."""
    n=basis_u.shape[1];m=basis_v.shape[1];base=coeff.ravel();z=base.copy()
    active=[];ceiling=float(origin)+TOL*.25
    for _ in range(200):
        zcoef=z.reshape(n*m,3)@normal
        vals=basis_u@zcoef.reshape(n,m)@basis_v.T
        vals=np.where(mask,vals,-np.inf)
        if float(vals.max())<=origin+TOL*.5:return z.reshape(n*m,3)
        ix=np.unravel_index(np.argmax(vals),vals.shape)
        if ix in active:return None
        active.append(ix)
        for _ in range(40):
            if not active:
                z=base.copy();break
            J=np.array([(np.kron(basis_u[i],basis_v[j])[:,None]*normal[None,:]).ravel() for i,j in active])
            M=inverse(J.T)
            lam=np.linalg.lstsq(J@M,J@base-ceiling,rcond=1e-11)[0]
            if float(lam.min())>=-1e-7:
                z=base-M@lam;break
            active.pop(int(np.argmin(lam)))
        else:return None
    return None


def _tangent_rows(records,edges,supports,orders,matrix,np):
    rows=[]
    for r in records:
        idx=next((i for i,e in enumerate(edges) if e.isSame(r[0]) or
                  (abs(e.Length-r[0].Length)<1e-7 and
                   all(distance(p,r[0])<1e-7 for p in e.discretize(5)))),None)
        if idx is None:raise ValueError("Could not resolve an original guide-region boundary edge.")
        if not orders[idx]:continue
        support=supports[idx]
        a,b=r[2:4];d=np.array(b)-np.array(a);d=np.array([-d[1],d[0]])/np.linalg.norm(d)
        for t in np.linspace(.005,.995,41):
            p=_point(r,t);normal=np.array(tuple(unit(support.normalAt(*support.Surface.parameter(p)))))
            u,v=_uv(r,t);uv=np.array([u,v]);eps=1e-6
            # Select a direction transverse to the edge, with its step
            # inside the spline's rectangular parameter domain.
            plus=np.clip(uv+d*eps,0,1);minus=np.clip(uv-d*eps,0,1)
            if np.linalg.norm(plus-minus)<=eps*.1:raise ValueError("Invalid tangent row.")
            derivative=(matrix([tuple(plus)])[0]-matrix([tuple(minus)])[0])/np.linalg.norm(plus-minus)
            rows.append((derivative[:,None]*normal[None,:]).ravel())
    return np.array(rows)


def _fit_inverse(lhs,coeff,tangents,weight,np):
    """Low-rank G1 constraints and inverse fitting norm for anti-bulge QP."""
    _,sing,w=np.linalg.svd(lhs,full_matrices=False)
    if min(sing)<=1e-13*max(sing):return None,None
    inv=(w.T/(sing**2))@w;n=coeff.shape[0]
    def base_inverse(a):
        return (inv@a.reshape(n,-1)).reshape(a.shape)
    if len(tangents)==0:return coeff,base_inverse
    T=tangents;Z=base_inverse(T.T)
    K=T@Z+np.eye(len(T))/(weight*weight)
    fitted=coeff.ravel()-Z@np.linalg.solve(K,T@coeff.ravel())
    def inverse(a):
        u=base_inverse(a)
        return u-Z@np.linalg.solve(K,T@u)
    return fitted.reshape(n,3),inverse


def guided_region_filling(edges,internal,supports=None,orders=None):
    if len(internal)!=1:return None
    try:topo=_topology(edges,internal[0])
    except Exception:return None
    if topo is None:return None
    try:import numpy as np
    except ImportError:return None
    records,guide,g0,g1,width=topo;all_records=records+[guide]
    try:nvec=unit((g1-g0).cross(width))
    except Exception:return None
    # Only request the anti-bulge plane when the guide is at an extreme
    # and all original boundary points lie on one side of that plane.
    heights=[(p-g0).dot(nvec) for e in edges for p in e.discretize(65)]
    cap=False
    if max(heights)<=TOL:cap=True
    elif min(heights)>=-TOL:nvec=-nvec;cap=True
    normal=np.array(tuple(nvec));origin=g0.dot(nvec)
    if orders and any(o>1 for o in orders):return None
    orders=list(orders or [0]*len(edges));supports=list(supports or [None]*len(edges))
    for degree,spans in ((4,8),(5,8),(5,12),(5,16)):
        knots=sorted(set([i/spans for i in range(spans+1)]+[.16,.84,.3,.7,.5]))
        mults=[degree+1]+[1]*(len(knots)-2)+[degree+1]
        full=[k for k,m in zip(knots,mults) for _ in range(m)];n=len(full)-degree-1
        def matrix(uvs):
            u,v=zip(*uvs);a=_basis(full,degree,u,np);b=_basis(full,degree,v,np)
            return (a[:,:,None]*b[:,None,:]).reshape(len(uvs),n*n)
        samples=[(_uv(r,t),_point(r,t)) for r in all_records for t in np.linspace(0,1,101)]
        C=matrix([p[0] for p in samples]);P=np.array([tuple(p[1]) for p in samples])
        I=np.eye(n);D=np.diff(I,n=2,axis=0);D1=np.diff(I,axis=0)
        reg=np.concatenate([np.kron(D,I),np.kron(I,D),math.sqrt(2)*np.kron(D1,D1)])
        try:tangents=_tangent_rows(records,edges,supports,orders,matrix,np) if any(orders) else []
        except Exception:return None
        for weight in (100000.,10000.):
            try:
                lhs=np.concatenate([C*weight,reg,np.eye(n*n)*1e-6])
                rhs=np.concatenate([P*weight,np.zeros((len(reg)+n*n,3))])
                coef=np.linalg.lstsq(lhs,rhs,rcond=1e-13)[0]
                if not np.isfinite(coef).all():continue
                coef,inverse=_fit_inverse(lhs,coef,tangents,weight*.1,np)
                if coef is None:continue
                # A 0.0001 mm geometric constraint is unchanged. The cap
                # constrains the guide's intended no-bulge side, not tolerance.
                if cap:
                    ts=np.linspace(0,1,241);b=_basis(full,degree,ts,np)
                    mask=np.array([[v<=min(1.,.7+u*.3/.16,.7+(1-u)*.3/.16)+1e-10 for v in ts] for u in ts])
                    limited=_cap_projection(coef,b,b,mask,normal,origin,inverse,np)
                    if limited is None:continue
                    coef=limited
                if np.linalg.norm(C@coef-P,axis=1).max()>TOL*.75:continue
                poles=[[App.Vector(*[float(a) for a in q]) for q in row] for row in coef.reshape(n,n,3)]
                surf=Part.BSplineSurface();surf.buildFromPolesMultsKnots(poles,mults,mults,knots,knots,False,False,degree,degree)
                if max((surf.value(*_uv(r,t))-_point(r,t)).Length for r in all_records for t in np.linspace(0,1,251))>TOL*.85:continue
                if cap:
                    # Independently sample between fit grid nodes. A very
                    # small numerical excess can occur between grid nodes;
                    # reject a visible bulge instead of accepting it silently.
                    ts=np.linspace(0,1,361);b=_basis(full,degree,ts,np)
                    z=b@(coef@normal).reshape(n,n)@b.T-origin
                    mask=np.array([[v<=min(1.,.7+u*.3/.16,.7+(1-u)*.3/.16)+1e-10 for v in ts] for u in ts])
                    if float(z[mask].max())>.001:continue
                # Regular parametric surface in the actual trimmed region.
                if any(surf.getDN(u,v,1,0).cross(surf.getDN(u,v,0,1)).Length<=1e-7
                        for u in np.linspace(0,1,31) for v in np.linspace(0,1,31)
                        if v<=min(1.,.7+u*.3/.16,.7+(1-u)*.3/.16)):continue
                polygon=[(1.,0.),(.5,0.),(0.,0.),(0.,.7),(.16,1.),(.84,1.),(1.,.7),(1.,0.)]
                trimmed=[Part.Geom2d.Line2dSegment(App.Base.Vector2d(*a),App.Base.Vector2d(*b)).toShape(surf) for a,b in zip(polygon,polygon[1:])]
                face=Part.Face(surf,Part.Wire(trimmed))
                if not face.isValid() or face.getTolerance(1)>TOL:continue
                if any(distance(p,face)>TOL for e in list(edges)+list(internal) for p in e.discretize(65)):continue
                # The trimmed edge must follow its own original curve in
                # both directions, not just the closest point on the face.
                if any(distance(surf.value(*_uv(r,t)),r[0])>TOL for r in records for t in np.linspace(0,1,65)):continue
                if any(orders):
                    from .patch import _check_tangent
                    for e,s,o in zip(edges,supports,orders):
                        if o:_check_tangent(face,e,s)
                face.check(True)
                return face
            except Exception:continue
    return None

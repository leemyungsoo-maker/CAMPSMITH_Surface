# SPDX-License-Identifier: LGPL-2.1-or-later
"""High-accuracy graph patch for compatible multi-edge G1 boundaries.

The OCCT filling plate can satisfy the constraints before its B-spline
approximation and still leave invalid curve-on-surface representations.
Fit a separate height surface over a locally suitable plane, verify its
actual geometry, and trim it with copies of the original 3-D edges.
This is a fallback, not a universal replacement for general freeform filling.
"""
import math
import numpy as np
import FreeCAD as App
import Part


def _basis(x,k,p):
    x=np.asarray(x)
    a=((x[:,None]>=k[:-1])&(x[:,None]<k[1:])).astype(float)
    for r in range(1,p+1):
        m=len(k)-r-1
        l=k[r:r+m]-k[:m];h=k[r+1:r+1+m]-k[1:1+m]
        a=(a[:,:m]*np.divide(x[:,None]-k[:m],l,out=np.zeros((len(x),m)),where=l!=0)
           +a[:,1:m+1]*np.divide(k[r+1:r+1+m]-x[:,None],h,out=np.zeros((len(x),m)),where=h!=0))
    return a


def _derivative(x,k,p):
    a=_basis(x,k,p-1);m=len(k)-p-1
    l=k[p:p+m]-k[:m];h=k[p+1:p+1+m]-k[1:1+m]
    return p*(np.divide(a[:,:m],l,out=np.zeros((len(x),m)),where=l!=0)
              -np.divide(a[:,1:m+1],h,out=np.zeros((len(x),m)),where=h!=0))


def _tensor(a,b):
    return np.einsum("ni,nj->nij",a,b).reshape(len(a),-1)


def _matrix(uv,k,p):
    return _tensor(_basis(uv[:,0],k,p),_basis(uv[:,1],k,p))


def _samples(edges,supports,orders,count):
    points=[];normal_points=[];normals=[]
    for e,s,order in zip(edges,supports,orders):
        for i in range(count+1):
            pt=e.valueAt(e.FirstParameter+(e.LastParameter-e.FirstParameter)*i/count)
            points.append(tuple(pt))
            if order:
                n=s.normalAt(*s.Surface.parameter(pt))
                normal_points.append(tuple(pt));normals.append(tuple(n/n.Length))
    return np.array(points),np.array(normal_points),np.array(normals)


def _pcurve_error(face,edge,samples):
    pc=face.curveOnSurface(edge)
    if pc is None:raise ValueError("Missing curve on surface.")
    curve,a,b=pc
    if abs(a-edge.FirstParameter)>1e-7 or abs(b-edge.LastParameter)>1e-7:
        raise ValueError("Curve-on-surface parameter range mismatch.")
    maximum=0.
    for i in range(samples+1):
        t=a+(b-a)*i/samples;uv=curve.value(t)
        maximum=max(maximum,(edge.valueAt(t)-face.Surface.value(uv.x,uv.y)).Length)
    return maximum


def curve_surface_error(shape,samples=256):
    """Measure the actual 3-D / pcurve mismatch, not the edge/face distance."""
    return max((_pcurve_error(face,edge,samples) for face in shape.Faces
                for edge in face.Edges if not edge.Degenerated),default=0.)


def reconcile_sewn_pcurves(shape,tolerance):
    """Sewing may reset an edge's own tolerance below its pcurve error.

    Repair only the measured edge tolerances, on a copy. Never alter
    geometry, silently relax the user tolerance, or accept a BOP failure
    as a successful repair.
    """
    maximum=shape.getTolerance(1)
    if maximum<=1e-6 or maximum>tolerance:return shape
    if not any(isinstance(f.Surface,Part.BSplineSurface) for f in shape.Faces):return shape
    try:
        shape.check(True)
        return shape
    except Exception as exc:
        errors=[line for line in str(exc).splitlines() if line.startswith("Error in ")]
        if not errors or any("BOPAlgo_InvalidCurveOnSurface" not in line for line in errors):return shape
    try:
        copy=shape.copy()
        for face in copy.Faces:
            for edge in face.Edges:
                if edge.Degenerated:continue
                err=_pcurve_error(face,edge,400)
                if err*1.2>tolerance:return shape
                # The edge tolerance is distinct from vertex tolerance.
                if err>1e-7:
                    edge.limitTolerance(err*1.2,0,Part.Edge)
        if copy.getTolerance(1)>tolerance or not copy.isValid():return shape
        copy.check(True)
        return copy
    except Exception:return shape


def verify_face(face,edges,supports,orders,tolerance):
    """Native plate error is not proof of accuracy of the final BRep."""
    from .patch import _check_tangent
    if face.getTolerance(1)>tolerance:
        raise ValueError("Actual boundary tolerance exceeded 0.0001 mm.")
    for edge,support,order in zip(edges,supports,orders):
        for pt in edge.discretize(129):
            uv=face.Surface.parameter(pt)
            if (pt-face.Surface.value(*uv)).Length>tolerance:
                raise ValueError("Final surface does not follow boundary within 0.0001 mm.")
        if order:_check_tangent(face,edge,support)
    face.check(True)



def _trim_graph_surface(surf,edges,supports,orders,tolerance):
    """Use original 3-D edges and retain all strict geometric checks."""
    groups=Part.sortEdges([e.copy() for e in edges])
    if len(groups)!=1:return None
    face=Part.Face(surf,Part.Wire(groups[0]))
    face.fix(1e-7,1e-7,tolerance)
    if not face.isValid() or len(face.Edges)!=len(edges) or face.Area<=0:return None
    error=curve_surface_error(face,400)
    if error>tolerance*.75 or face.getTolerance(1)>tolerance:return None
    # A BRep must describe its real approximation error; do not increase
    # the requested working tolerance or accept out-of-tolerance edges.
    face.limitTolerance(max(1e-7,error*1.2))
    verify_face(face,edges,supports,orders,tolerance)
    return face


def graph_filling(edges,supports,orders,guide,tolerance,tangent_tol,refined=False):
    if len(edges)<4 or not any(orders) or any(o>1 for o in orders):return None
    # Centering makes the fit independent of the world's coordinate origin.
    ps,np0,ns=_samples(edges,supports,orders,240 if refined else 120)
    center=ps.mean(axis=0);ps-=center;np0-=center
    _,_,vs=np.linalg.svd(ns,full_matrices=False)
    _,_,position_axes=np.linalg.svd(ps,full_matrices=False)
    # Boundary geometry is also useful when only a subset has G1. Pick
    # the frame with the best worst-case support slope.
    w=max((vs[0],position_axes[-1]),key=lambda n:min(abs(ns@n)))
    # A nearly vertical or folded support is not safely representable here.
    if min(abs(ns@w))<.2:return None
    axis=np.eye(3)[np.argmin(np.abs(w))]
    u=np.cross(w,axis);u/=np.linalg.norm(u);v=np.cross(w,u)
    frame=np.array([u,v]).T
    xy=ps@frame;lo=xy.min(axis=0);hi=xy.max(axis=0)
    span=hi-lo
    if min(span)<tolerance*100:return None
    lo-=span*.08;hi+=span*.08;span=hi-lo
    uv=(xy-lo)/span;z=ps@w
    nuv=(np0@frame-lo)/span;der=-ns@frame/(ns@w)[:,None]
    # A weak approximation guide and second-difference energy control the
    # unconstrained interior. They are never accepted instead of G1/G0.
    a,b,c,d=guide.ParameterRange
    ap=np.array([tuple(guide.valueAt(a+(b-a)*i/24,c+(d-c)*j/24))
                 for i in range(25) for j in range(25)])-center
    auv=(ap@frame-lo)/span
    mask=np.all((auv>.02)&(auv<.98),axis=1)
    if refined:
        # A high-density graph must follow the actual trimmed interior,
        # not an extrapolation outside the native filling face.
        mask &= np.array([guide.isInside(App.Vector(*(point+center)),1e-5,True) for point in ap])
    auv=auv[mask];az=ap[mask]@w
    if len(az)<20:return None
    dense,dn,dnorm=_samples(edges,supports,orders,400)
    dense-=center;dn-=center
    duv=(dense@frame-lo)/span;dnuv=(dn@frame-lo)/span
    # Try the smaller representation first, then a finer fit. Use
    # dimensionless slope weights scaled to the size of the input.
    scale=max(span)/100.
    for n,dw in (((58,.012),) if refined else ((22,.01),(30,.01),(34,.006))):
        try:
            p=7 if refined else 5;ks=np.linspace(0,1,n-p+1);mult=[p+1]+[1]*(len(ks)-2)+[p+1];k=np.repeat(ks,mult)
            B=_matrix(uv,k,p)
            D1=_tensor(_derivative(nuv[:,0],k,p),_basis(nuv[:,1],k,p))/span[0]
            D2=_tensor(_basis(nuv[:,0],k,p),_derivative(nuv[:,1],k,p))/span[1]
            diff=np.diff(np.eye(n),n=2,axis=0)
            reg=np.concatenate([np.kron(diff,np.eye(n)),np.kron(np.eye(n),diff)])
            weight=dw*scale;regular=1e-5;guide_weight=.001 if refined else regular
            C=np.concatenate([B,D1*weight,D2*weight,_matrix(auv,k,p)*guide_weight,reg*regular])
            y=np.concatenate([z,der[:,0]*weight,der[:,1]*weight,az*guide_weight,np.zeros(len(reg))])
            if refined:
                # A denser, degree-seven representation resolves steep
                # boundary-normal changes. The positive diagonal protects
                # the least-squares normal equations; the geometric checks
                # below, not the algebraic residual, determine acceptance.
                normal=C.T@C
                normal.flat[::len(normal)+1]+=1e-12
                coeff=np.linalg.solve(normal,C.T@y)
                del normal
            else:
                coeff=np.linalg.lstsq(C,y,rcond=1e-12)[0]
            # The fairing pass builds its own lattice; release the dense
            # baseline fitting matrices before constructing that candidate.
            del C,y,reg,B,D1,D2
            if not np.all(np.isfinite(coeff)) or max(abs(coeff))>6*max(span):continue
            # Reserve margin for constructing the pcurve and sewing.
            if max(abs(_matrix(duv,k,p)@coeff-dense@w))>tolerance*(.75 if refined else .5):continue
            if refined and max(abs(_matrix(auv,k,p)@coeff-az))>max(.02,max(span)*.001):continue
            g=[sum(k[i+1:i+p+1])/p for i in range(n)]
            poles=[[App.Vector(*(center+u*(lo[0]+i*span[0])+v*(lo[1]+j*span[1])+w*coeff[ii*n+jj]))
                    for jj,j in enumerate(g)] for ii,i in enumerate(g)]
            surf=Part.BSplineSurface()
            surf.buildFromPolesMultsKnots(poles,mult,mult,ks.tolist(),ks.tolist(),False,False,p,p)
            if any(abs(np.dot(tuple(surf.normal(*q)),normal))<math.cos(tangent_tol)
                   for q,normal in zip(dnuv,dnorm)):continue
            if refined and all(o==1 for o in orders):
                # First try to remove oscillation energy in the interior
                # without modifying the exact original 3-D boundary.
                # If the fair fit fails any check the proven fit below
                # remains available.
                try:
                    from .fair_boundary import fair_graph_surfaces
                    for candidate in fair_graph_surfaces(edges,supports,orders,guide,surf,tolerance,tangent_tol):
                        try:
                            face=_trim_graph_surface(candidate,edges,supports,orders,tolerance)
                            if face is not None:return face
                        except Exception:continue
                except Exception:pass
            face=_trim_graph_surface(surf,edges,supports,orders,tolerance)
            if face is not None:return face
        except Exception:
            continue
    return None

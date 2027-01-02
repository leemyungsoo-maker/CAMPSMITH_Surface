# SPDX-License-Identifier: LGPL-2.1-or-later
"""Fair, bounded height-field fallback for difficult multi-edge G1 filling.

The dense position/normal fit can leave local oscillations inside the
trimmed boundary. Use a grid aligned with the region, mixed second and
third difference energy, and reweight only boundary constraint residuals
that need it. The native filling is merely a weak interior guide, not a
user-specified curve. All actual G0/G1 and BRep checks remain mandatory.
"""
import math
import numpy as np
import FreeCAD as App
import Part


def _frame(points,normals):
    """Use the same height direction as the precise graph solver."""
    center=points.mean(axis=0)
    points=points-center
    _,_,vs=np.linalg.svd(normals,full_matrices=False)
    _,_,position_axes=np.linalg.svd(points,full_matrices=False)
    w=max((vs[0],position_axes[-1]),key=lambda n:min(abs(normals@n)))
    axis=np.eye(3)[np.argmin(np.abs(w))]
    u=np.cross(w,axis);u/=np.linalg.norm(u);v=np.cross(w,u)
    return center,w,u,v


def _surface(coeff,center,w,u,v,lo,span,k,p,knots,mults):
    n=len(k)-p-1
    g=[sum(k[i+1:i+p+1])/p for i in range(n)]
    poles=[[App.Vector(*(center+u*(lo[0]+i*span[0])+v*(lo[1]+j*span[1])+w*coeff[ii*n+jj]))
            for jj,j in enumerate(g)] for ii,i in enumerate(g)]
    surf=Part.BSplineSurface()
    surf.buildFromPolesMultsKnots(poles,mults,mults,knots.tolist(),knots.tolist(),False,False,p,p)
    return surf


def _projected_polygon(edges,center,frame):
    groups=Part.sortEdges(edges)
    if len(groups)!=1:return None
    segments=[np.array([tuple(q) for q in edge.discretize(129)]) for edge in groups[0]]
    for reverse in (False,True):
        connected=[segments[0][::-1] if reverse else segments[0]]
        for s in segments[1:]:
            if np.linalg.norm(connected[-1][-1]-s[-1])<np.linalg.norm(connected[-1][-1]-s[0]):s=s[::-1]
            if np.linalg.norm(connected[-1][-1]-s[0])>1e-4:break
            connected.append(s)
        if len(connected)==len(segments) and np.linalg.norm(connected[-1][-1]-connected[0][0])<=1e-4:
            return (np.concatenate(connected)-center)@frame
    return None


def _inside_polygon(points,polygon):
    # Ray crossing, independent of the wire orientation.
    x,y=points.T;inside=np.zeros(len(points),dtype=bool)
    for (a,b),(c,d) in zip(polygon,np.roll(polygon,-1,axis=0)):
        if b==d:continue
        inside^=((b>y)!=(d>y))&(x<(c-a)*(y-b)/(d-b)+a)
    return inside


def _variation_grid(edges,center,w,u,v,count=129):
    frame=np.array([u,v]).T
    polygon=_projected_polygon(edges,center,frame)
    if polygon is None:return None
    lo=polygon.min(axis=0);hi=polygon.max(axis=0);span=hi-lo
    if min(span)<=1e-7:return None
    x,y=np.meshgrid(np.linspace(lo[0],hi[0],count),np.linspace(lo[1],hi[1],count))
    points=np.stack([x.ravel(),y.ravel()],axis=1)
    mask=_inside_polygon(points,polygon)
    if np.count_nonzero(mask)<100:return None
    return center,w,frame,points,mask,span,count


def _grid_variation(surf,grid):
    """RMS, 99th percentile and peak of third height differences (1/mm²).

    Only finite differences completely inside the original trimmed loop
    contribute. A common physical grid lets differently oriented knot
    lattices be compared, rather than comparing their control polygons.
    This is an oscillation indicator, not proof of G2/G3 continuity.
    """
    center,w,frame,points,mask,span,count=grid
    # A graph uses affine coordinates in the projection plane.
    def project(a,b):return (np.array(tuple(surf.value(a,b)))-center)@frame
    origin=project(0,0)
    xy=np.array([project(1,0)-origin,project(0,1)-origin])
    uv=(points[mask]-origin)@np.linalg.inv(xy)
    if np.any(uv<-1e-7) or np.any(uv>1+1e-7):return None
    z=np.full(len(points),np.nan)
    z[mask]=[(np.array(tuple(surf.value(*q)))-center)@w for q in uv]
    z=z.reshape(count,count)
    dx,dy=span/(count-1)
    vals=[np.diff(z,3,axis=1)/dx**3,np.diff(z,3,axis=0)/dy**3,
          np.diff(np.diff(z,2,axis=1),1,axis=0)/(dx**2*dy),
          np.diff(np.diff(z,1,axis=1),2,axis=0)/(dx*dy**2)]
    flat=np.concatenate([x[np.isfinite(x)] for x in vals])
    if len(flat)<100:return None
    return np.array([np.sqrt(np.mean(flat**2)),np.percentile(abs(flat),99),max(abs(flat))])


def graph_variation(surf,edges,supports,orders,count=129):
    """Diagnostic on one graph surface using the original boundary frame."""
    from .precise_boundary import _samples
    ps,_,ns=_samples(edges,supports,orders,240)
    center,w,u,v=_frame(ps,ns)
    grid=_variation_grid(edges,center,w,u,v,count)
    return _grid_variation(surf,grid) if grid is not None else None


def fair_graph_surfaces(edges,supports,orders,guide,baseline,tolerance,tangent_tol):
    """Yield smoother graph candidates; caller must perform BRep checks.

    Deliberately limited to all-G1 boundary loops with a graph
    representation. No user guide, boundary geometry, or tolerance is
    replaced. The baseline remains available when fairing is unsuccessful.
    """
    from .precise_boundary import _samples,_basis,_derivative,_matrix,_tensor
    if len(edges)<4 or not all(o==1 for o in orders):return
    ps,np0,ns=_samples(edges,supports,orders,240)
    center,w,bu,bv=_frame(ps,ns);ps-=center;np0-=center
    if min(abs(ns@w))<.2:return
    grid=_variation_grid(edges,center,w,bu,bv)
    if grid is None:return
    previous=_grid_variation(baseline,grid)
    if previous is None or previous[0]<=1e-12:return
    # Principal in-plane axes avoid a knot grid fighting a diagonal long
    # edge. Keep the original height direction to preserve graph topology.
    principal=np.linalg.svd(ps@np.array([bu,bv]).T,full_matrices=False)[2][0]
    phi=math.atan2(principal[1],principal[0])+math.pi/2
    a,b,c,d=guide.ParameterRange
    ap=np.array([tuple(guide.valueAt(a+(b-a)*i/24,c+(d-c)*j/24))
                 for i in range(25) for j in range(25)])-center
    mask0=np.array([guide.isInside(App.Vector(*(q+center)),1e-5,True) for q in ap])
    dense,dn,dnorm=_samples(edges,supports,orders,400);dense-=center;dn-=center
    z=ps@w;target=dense@w
    # Lower-pole aligned fit first, then a higher resolution aligned or
    # original frame if needed. The original fit is still the fallback.
    for angle,n,p in ((phi,48,6),(0.,58,7)):
        u=bu*math.cos(angle)+bv*math.sin(angle);v=np.cross(w,u)
        frame=np.array([u,v]).T
        xy=ps@frame;lo=xy.min(axis=0);hi=xy.max(axis=0);span=hi-lo
        if min(span)<tolerance*100:continue
        lo-=span*.08;hi+=span*.08;span=hi-lo
        uv=(xy-lo)/span;nuv=(np0@frame-lo)/span
        der=-ns@frame/(ns@w)[:,None]
        auv=(ap@frame-lo)/span
        mask=np.all((auv>.02)&(auv<.98),axis=1)&mask0
        auv=auv[mask];az=ap[mask]@w
        if len(az)<20:continue
        duv=(dense@frame-lo)/span;dnuv=(dn@frame-lo)/span
        ks=np.linspace(0,1,n-p+1);mult=[p+1]+[1]*(len(ks)-2)+[p+1];k=np.repeat(ks,mult)
        B=_matrix(uv,k,p)
        D1=_tensor(_derivative(nuv[:,0],k,p),_basis(nuv[:,1],k,p))/span[0]
        D2=_tensor(_basis(nuv[:,0],k,p),_derivative(nuv[:,1],k,p))/span[1]
        A=_matrix(auv,k,p);dv=_matrix(duv,k,p)
        dd1=_tensor(_derivative(dnuv[:,0],k,p),_basis(dnuv[:,1],k,p))/span[0]
        dd2=_tensor(_basis(dnuv[:,0],k,p),_derivative(dnuv[:,1],k,p))/span[1]
        # Discrete bending plus variation of bending. Mixed differences
        # suppress checkerboard/diagonal waves. Form the normal penalties
        # directly to avoid a large dense stacked constraint matrix.
        E=np.eye(n);d0=np.diff(E,axis=0);d2=np.diff(E,n=2,axis=0);d3=np.diff(E,n=3,axis=0)
        H2=np.kron(d2.T@d2,E)+np.kron(E,d2.T@d2)
        HM=np.kron(d0.T@d0,d0.T@d0)
        H3=np.kron(d3.T@d3,E)+np.kron(E,d3.T@d3)
        wg=.012*max(span)/100.;rw=3e-5;gw=.0003
        penalty=rw**2*(H2+2*HM+10*H3)+gw**2*(A.T@A)
        del H2,HM,H3
        penalty.flat[::len(penalty)+1]+=1e-12
        ga=gw**2*(A.T@az)
        pw=np.ones(len(B));tw=np.ones(len(D1))
        for _ in range(8):
            C=np.concatenate([B*pw[:,None],D1*(wg*tw)[:,None],D2*(wg*tw)[:,None]])
            y=np.concatenate([z*pw,der[:,0]*wg*tw,der[:,1]*wg*tw])
            coeff=np.linalg.solve(C.T@C+penalty,C.T@y+ga)
            if not np.all(np.isfinite(coeff)) or max(abs(coeff))>6*max(span):break
            pe=abs(dv@coeff-target)
            normals=w[None,:]-(dd1@coeff)[:,None]*u-(dd2@coeff)[:,None]*v
            cos=np.abs(np.einsum("ij,ij->i",normals,dnorm)/np.linalg.norm(normals,axis=1))
            an=np.arccos(np.clip(cos,-1.,1.))
            # Interior deviation from the native solution is limited;
            # it is not a user guide and may contain numerical ripples.
            # No relaxation of actual G0 or G1 constraints is involved.
            if (pe.max()<tolerance*.6 and an.max()<tangent_tol*.96 and
                    max(abs(A@coeff-az))<=max(.02,max(span)*.0015)):
                surf=_surface(coeff,center,w,u,v,lo,span,k,p,ks,mult)
                score=_grid_variation(surf,grid)
                if (score is not None and score[0]<=previous[0]*.8 and
                        score[1]<=previous[1] and score[2]<=previous[2]):
                    yield surf
                    break
            # Strengthen only violating boundary neighborhoods using
            # independent dense samples, instead of overconstraining the
            # entire surface with stronger global interpolation weights.
            pp=np.array([np.interp(np.arange(241)/240,np.arange(401)/400,ee)
                         for ee in pe.reshape(len(edges),401)]).ravel()
            aa=np.array([np.interp(np.arange(241)/240,np.arange(401)/400,ee)
                         for ee in an.reshape(len(edges),401)]).ravel()
            pw=np.minimum(40,pw*np.clip(pp/(tolerance*.45),1,3))
            tw=np.minimum(20,tw*np.clip(aa/(tangent_tol*.72),1,3))

# SPDX-License-Identifier: LGPL-2.1-or-later
"""Gordon-style height-field interpolation for orthogonal chord networks.

An elliptic rim defines a disk in normalized coordinates. Factor the exact
rim out of the height field, interpolate the residual on the guide network,
then trim the smooth polynomial surface with a circle in its UV domain.
Only compatible, monotonic full chords are accepted; the native filling
solver remains available for other configurations.
"""
import math
import FreeCAD as App
import Part
from .end_conditions import unit,distance

TOL=1e-4


def _nodes(n):
    return [math.cos(math.pi*(i+.5)/n) for i in range(n)]


def _lagrange(values,x):
    out=[]
    for i,v in enumerate(values):
        q=1.
        for j,w in enumerate(values):
            if i!=j:q*=(x-w)/(v-w)
        out.append(q)
    return out


def elliptic_network(edges,guides):
    if len(edges)!=1 or not guides:return None
    rim=edges[0];c=rim.Curve
    if not rim.isClosed() or not isinstance(c,(Part.Ellipse,Part.Circle)):return None
    try:
        import numpy as np
        from numpy.polynomial.chebyshev import chebfit,chebval
    except ImportError:
        return None
    center=c.Center;normal=unit(c.Axis);x=unit(c.XAxis);y=unit(normal.cross(x))
    rx=c.MajorRadius if isinstance(c,Part.Ellipse) else c.Radius
    ry=c.MinorRadius if isinstance(c,Part.Ellipse) else c.Radius
    def coord(p):
        d=p-center;return d.dot(x)/rx,d.dot(y)/ry,d.dot(normal)
    families=[[],[]]
    for e in guides:
        pts=[coord(e.valueAt(e.FirstParameter+(e.LastParameter-e.FirstParameter)*i/128)) for i in range(129)]
        spans=[max(p[i] for p in pts)-min(p[i] for p in pts) for i in (0,1)]
        k=0 if spans[0]>spans[1] else 1;other=1-k;fixed=sum(p[other] for p in pts)/len(pts)
        if max(abs(p[other]-fixed) for p in pts)>1e-7 or abs(fixed)>=1-1e-6:return None
        radius=math.sqrt(1-fixed*fixed)
        a,b=e.FirstParameter,e.LastParameter
        if pts[0][k]>pts[-1][k]:a,b=b,a;pts.reverse()
        if abs(pts[0][k]+radius)>1e-6 or abs(pts[-1][k]-radius)>1e-6 or max(abs(pts[0][2]),abs(pts[-1][2]))>TOL:return None
        if any(p[k]>q[k]+1e-9 for p,q in zip(pts,pts[1:])):return None
        if any(abs(fixed-old[0])<1e-6 for old in families[k]):return None
        def height(t,e=e,a=a,b=b,k=k,radius=radius):
            lo,hi=0.,1.;target=t*radius
            for _ in range(48):
                m=(lo+hi)/2
                if coord(e.valueAt(a+(b-a)*m))[k]<target:lo=m
                else:hi=m
            return coord(e.valueAt(a+(b-a)*(lo+hi)/2))[2]
        families[k].append((fixed,radius,height))
    # Validate intersections against the real sections, not their poles.
    for v,r,h in families[0]:
        for u,s,g in families[1]:
            if u*u+v*v>=1-1e-8:return None
            gap=abs(h(u/r)-g(v/s))
            if gap>TOL:raise ValueError("Internal curves do not meet at their crossing (height difference {:.6g} mm).".format(gap))
    if max(map(len,families))>7:return None
    def basis_matrix(full,degree,params):
        def row(t):
            base=[float(full[i]<=t<full[i+1]) for i in range(len(full)-1)]
            if t==full[-1]:
                # At the last clamped knot use the one-sided limit.
                return [0.]*(len(full)-degree-2)+[1.]
            for k in range(1,degree+1):
                base=[
                      ((t-full[i])/(full[i+k]-full[i])*base[i] if full[i+k]>full[i] else 0.)+
                      ((full[i+k+1]-t)/(full[i+k+1]-full[i+1])*base[i+1] if full[i+k+1]>full[i+1] else 0.)
                      for i in range(len(base)-1)]
            return base
        return np.array([row(t) for t in params])

    def greville(full,degree):
        return [sum(full[i+1:i+degree+1])/degree for i in range(len(full)-degree-1)]

    for spans in (16,32,48,72,96):
        knots=[(1-math.cos(math.pi*i/spans))/2 for i in range(spans+1)]
        cubic=[0.]*4+knots[1:-1]+[1.]*4
        nodes=greville(cubic,3);matrix=basis_matrix(cubic,3,nodes)
        models=[]
        for family in families:
            result=[]
            for fixed,r,h in family:
                if r<1-1e-8:
                    ts=_nodes(15);coef=chebfit(ts,[h(t)/(r*r*(1-t*t)) for t in ts],14)
                    values=[chebval((2*t-1)/r,coef) for t in nodes]
                else:
                    def residual_sample(t):
                        if abs(t)>=1-1e-10:
                            sign=1 if t>=0 else -1
                            t1=sign*(1-1e-5);t2=sign*(1-2e-5)
                            return 2*h(t1)/(1-t1*t1)-h(t2)/(1-t2*t2)
                        return h(t)/(1-t*t)
                    values=[residual_sample(2*t-1) for t in nodes]
                result.append((fixed,np.linalg.solve(matrix,np.array(values))))
            models.append(result)
        us=[m[0] for m in models[1]];vs=[m[0] for m in models[0]]
        degree=max(3,len(us)-1,len(vs)-1)+2
        mults=[degree+1]+[degree-2]*(spans-1)+[degree+1]
        full=[k for k,m in zip(knots,mults) for _ in range(m)]
        target=greville(full,degree);matrix=basis_matrix(full,degree,target)
        cub_eval=basis_matrix(cubic,3,target)
        f=np.array([cub_eval@p for _,p in models[0]])
        g=np.array([cub_eval@p for _,p in models[1]])
        # Intersections use the original guide network values.
        cross=np.array([[float(basis_matrix(cubic,3,[(u+1)/2])[0]@p) for u in us] for _,p in models[0]])
        z=[]
        for i,u0 in enumerate(target):
            u=2*u0-1;lu=_lagrange(us,u);row=[]
            for j,v0 in enumerate(target):
                v=2*v0-1;lv=_lagrange(vs,v)
                h=sum(w*f[k,i] for k,w in enumerate(lv))+sum(w*g[k,j] for k,w in enumerate(lu))
                h-=sum(w*t*cross[k,l] for k,w in enumerate(lv) for l,t in enumerate(lu))
                row.append((1-u*u-v*v)*h)
            z.append(row)
        try:
            coeff=np.linalg.solve(matrix,np.linalg.solve(matrix,np.array(z)).T).T
            if not np.isfinite(coeff).all() or np.max(np.abs(coeff))>1e5*max(rx,ry):continue
            poles=[[center+x*(rx*(2*u-1))+y*(ry*(2*v-1))+normal*float(coeff[i,j]) for j,v in enumerate(target)] for i,u in enumerate(target)]
            surf=Part.BSplineSurface();surf.buildFromPolesMultsKnots(poles,mults,mults,knots,knots,False,False,degree,degree)
            if any((p-surf.value((coord(p)[0]+1)/2,(coord(p)[1]+1)/2)).Length>TOL
                   for e in [rim]+list(guides) for p in e.discretize(257)):
                continue
            uv=Part.Geom2d.Circle2d(App.Base.Vector2d(.5,.5),.5)
            for count in (8,16,4,1):
                try:
                    rim_edges=[uv.toShape(surf)] if count==1 else [Part.Geom2d.ArcOfCircle2d(uv,i*2*math.pi/count,(i+1)*2*math.pi/count).toShape(surf) for i in range(count)]
                    face=Part.Face(surf,Part.Wire(rim_edges))
                    if not face.isValid():continue
                    # The surface is a height field with exactly linear XY
                    # coordinates, trimmed to the UV disk. Direct residual
                    # checks above are dense; additionally check membership
                    # in the trimmed face and the reverse rim deviation.
                    if any(distance(p,face)>TOL for e in [rim]+list(guides) for p in e.discretize(33)):continue
                    if max(distance(p,rim) for e in face.OuterWire.Edges for p in e.discretize(61))<=TOL:return face
                except Exception:continue
        except Exception:continue
    return None

# SPDX-License-Identifier: LGPL-2.1-or-later
"""Two-rail guided loft: one tensor-product surface interpolating four sides."""
import math
import FreeCAD as App
import Part
from .profile_network import _basis, _greville, _ordered_chain
from .end_conditions import distance, unit

JOIN_TOL = 1e-6
FIT_TOL = 5e-6
VERIFY_TOL = 1e-5


def _near(a,b):
    return (a-b).Length <= JOIN_TOL


def rail_wire(refs):
    """Combine the selected edge groups, including from different objects."""
    from .loft import profile_wire
    edges=[]
    for obj,names in refs:
        if obj is None:raise ValueError("A rail source has been deleted.")
        edges.extend(profile_wire(obj,names).Edges)
    if not edges:raise ValueError("Select both rails.")
    if any(e.isSame(f) for i,e in enumerate(edges) for f in edges[:i]):
        raise ValueError("A rail contains a duplicate edge.")
    groups=Part.sortEdges(edges)
    if len(groups)!=1:raise ValueError("Each rail must be one connected chain.")
    wire=Part.Wire(groups[0])
    if not wire.isValid() or wire.isClosed() or len(wire.Edges)!=len(edges):
        raise ValueError("Each rail must be an open, unbranched wire.")
    return wire


def _open_chain(wire):
    edges=wire.Edges
    if wire.isClosed() or not edges:raise ValueError("Rail loft requires open profiles and open rails.")
    ends=[p for e in edges for p in (e.valueAt(e.FirstParameter),e.valueAt(e.LastParameter))]
    tips=[p for p in ends if sum(_near(p,q) for q in ends)==1]
    if len(tips)!=2:raise ValueError("Each profile and rail must be one open, unbranched chain.")
    ordered=_ordered_chain(edges,tips[0])
    if ordered is None or not _near(ordered[1],tips[1]):
        raise ValueError("Rail loft requires tangent-connected edges within each profile and rail.")
    return ordered[0]


class Chain:
    def __init__(self,wire):
        self.edges=_open_chain(wire)
        self._setup()

    def _setup(self):
        self.start=self.edges[0][0].valueAt(self.edges[0][1])
        self.end=self.edges[-1][0].valueAt(self.edges[-1][2])
        length=sum(e.Length for e,_,_ in self.edges)
        self.breaks=[0.]
        for e,_,_ in self.edges:
            if e.Length<=JOIN_TOL:raise ValueError("A profile or rail has a degenerate edge.")
            self.breaks.append(self.breaks[-1]+e.Length/length)
        self.breaks[-1]=1.

    def flip(self):
        self.edges=[(e,b,a) for e,a,b in reversed(self.edges)]
        self._setup()

    def value(self,t):
        if t<=0:return self.start
        if t>=1:return self.end
        i=next(i for i,k in enumerate(self.breaks[1:]) if t<=k)
        e,a,b=self.edges[i]
        q=(t-self.breaks[i])/(self.breaks[i+1]-self.breaks[i])
        # A single edge retains its native parameter. Arc-length in a
        # multi-edge chain gives matching derivative speed at G1 joints.
        if len(self.edges)==1 or isinstance(e.Curve,(Part.Line,Part.Circle)):
            return e.valueAt(a+q*(b-a))
        if q<=0:return e.valueAt(a)
        if q>=1:return e.valueAt(b)
        return e.valueAt(e.getParameterByLength(e.Length*(q if b>a else 1-q)))

    def special_knots(self,degree):
        out=[(t,degree-1) for t in self.breaks[1:-1]]
        if len(self.edges)==1 and isinstance(self.edges[0][0].Curve,Part.BSplineCurve):
            e,a,b=self.edges[0];c=e.Curve
            for k,m in zip(c.getKnots(),c.getMultiplicities()):
                t=(k-a)/(b-a)
                if 1e-9<t<1-1e-9:
                    if c.Degree-m<1:
                        raise ValueError("A B-spline profile or rail has a non-smooth internal knot.")
                    out.append((t,max(1,degree-(c.Degree-m))))
        return out


def _orient(profiles,rails):
    p0,p1=map(Chain,profiles);r0,r1=map(Chain,rails)
    # Let the first profile define the u direction. Rail order and all
    # curve orientations are independent of the order of picking.
    if not (_near(r0.start,p0.start) or _near(r0.end,p0.start)):r0,r1=r1,r0
    for rail,point in ((r0,p0.start),(r1,p0.end)):
        if _near(rail.end,point):rail.flip()
        if not _near(rail.start,point):
            raise ValueError("Each rail must meet a different endpoint of the first profile (within 0.000001 mm).")
    if _near(p1.end,r0.end):p1.flip()
    if not (_near(p1.start,r0.end) and _near(p1.end,r1.end)):
        raise ValueError("Both rails must meet the corresponding end-profile endpoints (within 0.000001 mm).")
    return p0,p1,r0,r1


def _fit_pair(a,b,degree,np):
    special=a.special_knots(degree)+b.special_knots(degree)
    for spans in (4,8,12,16,24,32,48,64,96,128):
        knots=sorted(set(round(t,12) for t in [i/spans for i in range(spans+1)]+[t for t,_ in special]))
        mult=[degree+1]+[max([1]+[m for t,m in special if abs(t-k)<1e-10]) for k in knots[1:-1]]+[degree+1]
        full=[k for k,m in zip(knots,mult) for _ in range(m)]
        nodes=_greville(full,degree)
        mat=_basis(full,degree,nodes,np)
        coeff=np.linalg.solve(mat,np.array([[*tuple(a.value(t)),*tuple(b.value(t))] for t in nodes]))
        if not np.isfinite(coeff).all():continue
        ts=sorted(set([i/800 for i in range(801)]+[k+(l-k)*i/8 for k,l in zip(knots,knots[1:]) for i in range(9)]))
        predicted=_basis(full,degree,ts,np)@coeff
        actual=np.array([[*tuple(a.value(t)),*tuple(b.value(t))] for t in ts])
        if np.linalg.norm((predicted-actual).reshape(-1,2,3),axis=2).max()<=FIT_TOL:
            return knots,mult,np.array(nodes),coeff[:,:3],coeff[:,3:]
    raise ValueError("Rail loft could not fit a profile or rail within 0.000005 mm.")


def guided_loft(profiles,rails,max_degree=5):
    """Match both sections and both rails with a single Coons tensor patch.

    The longitudinal interpolation is constrained by the two rail curves.
    All curves are checked independently; no unconstrained loft fallback.
    """
    import numpy as np
    if len(profiles)!=2 or len(rails)!=2:raise ValueError("Rail loft needs exactly two profiles and two rails.")
    p0,p1,r0,r1=_orient(profiles,rails)
    degree=min(3,int(max_degree))
    ku,mu,us,pa,pb=_fit_pair(p0,p1,degree,np)
    kv,mv,vs,ra,rb=_fit_pair(r0,r1,degree,np)
    # Coons blending in coefficient space: Greville abscissae are the
    # exact control coefficients of the linear functions u and v.
    u=us[:,None,None];v=vs[None,:,None]
    A,B,C,D=map(lambda p:np.array(tuple(p)),(p0.start,p0.end,p1.start,p1.end))
    bilinear=(1-u)*(1-v)*A+u*(1-v)*B+(1-u)*v*C+u*v*D
    coeff=(1-v)*pa[:,None,:]+v*pb[:,None,:]+(1-u)*ra[None,:,:]+u*rb[None,:,:]-bilinear
    poles=[[App.Vector(*map(float,q)) for q in row] for row in coeff]
    surf=Part.BSplineSurface()
    surf.buildFromPolesMultsKnots(poles,mu,mv,ku,kv,False,False,degree,degree)
    ts=np.linspace(0,1,801)
    err=max(max((surf.value(t,0)-p0.value(t)).Length,(surf.value(t,1)-p1.value(t)).Length,
                (surf.value(0,t)-r0.value(t)).Length,(surf.value(1,t)-r1.value(t)).Length) for t in ts)
    if err>VERIFY_TOL:raise ValueError("Rail loft boundary fit exceeded 0.00001 mm.")
    for u in np.linspace(.001,.999,25):
        for v in np.linspace(.001,.999,25):
            du=surf.getDN(u,v,1,0);dv=surf.getDN(u,v,0,1)
            if du.Length<1e-8 or dv.Length<1e-8 or unit(du).cross(unit(dv)).Length<1e-6:
                raise ValueError("Rail loft is folded or has a degenerate parameterization.")
    face=Part.Face(surf)
    if not face.isValid() or face.getTolerance(1)>VERIFY_TOL:
        raise ValueError("Rail loft did not produce a valid face.")
    sources=[e for w in list(profiles)+list(rails) for e in w.Edges]
    if any(distance(p,face)>VERIFY_TOL for e in sources for p in e.discretize(65)):
        raise ValueError("Rail loft does not follow all four source curves within 0.00001 mm.")
    if any(min(distance(p,e) for e in sources)>VERIFY_TOL for b in face.OuterWire.Edges for p in b.discretize(65)):
        raise ValueError("Rail loft has a boundary outside the selected curves.")
    face.check(True)
    return face

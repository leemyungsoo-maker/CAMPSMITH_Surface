# SPDX-License-Identifier: LGPL-2.1-or-later
"""Common-parameter C1 skin for tangent closed line/arc profiles.

The compatible Hermite curves approximate their sources within a checked
absolute tolerance. Ruled sections use exact translations of these curves.
"""
import bisect
import math
import FreeCAD as App
import Part
from .end_conditions import unit

V=App.Vector
FIT_TOL=0.00005  # mm


class Contour:
    def __init__(self,wire):
        self.wire=wire
        self.edges=list(wire.OrderedEdges)
        self.length=wire.Length
        self.ends=[0.]
        for e in self.edges:self.ends.append(self.ends[-1]+e.Length/self.length)
        self.ends[-1]=1.
        self.phase=0.;self.sign=1
        for i,e in enumerate(self.edges):
            a,ta=self._edge(i,1.)
            b,tb=self._edge((i+1)%len(self.edges),0.)
            if (a-b).Length>1e-6 or unit(ta).dot(unit(tb))<1-1e-9:
                raise ValueError("Common-parameter skin requires tangent-connected contour edges.")

    def _parameter(self,i,fraction):
        e=self.edges[i]
        reverse=e.Orientation=="Reversed"
        d=e.Length*(1-fraction if reverse else fraction)
        return e.FirstParameter if d<=1e-10 else e.LastParameter if d>=e.Length-1e-10 else e.getParameterByLength(d,1e-9)

    def _edge(self,i,fraction):
        e=self.edges[i]
        u=self._parameter(i,fraction)
        return e.valueAt(u),unit(e.tangentAt(u))*self.length*(-1 if e.Orientation=="Reversed" else 1)

    def evaluate(self,t):
        t=(self.phase+self.sign*t)%1.
        i=min(len(self.edges)-1,bisect.bisect_right(self.ends,t)-1)
        f=(t-self.ends[i])/(self.ends[i+1]-self.ends[i])
        p,v=self._edge(i,max(0.,min(1.,f)))
        return p,v*self.sign

    def acceleration(self,t,side):
        # Pick the containing edge from the interior of the current piece.
        st=(self.phase+self.sign*side)%1.
        i=min(len(self.edges)-1,bisect.bisect_right(self.ends,st)-1)
        curve=self.edges[i].Curve
        p,_=self.evaluate(t)
        if isinstance(curve,Part.Circle):
            return (curve.Center-p)*(self.length/curve.Radius)**2
        if isinstance(curve,Part.Line):return V()
        # Arc-length second derivative of a general spline (orientation
        # independent). At a profile join choose the current interval's
        # one-sided derivative rather than the adjacent edge.
        tt=(self.phase+self.sign*t)%1.
        if tt<self.ends[i]-1e-8:tt+=1.
        if tt>self.ends[i+1]+1e-8:tt-=1.
        fraction=max(0.,min(1.,(tt-self.ends[i])/(self.ends[i+1]-self.ends[i])))
        e=self.edges[i];u=self._parameter(i,fraction)
        d1=e.derivative1At(u);d2=e.derivative2At(u)
        norm2=d1.dot(d1)
        if norm2<1e-20:raise ValueError("A source curve has a singular derivative.")
        return (d2-d1*(d1.dot(d2)/norm2))*(self.length*self.length/norm2)

    def breaks(self):
        return [(self.sign*(t-self.phase))%1. for t in self.ends[:-1]] if len(self.edges)>1 else []


def _align(a,b):
    # Match centered perimeter samples, independent of sketch seam and winding.
    pts=[a.evaluate(i/32)[0]-a.wire.CenterOfMass for i in range(32)]
    def cost(phase,sign):
        b.phase=phase;b.sign=sign
        return sum((p-(b.evaluate(i/32)[0]-b.wire.CenterOfMass)).Length**2 for i,p in enumerate(pts))
    _,phase,sign=min((cost(i/48,s),i/48,s) for s in (1,-1) for i in range(48))
    step=1/48
    for _ in range(6):
        _,phase=min((cost(phase+step*j/4,sign),phase+step*j/4) for j in range(-4,5))
        step/=4
    b.phase=phase%1.;b.sign=sign


def _fit(contours):
    # Union of source edge breakpoints, then locally refine each interval.
    breaks=sorted([0.,1.]+[t for c in contours for t in c.breaks()])
    ts=[0.]
    for t in breaks[1:]:
        if t-ts[-1]>1e-9:ts.append(t)
    if ts[-1]<1.-1e-9:ts.append(1.)
    else:ts[-1]=1.
    joins=list(ts)
    def poles(c,a,b):
        p,t=c.evaluate(a);q,w=c.evaluate(b);h=b-a
        aa=c.acceleration(a,(a+b)/2);bb=c.acceleration(b,(a+b)/2)
        return [p,p+t*(h/5),p+t*(2*h/5)+aa*(h*h/20),
                q-w*(2*h/5)+bb*(h*h/20),q-w*(h/5),q]
    def point(ps,t):
        v=1-t
        return sum((p*(math.comb(5,i)*v**(5-i)*t**i) for i,p in enumerate(ps)),V())
    def split(a,b,depth=0):
        for c in contours:
            ps=poles(c,a,b)
            if any((point(ps,f)-c.evaluate(a+(b-a)*f)[0]).Length>FIT_TOL*.7 for f in (.125,.25,.5,.75,.875)):
                if depth>=10:raise ValueError("Could not match the closed profile within 0.00005 mm.")
                m=(a+b)/2
                return split(a,m,depth+1)+split(m,b,depth+1)
        return [b]
    ts=[0.]+[u for a,b in zip(ts,ts[1:]) for u in split(a,b)]
    if len(ts)>300:raise ValueError("Common-parameter skin exceeds its curve complexity limit.")
    curves=[]
    for c in contours:
        ps=[c.evaluate(0)[0]]
        for a,b in zip(ts,ts[1:]):ps.extend(poles(c,a,b)[1:])
        curve=Part.BSplineCurve()
        curve.buildFromPolesMultsKnots(ps,[6]+[5]*(len(ts)-2)+[6],ts,False,5)
        # Exact C1 at source edge joins, C2 at all other Hermite knots. Both retain the
        # same knot vector and are suitable for a tensor-product surface.
        for i in range(2,len(ts)):
            mult=4 if any(abs(ts[i-1]-j)<1e-9 for j in joins) else 3
            if not curve.removeKnot(i,mult,1e-8):raise ValueError("Could not construct smooth profile basis.")
        for a,b in zip(ts,ts[1:]):
            for j in range(9):
                t=a+(b-a)*j/8
                if (curve.value(t)-c.evaluate(t)[0]).Length>FIT_TOL:
                    raise ValueError("Profile fitting error exceeds 0.00005 mm.")
        curves.append(curve)
    return curves,joins


def eligible(wires,modes,g1):
    if not g1 or list(modes)!=["Ruled","Smooth","Ruled"] or len(wires)!=4:
        return False
    if len(wires[1].Edges)==len(wires[2].Edges):return False
    if not all(w.isClosed() and all(isinstance(e.Curve,(Part.Line,Part.Circle)) for e in w.Edges) for w in wires):
        return False
    planes=[w.findPlane() for w in wires]
    if any(p is None for p in planes):return False
    n=unit(planes[0].Axis)
    if any(abs(unit(p.Axis).dot(n))<1-1e-9 for p in planes):return False
    # Restrict to normal translated outer spans. Other shapes retain the
    # original implementation.
    for a,b in ((wires[0],wires[1]),(wires[2],wires[3])):
        v=b.CenterOfMass-a.CenterOfMass
        if v.Length<1e-6 or abs(unit(v).dot(n))<1-1e-9:return False
    try:
        Contour(wires[1]);Contour(wires[2])
    except ValueError:return False
    return True


def common_skin(wires,max_degree):
    from .segments import translated_vector
    if max_degree<5:raise ValueError("Smooth common-parameter skin requires maximum degree ≥ 5.")
    a,b,c,d=wires
    va=translated_vector(b,a,1e-4)
    vd=translated_vector(c,d,1e-4)
    ca,cb=Contour(b),Contour(c);_align(ca,cb)
    (p,q),joins=_fit([ca,cb])
    span=(c.CenterOfMass-b.CenterOfMass).Length
    def face(rows,degree):
        s=Part.BSplineSurface()
        s.buildFromPolesMultsKnots(rows,p.getMultiplicities(),[degree+1,degree+1],
                                  p.getKnots(),[0.,1.],False,False,p.Degree,degree)
        f=s.toShape()
        if not f.isValid():raise ValueError("Invalid common-parameter surface.")
        # The clamped seam has identical endpoint derivatives. Check normals
        # on both sides as well, including the interior of the smooth span.
        u0,u1,v0,v1=f.ParameterRange
        for i in range(17):
            v=v0+(v1-v0)*i/16
            if abs(unit(f.normalAt(u0,v)).dot(unit(f.normalAt(u1,v))))<math.cos(math.radians(.05)):
                raise ValueError("Longitudinal seam does not meet G1.")
        parts=[]
        for a0,a1 in zip(joins,joins[1:]):
            piece=s.copy();piece.segment(a0,a1,0.,1.)
            f=piece.toShape()
            if not f.isValid():raise ValueError("Invalid smooth patch.")
            parts.append(f)
        return parts
    top=face([[x+va,x] for x in p.getPoles()],1)
    mid=face([[x,x-unit(va)*(span/3),y-unit(vd)*(span/3),y] for x,y in zip(p.getPoles(),q.getPoles())],3)
    bot=face([[y,y+vd] for y in q.getPoles()],1)
    # All faces follow the same contour and longitudinal direction. Orient
    # consistently outward using a radial test on the outer ruled faces.
    u0,u1,v0,v1=top[0].ParameterRange;u=(u0+u1)/2;v=(v0+v1)/2
    pt=top[0].valueAt(u,v);center=(a.CenterOfMass+b.CenterOfMass)*.5
    faces=top+mid+bot
    if top[0].normalAt(u,v).dot(pt-center)<0:
        for f in faces:f.reverse()
    shell=Part.makeShell(faces)
    if not shell.isValid() or len(shell.Faces)!=len(faces) or len(shell.Shells)!=1 or shell.isClosed():
        raise ValueError("Common-parameter skin did not make one valid open shell.")
    # Match original profile positions and horizontal tangent planes.
    def check(f,g,vertical):
        u0,u1,v0,v1=f.ParameterRange;x0,x1,y0,y1=g.ParameterRange
        for i in range(17):
            t=i/16
            p1=(u1,v0+(v1-v0)*t) if vertical else (u0+(u1-u0)*t,v1)
            p2=(x0,y0+(y1-y0)*t) if vertical else (x0+(x1-x0)*t,y0)
            if (f.valueAt(*p1)-g.valueAt(*p2)).Length>1e-6 or abs(unit(f.normalAt(*p1)).dot(unit(g.normalAt(*p2))))<math.cos(math.radians(.05)):
                raise ValueError("Common-parameter seam failed the G1 check.")
    for group in (top,mid,bot):
        for f,g in zip(group,group[1:]+group[:1]):check(f,g,True)
    for first,second in ((top,mid),(mid,bot)):
        for f,g in zip(first,second):check(f,g,False)
    return shell

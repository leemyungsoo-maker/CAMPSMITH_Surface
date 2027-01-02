# SPDX-License-Identifier: LGPL-2.1-or-later
"""Length-preserving planar curve mapping to cylinders and normal extrusions.

The planar coordinates are intrinsic arc length and extrusion height, not
raw UV coordinates or a projection. For general normal extrusions the
inverse arc-length map is fitted and checked numerically. Double-curved
surfaces are explicitly rejected rather than silently distorting artwork.
"""
import math
import FreeCAD as App
import Part
from .loft import _world_shape,normalize_refs
from .trim_project import _curve_edges,_compound

V=App.Vector
V2=App.Base.Vector2d
TOL=0.001  # mm, maximum sampled mapping and individual edge-length error


def target_face(ref):
    if not ref or not ref[0]:raise ValueError("Select one target face.")
    obj,names=ref
    names=[n for n in names if n]
    if len(names)>1:raise ValueError("Select one target face.")
    shape=_world_shape(obj,names[0] if names else "")
    if len(shape.Faces)!=1:raise ValueError("Select one cylindrical or extruded face.")
    return shape.Faces[0]


class Developable:
    def __init__(self,face):
        self.face=face;self.s=face.Surface
        self.u0,self.u1,self.v0,self.v1=face.ParameterRange
        if not all(map(math.isfinite,face.ParameterRange)):
            raise ValueError("Wrap requires a finite trimmed target face.")
        s=self.s
        self.period=s.UPeriod() if s.isUPeriodic() else 0.
        self.periodic=bool(self.period and abs((self.u1-self.u0)-self.period)<1e-6)
        self.radius=None
        if isinstance(s,Part.Cylinder):
            self.radius=s.Radius
            self.length=self.radius*(self.u1-self.u0)
        elif isinstance(s,Part.SurfaceOfExtrusion):
            # Restrict this first release to straight extrusions normal to
            # the profile plane (including elliptic and spline profiles).
            self.base=s.vIso(self.v0)
            self.edge=self.base.toShape(self.u0,self.u1)
            direction=s.Direction
            for i in range(33):
                u=self.u0+(self.u1-self.u0)*i/32
                tu,tv=s.tangent(u,(self.v0+self.v1)/2)
                if abs(tu.dot(direction))>1e-7:
                    raise ValueError("Exact Wrap requires a straight extrusion perpendicular to the profile plane.")
            self.length=self.edge.Length
        else:
            raise ValueError("Exact Wrap supports cylinders and normal straight extrusions. Freeform/Boundary Surface approximation is not available yet.")
        if self.length<1e-7:raise ValueError("Target face is degenerate.")

    def length_at(self,u):
        if self.radius is not None:return (u-self.u0)*self.radius
        if abs(u-self.u0)<1e-12:return 0.
        if abs(u-self.u1)<1e-12:return self.length
        return self.base.toShape(self.u0,u).Length

    def u_at(self,x):
        turns=0
        if self.periodic:
            turns=math.floor(x/self.length);x-=turns*self.length
        elif x < -1e-7 or x > self.length+1e-7:
            raise ValueError("Artwork extends beyond the target face in the wrap direction.")
        x=max(0.,min(self.length,x))
        return ((self.u0+x/self.radius) if self.radius is not None
                else self.edge.getParameterByLength(x,1e-9))+turns*self.period

    def anchor(self,uv=None):
        if uv is None:return (self.u0+self.u1)/2,(self.v0+self.v1)/2
        u,v=map(float,uv)
        if self.periodic:u=self.u0+(u-self.u0)%self.period
        if not self.u0-1e-7<=u<=self.u1+1e-7 or not self.v0-1e-7<=v<=self.v1+1e-7:
            raise ValueError("Anchor is outside the target face.")
        if not self.face.isInside(self.s.value(u,v),1e-6,True):
            raise ValueError("Anchor is outside the trimmed target face.")
        return u,v

    def contains(self,u,v):
        if self.periodic:u=self.u0+(u-self.u0)%self.period
        if not self.u0-1e-7<=u<=self.u1+1e-7 or not self.v0-1e-7<=v<=self.v1+1e-7:return False
        p=self.s.value(u,v)
        return self.face.isInside(p,1e-6,True)


def planar_coordinates(curves,edges,rotation,flip):
    """Use the first sketch's XY axes and center the planar artwork."""
    obj=curves[0][0]
    if hasattr(obj,"getGlobalPlacement"):
        placement=obj.getGlobalPlacement()
    else:placement=App.Placement()
    origin=placement.Base;rot=placement.Rotation
    samples=[e.valueAt(e.FirstParameter+(e.LastParameter-e.FirstParameter)*i/32)
             for e in edges for i in range(33)]
    def axes(r):return r.multVec(V(1,0,0)),r.multVec(V(0,1,0)),r.multVec(V(0,0,1))
    x,y,n=axes(rot)
    if max(abs((p-origin).dot(n)) for p in samples)>1e-6:
        plane=Part.Compound(edges).findPlane()
        if plane is None:raise ValueError("All selected artwork curves must lie in one plane.")
        origin=plane.Position;x,y,n=axes(plane.Rotation)
        if max(abs((p-origin).dot(n)) for p in samples)>1e-6:
            raise ValueError("All selected artwork curves must lie in one plane.")
    xs=[(p-origin).dot(x) for p in samples];ys=[(p-origin).dot(y) for p in samples]
    cx=(min(xs)+max(xs))/2;cy=(min(ys)+max(ys))/2
    a=math.radians(rotation);c=math.cos(a);s=math.sin(a)
    def xy(p):
        xx=(p-origin).dot(x)-cx;yy=(p-origin).dot(y)-cy
        if flip:xx=-xx
        return c*xx-s*yy,s*xx+c*yy
    return xy


def _exact_pcurve(edge,uv):
    # NURBS control point mapping is affine for a cylinder, including
    # rational circles and exact spline artwork.
    e=edge.toNurbs().Edges[0];c=e.Curve.copy()
    if (abs(c.FirstParameter-e.FirstParameter)>1e-10 or
            abs(c.LastParameter-e.LastParameter)>1e-10):
        c.segment(e.FirstParameter,e.LastParameter)
    pc=Part.Geom2d.BSplineCurve2d()
    pc.buildFromPolesMultsKnots([V2(*uv(p)) for p in c.getPoles()],
                c.getMultiplicities(),c.getKnots(),c.isPeriodic(),c.Degree,c.getWeights())
    return pc


def _fit_pcurve(edge,uv,dev):
    # A non-affine arc-length inverse is interpolated in UV. Verify against
    # the true intrinsic map at intermediate parameters, not just fit nodes.
    for count in (17,33,65,129,257):
        a,b=edge.FirstParameter,edge.LastParameter
        params=[i/(count-1) for i in range(count)]
        pts=[V2(*uv(edge.valueAt(a+(b-a)*t))) for t in params]
        pc=Part.Geom2d.BSplineCurve2d()
        pc.interpolate(Points=pts,Parameters=params,Tolerance=1e-10)
        errors=[]
        for i in range(2*(count-1)+1):
            t=i/(2*(count-1));u,v=uv(edge.valueAt(a+(b-a)*t));q=pc.value(t)
            errors.append((dev.s.value(u,v)-dev.s.value(q.x,q.y)).Length)
        if max(errors)<=TOL/4:return pc
    raise ValueError("Arc-length wrap could not be fitted within 0.001 mm.")


def build_wrap(curves,target,offset_x=0.,offset_y=0.,rotation=0.,flip=False,anchor=None):
    edges=_curve_edges(curves);dev=Developable(target_face(target))
    xy=planar_coordinates(curves,edges,rotation,flip)
    au,av=dev.anchor(anchor)
    ax=dev.length_at(au)+float(offset_x);ay=av+float(offset_y)
    samples=[xy(e.valueAt(e.FirstParameter+(e.LastParameter-e.FirstParameter)*i/64))[0] for e in edges for i in range(65)]
    if dev.periodic and max(samples)-min(samples)>dev.length+1e-6:
        raise ValueError("Artwork is wider than one wrap around the target.")
    # Keep the affine cylinder map unwrapped; pcurves may cross periodic seams.
    def uv(p):
        x,y=xy(p)
        if dev.radius is not None:u=dev.u0+(ax+x)/dev.radius
        else:u=dev.u_at(ax+x)
        return u,ay+y
    out=[];max_error=0.
    for original in edges:
        # Split closed curves at a second station. Besides avoiding duplicate
        # interpolation endpoints this makes periodic pcurve area integration
        # reliable when Trim Surface divides the target using the logo.
        parts=[original]
        if original.isClosed():
            a,b=original.FirstParameter,original.LastParameter;m=(a+b)/2
            parts=[original.Curve.toShape(a,m),original.Curve.toShape(m,b)]
        total=0.;mapped_parts=[]
        for edge in parts:
            # Source-domain checks before mapping prevent silent clipping.
            for i in range(97):
                u,v=uv(edge.valueAt(edge.FirstParameter+(edge.LastParameter-edge.FirstParameter)*i/96))
                if not dev.contains(u,v):raise ValueError("Artwork extends outside the trimmed target face.")
            pc=_exact_pcurve(edge,uv) if dev.radius is not None else _fit_pcurve(edge,uv,dev)
            q=pc.toShape(dev.s)
            if q.isNull() or not q.isValid() or q.Length<1e-7:raise ValueError("Wrap did not produce a valid curve.")
            # Verify the resulting 3D curve actually lies on the selected
            # trimmed face, including the periodic seam and holes.
            for i in range(97):
                p=q.valueAt(q.FirstParameter+(q.LastParameter-q.FirstParameter)*i/96)
                if Part.Vertex(p).distToShape(dev.face)[0]>TOL:
                    raise ValueError("Wrapped curve leaves the selected face.")
            total+=q.Length;mapped_parts.append(q)
        if len(mapped_parts)>1:
            wire=Part.Wire(mapped_parts)
            if not wire.isValid() or not wire.isClosed():raise ValueError("Wrapped closed curve could not be joined.")
            out.append(wire)
        else:out.extend(mapped_parts)
        error=abs(total-original.Length);max_error=max(max_error,error)
        if error>TOL:raise ValueError("Wrapped curve length differs by more than 0.001 mm.")
    result=_compound(out)
    if not result.isValid():raise ValueError("Wrapped artwork is invalid.")
    return result,max_error


class WrapFeature:
    def __init__(self,obj):
        g="Wrap"
        obj.addProperty("App::PropertyLinkSubListGlobal","Curves",g)
        obj.addProperty("App::PropertyLinkSubGlobal","Target",g)
        for n in ("HorizontalOffset","VerticalOffset"):obj.addProperty("App::PropertyDistance",n,g)
        obj.addProperty("App::PropertyAngle","Rotation",g)
        obj.addProperty("App::PropertyBool","Flip",g)
        obj.addProperty("App::PropertyBool","UseAnchor",g)
        for n in ("AnchorU","AnchorV"):obj.addProperty("App::PropertyFloat",n,g)
        obj.addProperty("App::PropertyLength","LengthError",g);obj.setEditorMode("LengthError",1)
        obj.addProperty("App::PropertyString","StatusMessage",g);obj.setEditorMode("StatusMessage",1)
        obj.Proxy=self

    def execute(self,obj):
        try:
            result,error=build_wrap(obj.Curves,obj.Target,obj.HorizontalOffset.Value,obj.VerticalOffset.Value,
                obj.Rotation.Value,obj.Flip,(obj.AnchorU,obj.AnchorV) if obj.UseAnchor else None)
            obj.Shape=result;obj.LengthError=error;obj.StatusMessage="OK"
        except Exception as exc:
            obj.Shape=Part.Shape();obj.LengthError=0.;obj.StatusMessage=str(exc)

    def dumps(self):return None
    def loads(self,state):pass


def create_wrap(doc,curves=(),target=None):
    obj=doc.addObject("Part::FeaturePython","CampsmithWrap");obj.Label="Wrap Curve"
    WrapFeature(obj);obj.Curves=normalize_refs(curves)
    if target:obj.Target=target
    return obj

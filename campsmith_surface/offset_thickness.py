# SPDX-License-Identifier: LGPL-2.1-or-later
"""Independent surface offsets and wall solids; no Part Design Body required."""
import math
import FreeCAD as App
import Part
from .loft import _world_shape
from .patch import free_edge_indices,make_patch
from .stitch import stitch_shapes
from .end_conditions import unit,distance

V=App.Vector
JOINS=("Intersection","Round")
DIRECTIONS=("Positive normal","Negative normal","Symmetric")
DEFAULT_TOLERANCE=1e-4


def _params(amount,tolerance):
    if not math.isfinite(amount) or amount<=1e-7:
        raise ValueError("Enter a positive distance.")
    if not math.isfinite(tolerance) or not 1e-7<=tolerance<=.01:
        raise ValueError("Tolerance must be 0.0000001–0.01 mm.")


def _faces(source,names):
    if not names or not any(names):return list(source.Faces)
    found=[]
    for n in names:
        if not n.startswith("Face") or not n[4:].isdigit():raise ValueError("Select faces only.")
        i=int(n[4:])-1
        if not 0<=i<len(source.Faces):raise ValueError("A selected face no longer exists.")
        if i not in found:found.append(i)
    return [source.Faces[i] for i in found]


def _skin(faces):
    if not faces:raise ValueError("Select a surface or faces.")
    if len(faces)==1:return faces[0].copy()
    s=Part.makeShell([f.copy() for f in faces])
    if not s.isValid() or len(s.Shells)!=1 or len(s.Faces)!=len(faces):
        raise ValueError("Select one connected, valid surface shell. Stitch loose surfaces first.")
    # Validate edge-connectedness; a compound of disconnected faces is not a skin.
    from .stitch import _inspect_shell
    _inspect_shell(s,len(faces))
    return s


def _valid(shape,solid):
    if shape.isNull() or not shape.Faces or not shape.isValid():
        raise ValueError("Invalid or empty result.")
    if solid:
        if len(shape.Solids)!=1 or shape.Volume<=0:
            raise ValueError("Thickness must create one positive-volume solid.")
        shape=shape.Solids[0] if shape.ShapeType!="Solid" else shape
    else:
        if shape.Solids or (len(shape.Faces)>1 and len(shape.Shells)!=1):
            raise ValueError("Offset must create one connected surface without a solid.")
        if shape.ShapeType=="Compound":
            shape=shape.Shells[0] if shape.Shells else shape.Faces[0]
    # isValid alone allows some offset defects. Refuse detailed BOP failures.
    try:shape.check(True)
    except Exception as exc:raise ValueError("Detailed geometry check failed: "+str(exc)) from exc
    return shape


def _finish(shape,solid,refine):
    if refine:
        try:
            clean=shape.removeSplitter()
            if not clean.isNull():
                before=shape.Volume if solid else shape.Area
                after=clean.Volume if solid else clean.Area
                if abs(before-after)<=max(1e-5,abs(before)*1e-7):
                    return _valid(clean,solid)
        except Exception:pass
    return _valid(shape,solid)


def _cylinder(face):
    """Recognize a complete, untrimmed analytic cylinder, not a partial patch."""
    if not isinstance(face.Surface,Part.Cylinder):return None
    c=face.Surface;umin,umax,vmin,vmax=face.ParameterRange
    if abs(umax-umin-2*math.pi)>1e-7 or vmax-vmin<=1e-7:return None
    if abs(face.Area-2*math.pi*c.Radius*(vmax-vmin))>max(1e-6,face.Area*1e-8):return None
    free=[face.Edges[i] for i in free_edge_indices(face)]
    if len(free)!=2 or any(not e.isClosed() or not isinstance(e.Curve,Part.Circle) for e in free):return None
    axis=unit(c.Axis);p=(free[0].Curve.Center+free[1].Curve.Center)/2
    height=vmax-vmin;base=p-axis*(height/2)
    u,v=(umin+umax)/2,(vmin+vmax)/2
    q=face.valueAt(u,v);radial=q-(base+axis*(q-base).dot(axis))
    sign=1 if face.normalAt(u,v).dot(radial)>0 else -1
    return base,axis,float(c.Radius),height,sign


def _analytic(skin,lo,hi,solid):
    """Exact planar and complete cylindrical constructions before numeric offset."""
    if len(skin.Faces)!=1:return None
    f=skin.Faces[0]
    if isinstance(f.Surface,Part.Plane):
        u1,u2,v1,v2=f.ParameterRange;normal=unit(f.normalAt((u1+u2)/2,(v1+v2)/2))
        if not solid:
            r=f.copy();r.translate(normal*hi);return r,"Exact plane translation"
        r=f.copy();r.translate(normal*lo);return r.extrude(normal*(hi-lo)),"Exact planar extrusion"
    c=_cylinder(f)
    if c is None:return None
    base,axis,radius,height,sign=c
    a,b=radius+sign*lo,radius+sign*hi
    if min(a,b)<=1e-7:raise ValueError("Offset exceeds cylindrical radius.")
    if not solid:
        r=next(face for face in Part.makeCylinder(b,height,base,axis).Faces if isinstance(face.Surface,Part.Cylinder))
        if sign<0:r.reverse()
        return r,"Exact cylindrical offset"
    low,high=sorted((a,b))
    r=Part.makeCylinder(high,height,base,axis).cut(Part.makeCylinder(low,height,base,axis))
    return r,"Exact cylindrical wall"


def _closed_solid(skin):
    shell=skin.Shells[0] if skin.Shells else Part.makeShell([skin])
    if not shell.isClosed():raise ValueError("Not a closed shell.")
    solid=Part.makeSolid(shell)
    if solid.Volume<0:solid.reverse()
    if not solid.isValid() or solid.Volume<=0:raise ValueError("Closed shell does not bound a valid solid.")
    return solid


def _orientation_in_solid(skin,solid):
    # Sewing can flip the normal of the input shell to make an outward solid.
    # Preserve the command's source-normal convention even on that path.
    signs=[]
    for f in skin.Faces:
        matches=[g for g in solid.Faces if abs(g.Area-f.Area)<=max(1e-6,f.Area*1e-7)
                 and (g.CenterOfMass-f.CenterOfMass).Length<=1e-5]
        if len(matches)!=1:raise ValueError("Could not match source normal after sewing.")
        g=matches[0];u,U,v,V=f.ParameterRange;u=(u+U)/2;v=(v+V)/2
        p=f.valueAt(u,v);a,b=g.Surface.parameter(p)
        dot=f.normalAt(u,v).dot(g.normalAt(a,b))
        if abs(dot)<.99:raise ValueError("Could not verify source normal after sewing.")
        signs.append(1 if dot>0 else -1)
    if len(set(signs))!=1:raise ValueError("Inconsistent source shell normals.")
    return signs[0]


def _cap_hollow(skin,offset,tolerance):
    loops=Part.sortEdges([skin.Edges[i] for i in free_edge_indices(skin)])
    if not loops or any(not Part.Wire(g).isClosed() for g in loops):
        raise ValueError("Open boundaries cannot be capped for fallback.")
    caps=[make_patch(g) for g in loops]
    solid,free,_=stitch_shapes([skin]+caps,tolerance)
    if free or len(solid.Solids)!=1:raise ValueError("Temporary caps did not produce a solid.")
    ends=[]
    for c in caps:
        matches=[f for f in solid.Faces if abs(f.Area-c.Area)<=max(1e-6,c.Area*1e-7)
                 and (f.CenterOfMass-c.CenterOfMass).Length<=1e-5]
        if len(matches)!=1:raise ValueError("Could not identify a temporary opening cap.")
        ends.append(matches[0])
    return solid.makeThickness(ends,offset*_orientation_in_solid(skin,solid),tolerance)


def _attempts(candidates,solid,refine):
    errors=[]
    for method,fn in candidates:
        try:
            result=_finish(fn(),solid,refine)
            return result,method
        except Exception as exc:errors.append(method+": "+str(exc))
    raise ValueError("\n".join(errors))


def _source(source):
    if source.isNull() or not source.Faces or not source.isValid():
        raise ValueError("Source is empty or invalid. Check the source geometry first.")
    if len(source.Solids)>1:raise ValueError("Select one solid or one connected surface.")
    return source


def make_offset(source,names=(),amount=1.,reverse=False,tolerance=DEFAULT_TOLERANCE,join=JOINS[0],refine=True):
    _params(amount,tolerance);_source(source)
    if join not in JOINS:raise ValueError("Unknown corner mode.")
    skin=_skin(_faces(source,names));signed=-amount if reverse else amount
    analytic=_analytic(skin,0.,signed,False)
    if analytic is not None:
        result,method=analytic;return _finish(result,False,refine),method
    return _attempts([("Normal surface offset",lambda:skin.makeOffsetShape(signed,tolerance,join=2 if join=="Intersection" else 0,fill=False))],False,refine)


def make_thickness(source,names=(),amount=2.,direction=DIRECTIONS[1],tolerance=DEFAULT_TOLERANCE,join=JOINS[0],refine=True):
    _params(amount,tolerance);_source(source)
    if direction not in DIRECTIONS or join not in JOINS:raise ValueError("Unknown wall options.")
    lo,hi={"Positive normal":(0.,amount),"Negative normal":(-amount,0.),"Symmetric":(-amount/2,amount/2)}[direction]
    if source.Solids:
        solid=source.Solids[0]
        if len(source.Faces)!=len(solid.Faces):raise ValueError("Select one solid, not a mixed compound.")
        if direction=="Symmetric":raise ValueError("Symmetric wall is available on surfaces only.")
        if not any(names):raise ValueError("Select the faces of the solid to remove as openings.")
        selected=_faces(source,names)
        if len(selected)>=len(solid.Faces):raise ValueError("At least one wall face must remain.")
        walls=[f for f in solid.Faces if not any(f.isSame(g) for g in selected)]
        signed=lo if lo else hi
        # Two end openings on a cylinder need no approximate offset or hollowing.
        if len(walls)==1:
            analytic=_analytic(walls[0],lo,hi,True)
            if analytic is not None and _cylinder(walls[0]):
                r,m=analytic;return _finish(r,True,refine),m
        openings=[f for f in solid.Faces if any(f.isSame(g) for g in selected)]
        if len(openings)!=len(selected):raise ValueError("Cannot resolve opening faces on the solid.")
        return _attempts([("Hollow selected solid (native corners)",lambda:solid.makeThickness(openings,signed,tolerance))],True,refine)
    skin=_skin(_faces(source,names))
    analytic=_analytic(skin,lo,hi,True)
    if analytic is not None:
        result,method=analytic;return _finish(result,True,refine),method
    j=2 if join=="Intersection" else 0
    if skin.isClosed():
        # A closed surface becomes the nominal solid; subtract the inner volume.
        base=_closed_solid(skin)
        sign=_orientation_in_solid(skin,base)
        low,high=sorted((sign*lo,sign*hi))
        def closed_wall():
            outer=base if high==0 else base.makeOffsetShape(high,tolerance,join=j,fill=False)
            inner=base if low==0 else base.makeOffsetShape(low,tolerance,join=j,fill=False)
            if len(outer.Solids)!=1 or len(inner.Solids)!=1:raise ValueError("Closed offset did not create one solid.")
            return outer.cut(inner)
        return _attempts([("Closed surface wall",closed_wall)],True,refine)
    if direction=="Symmetric":
        def centered():
            # Offset to the negative half first, then generate the complete wall
            # in the same oriented normal direction. Do not silently use one side.
            near=skin.makeOffsetShape(lo,tolerance,join=j,fill=False)
            near=_valid(near,False)
            return near.makeOffsetShape(amount,tolerance,join=j,fill=True)
        return _attempts([("Centered surface wall",centered)],True,refine)
    signed=lo if lo else hi
    return _attempts([("Direct surface wall",lambda:skin.makeOffsetShape(signed,tolerance,join=j,fill=True)),
                      ("Temporary cap and hollow (native corners)",lambda:_cap_hollow(skin,signed,tolerance))],True,refine)


class SurfaceWall:
    def __init__(self,obj,kind):
        self.kind=kind
        obj.addProperty("App::PropertyLinkSubGlobal","Source","Input","Surface, or selected solid opening faces.")
        obj.addProperty("App::PropertyLength","Distance","Parameters");obj.Distance=2. if kind=="Thickness" else 1.
        obj.addProperty("App::PropertyLength","Tolerance","Parameters");obj.Tolerance=DEFAULT_TOLERANCE
        obj.addProperty("App::PropertyEnumeration","Corners","Parameters");obj.Corners=list(JOINS)
        obj.addProperty("App::PropertyBool","Refine","Parameters");obj.Refine=True
        if kind=="Offset":
            obj.addProperty("App::PropertyBool","Reversed","Parameters")
        else:
            obj.addProperty("App::PropertyEnumeration","Direction","Parameters");obj.Direction=list(DIRECTIONS);obj.Direction=DIRECTIONS[1]
        for n,t in (("StatusMessage","App::PropertyString"),("Method","App::PropertyString"),("MaximumTolerance","App::PropertyLength")):
            obj.addProperty(t,n,"Result");obj.setEditorMode(n,1)
        obj.setEditorMode("Placement",1)  # Generated geometry follows its source in document coordinates.
        obj.Proxy=self

    def execute(self,obj):
        try:
            ref=obj.Source
            if not ref or not ref[0]:raise ValueError("Select a connected surface or solid.")
            source=_world_shape(ref[0],"");names=[n for n in ref[1] if n]
            args=(source,names,obj.Distance.Value)
            opts=dict(tolerance=obj.Tolerance.Value,join=str(obj.Corners),refine=obj.Refine)
            if self.kind=="Thickness":r,method=make_thickness(*args,direction=str(obj.Direction),**opts)
            else:r,method=make_offset(*args,reverse=obj.Reversed,**opts)
            obj.Placement=r.Placement;obj.Shape=r;obj.Method=method;obj.MaximumTolerance=r.getTolerance(1);obj.StatusMessage="OK"
        except Exception as exc:
            obj.Shape=Part.Shape();obj.Method="";obj.MaximumTolerance=0.;obj.StatusMessage=str(exc)
            raise RuntimeError("Campsmith "+self.kind+": "+str(exc)) from exc

    def dumps(self):return self.kind
    def loads(self,state):self.kind=state or "Thickness"


def create_wall(doc,kind,ref=None):
    obj=doc.addObject("Part::FeaturePython","Campsmith"+kind)
    obj.Label="Thickness" if kind=="Thickness" else "Offset Surface"
    SurfaceWall(obj,kind)
    if ref:obj.Source=ref
    return obj

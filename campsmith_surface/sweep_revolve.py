# SPDX-License-Identifier: LGPL-2.1-or-later
"""Parametric uncapped Surface Sweep and Revolve using native OCCT geometry."""
import math
import FreeCAD as App
import Part
from .loft import _world_shape, normalize_refs, profile_wire
from .end_conditions import unit, distance

V=App.Vector
ORIENTATIONS=("Minimum twist","Frenet")
TRANSITIONS=("Transformed","Right corner","Round corner")
AXES=("X","Y","Z","Selected axis")
GUIDE_MODES=("Orientation","Contact on border")


def single_wire(refs):
    if not refs:raise ValueError("Select a connected curve or wire.")
    edges=[]
    for obj,names in refs:
        if not obj:raise ValueError("A source curve was deleted.")
        edges.extend(profile_wire(obj,names).Edges)
    groups=Part.sortEdges(edges)
    if len(groups)!=1:raise ValueError("Select one connected wire.")
    wire=Part.Wire(groups[0])
    if not wire.isValid() or len(wire.Edges)!=len(edges):raise ValueError("Invalid or branched wire.")
    return wire


def checked_surface(shape):
    if shape.isNull() or not shape.Faces or shape.Solids or not shape.isValid():
        raise ValueError("Operation did not produce a valid surface or shell.")
    return shape


def make_sweep(profile,path,orientation=ORIENTATIONS[0],transition=TRANSITIONS[0],
               correction=False,guide=None,guide_mode=GUIDE_MODES[0]):
    return _make_sweep_wires(single_wire(profile),single_wire(path),orientation,transition,correction,
                             single_wire(guide) if guide else None,guide_mode)


def _make_sweep_wires(section,spine,orientation,transition,correction,rail,guide_mode):
    if section.isNull() or spine.Length<1e-7:raise ValueError("Empty section or path.")
    if orientation not in ORIENTATIONS or transition not in TRANSITIONS:raise ValueError("Invalid sweep options.")
    # The profile must be placed at the path start: do not silently translate
    # the user's sketch. For closed planar sections the path may be inside it.
    start=spine.OrderedVertexes[0].Point
    plane=section.findPlane()
    if plane is not None:
        if abs((start-plane.Position).dot(unit(plane.Axis)))>1e-4:
            raise ValueError("Place the section on the start plane of the path (reverse the path if needed).")
    elif distance(start,section)>1e-4:raise ValueError("A nonplanar section must touch the start of the path.")
    if rail and guide_mode not in GUIDE_MODES:raise ValueError("Invalid guide mode.")
    if rail and guide_mode=="Contact on border" and distance(rail.OrderedVertexes[0].Point,section)>1e-4:
        raise ValueError("A contact guide must meet the start section boundary.")
    # Parallel straight rails are a pure translation. Use an exact
    # extrusion instead of a fragile auxiliary-spine approximation.
    if rail and not correction and all(len(w.Edges)==1 and isinstance(w.Edges[0].Curve,Part.Line) for w in (spine,rail)):
        delta=spine.OrderedVertexes[-1].Point-start
        rail_delta=rail.OrderedVertexes[-1].Point-rail.OrderedVertexes[0].Point
        if (delta-rail_delta).Length<1e-7:
            return checked_surface(section.extrude(delta))
    builder=Part.BRepOffsetAPI.MakePipeShell(spine)
    builder.setFrenetMode(orientation=="Frenet")
    builder.setTransitionMode(TRANSITIONS.index(transition))
    if rail:
        builder.setAuxiliarySpine(rail,True,2 if guide_mode=="Contact on border" else 0)
    builder.add(section,False,bool(correction))
    if not builder.isReady():raise ValueError("Sweep profile and path are not ready.")
    builder.build()
    result=checked_surface(builder.shape())
    if not correction:
        for edge in section.Edges:
            for p in edge.discretize(17):
                if distance(p,result)>1e-4:raise ValueError("Sweep does not preserve the starting profile.")
    if rail and guide_mode=="Contact on border":
        for edge in rail.Edges:
            for p in edge.discretize(33):
                if distance(p,result)>1e-4:raise ValueError("Guide rail was not followed within 0.0001 mm.")
    return result


def axis_from_ref(ref):
    if not ref or not ref[0]:raise ValueError("Select a straight edge or datum axis.")
    obj,names=ref;name=next((n for n in names if n),"")
    if not name and (obj.isDerivedFrom("PartDesign::Line") or obj.TypeId=="App::Line"):
        pl=obj.getGlobalPlacement() if hasattr(obj,"getGlobalPlacement") else obj.Placement
        return pl.Base,unit(pl.Rotation.multVec(V(0,0,1)))
    wire=profile_wire(obj,[name] if name else [])
    if len(wire.Edges)!=1 or not isinstance(wire.Edges[0].Curve,Part.Line):
        raise ValueError("Select one straight edge or datum axis.")
    e=wire.Edges[0];a,b=e.valueAt(e.FirstParameter),e.valueAt(e.LastParameter)
    return a,unit(b-a)


def make_revolve(profile,axis="Z",angle=360.,reverse=False,symmetric=False,ref=None):
    limit=180. if symmetric else 360.
    if not 0.<float(angle)<=limit:raise ValueError("Angle must be greater than zero and at most {} degrees.".format(int(limit)))
    total=float(angle)*(2 if symmetric else 1)
    wire=single_wire(profile)
    if axis=="Selected axis":p,n=axis_from_ref(ref)
    else:p,n=V(),{"X":V(1,0,0),"Y":V(0,1,0),"Z":V(0,0,1)}[axis]
    if reverse:n=-n
    if symmetric:wire=wire.copy();wire.rotate(p,n,-float(angle))
    # An edge lying on the rotation axis sweeps no face; reject explicitly
    # rather than silently omitting profile edges.
    for e in wire.Edges:
        if all((q-p).cross(n).Length<1e-7 for q in e.discretize(5)):
            raise ValueError("Remove profile segments lying on the axis; only endpoints may touch it.")
    result=checked_surface(wire.revolve(p,n,total))
    if len(result.Faces)<len(wire.Edges):raise ValueError("Revolution lost profile edges.")
    return result


class SurfaceSweep:
    def __init__(self,obj):
        for name in ("Profile","Path","Guide"):
            obj.addProperty("App::PropertyLinkSubListGlobal",name,"Sweep")
        for name,values in (("Orientation",ORIENTATIONS),("Transition",TRANSITIONS),("GuideMode",GUIDE_MODES)):
            obj.addProperty("App::PropertyEnumeration",name,"Sweep");setattr(obj,name,list(values))
        obj.addProperty("App::PropertyBool","CorrectSection","Sweep")
        obj.addProperty("App::PropertyBool","ReversePath","Sweep")
        obj.addProperty("App::PropertyString","StatusMessage","Sweep");obj.setEditorMode("StatusMessage",1)
        obj.Proxy=self

    def execute(self,obj):
        try:
            path=obj.Path
            if obj.ReversePath:
                spine=single_wire(path);spine.reverse()
                # Reversing the wire must be done before adding the profile.
                obj.Shape=_sweep_reversed(obj,spine)
            else:
                obj.Shape=make_sweep(obj.Profile,path,str(obj.Orientation),str(obj.Transition),obj.CorrectSection,obj.Guide,str(obj.GuideMode))
            obj.StatusMessage="OK"
        except Exception as exc:
            obj.Shape=Part.Shape();obj.StatusMessage=str(exc)
            raise RuntimeError("Campsmith Sweep: "+str(exc)) from exc

    def dumps(self):return None
    def loads(self,state):pass


def _sweep_reversed(obj,spine):
    rail=single_wire(obj.Guide) if obj.Guide else None
    if rail:rail.reverse()
    return _make_sweep_wires(single_wire(obj.Profile),spine,str(obj.Orientation),str(obj.Transition),obj.CorrectSection,
                             rail,str(obj.GuideMode))


class SurfaceRevolve:
    def __init__(self,obj):
        obj.addProperty("App::PropertyLinkSubListGlobal","Profile","Revolve")
        obj.addProperty("App::PropertyLinkSubGlobal","AxisReference","Revolve")
        obj.addProperty("App::PropertyEnumeration","Axis","Revolve");obj.Axis=list(AXES);obj.Axis="Z"
        obj.addProperty("App::PropertyAngle","Angle","Revolve","Angle per side when symmetric; total angle otherwise.");obj.Angle=360.
        self._angle_convention(obj,False)
        for name in ("Reversed","Symmetric"):
            obj.addProperty("App::PropertyBool",name,"Revolve")
        obj.addProperty("App::PropertyString","StatusMessage","Revolve");obj.setEditorMode("StatusMessage",1);obj.Proxy=self

    @staticmethod
    def _angle_convention(obj,migrate):
        if "AngleConvention" not in obj.PropertiesList:
            if migrate and obj.Symmetric:obj.Angle=obj.Angle.Value/2.
            obj.addProperty("App::PropertyString","AngleConvention","Revolve")
            obj.AngleConvention="PerSide";obj.setEditorMode("AngleConvention",2)

    def onDocumentRestored(self,obj):
        self._angle_convention(obj,True)

    def execute(self,obj):
        try:
            obj.Shape=make_revolve(obj.Profile,str(obj.Axis),obj.Angle.Value,obj.Reversed,obj.Symmetric,obj.AxisReference)
            obj.StatusMessage="OK"
        except Exception as exc:
            obj.Shape=Part.Shape();obj.StatusMessage=str(exc)
            raise RuntimeError("Campsmith Revolve: "+str(exc)) from exc

    def dumps(self):return None
    def loads(self,state):pass


def create_sweep(doc,profile=(),path=(),guide=()):
    o=doc.addObject("Part::FeaturePython","CampsmithSweep");o.Label="Surface Sweep";SurfaceSweep(o)
    o.Profile=normalize_refs(profile);o.Path=normalize_refs(path);o.Guide=normalize_refs(guide);return o


def create_revolve(doc,profile=()):
    o=doc.addObject("Part::FeaturePython","CampsmithRevolve");o.Label="Surface Revolve";SurfaceRevolve(o)
    o.Profile=normalize_refs(profile);return o

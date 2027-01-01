# SPDX-License-Identifier: LGPL-2.1-or-later
"""Parametric independent mirror and constant-radius / full-round fillets."""
import FreeCAD as App
import Part
from .loft import _world_shape
from .end_conditions import unit

V=App.Vector
PLANES=("XY","XZ","YZ","Selected face")
FILLET_MODES=("Constant Radius","Full Round")


def is_datum_plane(obj):
    return obj is not None and (obj.TypeId in ("PartDesign::Plane","App::Plane","Part::DatumPlane","Part::DatumPlanePython"))


def plane_from_ref(ref):
    if not ref or not ref[0]:return None
    obj,names=ref;name=next((n for n in names if n),"")
    if not name and is_datum_plane(obj):
        pl=obj.getGlobalPlacement() if hasattr(obj,"getGlobalPlacement") else obj.Placement
        return (pl.Base,unit(pl.Rotation.multVec(V(0,0,1))))
    face=_world_shape(obj,name)
    if face.ShapeType!="Face" or not isinstance(face.Surface,Part.Plane):raise ValueError("Select a planar face or datum plane.")
    return (face.CenterOfMass,unit(face.Surface.Axis))


def mirror_shape(source,plane="XY",offset=0.,face=None):
    if source.isNull() or not source.Faces or not source.isValid():
        raise ValueError("Select a valid surface or solid.")
    if plane=="Selected face":
        if face is None:raise ValueError("Select a planar mirror face or datum plane.")
        if isinstance(face,tuple):base,n=face
        elif isinstance(face.Surface,Part.Plane):base,n=face.CenterOfMass,unit(face.Surface.Axis)
        else:raise ValueError("Select a planar mirror face or datum plane.")
        base=base+n*offset
    else:
        n={"XY":V(0,0,1),"XZ":V(0,1,0),"YZ":V(1,0,0)}[plane];base=n*offset
    result=source.mirror(base,n)
    if not result.isValid() or len(result.Faces)!=len(source.Faces) or len(result.Solids)!=len(source.Solids):
        raise ValueError("Mirror did not preserve the source topology.")
    return result


class SurfaceMirror:
    def __init__(self,obj):
        obj.addProperty("App::PropertyLinkGlobal","Source","Mirror")
        obj.addProperty("App::PropertyEnumeration","Plane","Mirror");obj.Plane=list(PLANES)
        obj.addProperty("App::PropertyDistance","Offset","Mirror")
        obj.addProperty("App::PropertyLinkSubGlobal","PlaneFace","Mirror")
        obj.addProperty("App::PropertyString","StatusMessage","Mirror");obj.setEditorMode("StatusMessage",1)
        obj.Proxy=self

    def execute(self,obj):
        try:
            if not obj.Source:raise ValueError("Select a source surface or solid.")
            ref=obj.PlaneFace
            face=plane_from_ref(ref) if str(obj.Plane)=="Selected face" else None
            obj.Shape=mirror_shape(_world_shape(obj.Source,""),str(obj.Plane),obj.Offset.Value,face)
            obj.StatusMessage="OK"
        except Exception as exc:
            obj.Shape=Part.Shape();obj.StatusMessage=str(exc)
            raise RuntimeError("Campsmith Mirror: "+str(exc)) from exc

    def dumps(self):return None
    def loads(self,state):pass


def create_mirror(doc,source=None):
    obj=doc.addObject("Part::FeaturePython","CampsmithMirror");obj.Label="Mirror"
    SurfaceMirror(obj);obj.Source=source
    return obj


def fillet_shape(source,names,radius):
    if not source.Faces or not source.isValid():raise ValueError("Select a valid surface or solid.")
    if radius<=0 or not names:raise ValueError("Select edges and enter a positive radius.")
    edges=[]
    for name in names:
        if not name.startswith("Edge") or not name[4:].isdigit():raise ValueError("Fillet requires edges.")
        i=int(name[4:])-1
        if not 0<=i<len(source.Edges):raise ValueError("Missing fillet edge.")
        edge=source.Edges[i]
        if len(source.ancestorsOfType(edge,Part.Face))!=2:raise ValueError("Edge fillet requires two adjoining faces.")
        if not any(edge.isSame(e) for e in edges):edges.append(edge)
    result=source.makeFillet(radius,edges)
    if result.isNull() or not result.isValid() or len(result.Solids)!=len(source.Solids):
        raise ValueError("Could not create a valid fillet at this radius.")
    return result


class SurfaceFillet:
    def __init__(self,obj):
        obj.addProperty("App::PropertyLinkSubGlobal","Edges","Fillet")
        obj.addProperty("App::PropertyLength","Radius","Fillet");obj.Radius=1.
        obj.addProperty("App::PropertyString","StatusMessage","Fillet");obj.setEditorMode("StatusMessage",1)
        self.add_properties(obj)
        obj.Proxy=self

    def add_properties(self,obj):
        if "Mode" not in obj.PropertiesList:
            obj.addProperty("App::PropertyEnumeration","Mode","Fillet")
            obj.Mode=list(FILLET_MODES)
            obj.Mode=FILLET_MODES[0]
        if "ComputedRadius" not in obj.PropertiesList:
            obj.addProperty("App::PropertyLength","ComputedRadius","Fillet","Actual automatic Full Round radius.")
        obj.setEditorMode("ComputedRadius",1)
        obj.setEditorMode("Radius",1 if str(obj.Mode)=="Full Round" else 0)

    def onDocumentRestored(self,obj):
        self.add_properties(obj)

    def onChanged(self,obj,prop):
        if prop=="Mode" and "Radius" in obj.PropertiesList:
            obj.setEditorMode("Radius",1 if str(obj.Mode)=="Full Round" else 0)

    def execute(self,obj):
        try:
            ref=obj.Edges
            if not ref or not ref[0]:raise ValueError("Select fillet edges on one object.")
            source=_world_shape(ref[0],"")
            if str(obj.Mode)=="Full Round":
                from .full_round import full_round_shape
                shape,radius=full_round_shape(source,ref[1])
                obj.Shape=shape;obj.ComputedRadius=radius
            else:
                obj.Shape=fillet_shape(source,ref[1],obj.Radius.Value)
                obj.ComputedRadius=0.
            obj.StatusMessage="OK"
        except Exception as exc:
            obj.Shape=Part.Shape();obj.ComputedRadius=0.;obj.StatusMessage=str(exc)
            raise RuntimeError("Campsmith Fillet: "+str(exc)) from exc

    def dumps(self):return None
    def loads(self,state):pass


def create_fillet(doc,ref=None,mode="Constant Radius"):
    obj=doc.addObject("Part::FeaturePython","CampsmithFillet");obj.Label="Fillet"
    SurfaceFillet(obj);obj.Mode=mode
    if ref:obj.Edges=ref
    return obj

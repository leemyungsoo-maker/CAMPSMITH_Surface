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


def _fillet_source(source,names):
    """Normalize the reversed solid wrapper produced by some filled offsets.

    OCCT can accept that wrapper as valid with positive volume and still
    construct an invalid fillet from it. Rebuild only the top-level solid
    from its existing closed shell; do not refine or alter its geometry.
    Keep the original edge references by topological identity, not index.
    """
    if source.ShapeType!="Solid" or source.Orientation!="Reversed" or len(source.Shells)!=1:
        return source,names
    if source.Volume<=0 or not source.Shells[0].isClosed() or not source.isValid():
        return source,names
    try:
        solid=Part.makeSolid(source.Shells[0])
        if (solid.Orientation!="Forward" or not solid.isValid() or
                abs(solid.Volume-source.Volume)>max(1e-7,source.Volume*1e-9)):
            return source,names
        for kind in ("Faces","Edges","Vertexes"):
            before,after=getattr(source,kind),getattr(solid,kind)
            if len(before)!=len(after) or not all(
                    any(a.isEqual(b) if kind=="Faces" else a.isSame(b) for b in after)
                    for a in before):
                return source,names
        mapped=[]
        for name in names:
            if not name.startswith("Edge") or not name[4:].isdigit():
                return source,names
            i=int(name[4:])-1
            if not 0<=i<len(source.Edges):
                return source,names
            matches=[j+1 for j,e in enumerate(solid.Edges) if e.isSame(source.Edges[i])]
            if len(matches)!=1:
                return source,names
            mapped.append("Edge"+str(matches[0]))
        return solid,mapped
    except Exception:
        return source,names


def _valid_fillet(source,result):
    return (not result.isNull() and result.isValid() and
            len(result.Solids)==len(source.Solids) and
            all(s.Volume>0 for s in result.Solids))


def _scaled_fillet(source,edges,radius,factor):
    """Retry in a different numerical scale; restore the exact requested size.

    The native rolling-ball solver can fail at isolated radii on curved
    stitched shells. Uniform scaling changes its absolute numerical
    tolerances without changing the geometric problem. Only use a result
    that passes BRep and BOP checks after restoration.
    """
    if factor<=1:
        raise ValueError("Fillet retry requires an enlarged calculation scale.")
    if len(source.Shells)!=1:
        raise ValueError("Scaled fillet requires one connected shell or solid.")
    working=source.copy()
    working.scale(factor)
    if (not working.isValid() or len(working.Faces)!=len(source.Faces)
            or len(working.Edges)!=len(source.Edges)
            or len(working.Solids)!=len(source.Solids)):
        raise ValueError("Scaling did not preserve the source topology.")
    selected=[]
    for edge in edges:
        indices=[i for i,e in enumerate(source.Edges) if e.isSame(edge)]
        if len(indices)!=1:
            raise ValueError("Cannot identify the original fillet edge.")
        candidate=working.Edges[indices[0]]
        tol=max(1e-6,edge.Length*factor*1e-8)
        if (abs(candidate.Length-edge.Length*factor)>tol
                or (candidate.CenterOfMass-edge.CenterOfMass*factor).Length>tol
                or len(working.ancestorsOfType(candidate,Part.Face))!=2
                or len(candidate.Vertexes)!=len(edge.Vertexes)
                or not all(any((v.Point*factor-w.Point).Length<=tol
                               for w in candidate.Vertexes) for v in edge.Vertexes)):
            raise ValueError("Scaling did not preserve the selected fillet edge.")
        selected.append(candidate)
    result=working.makeFillet(radius*factor,selected)
    if not _valid_fillet(working,result):
        raise ValueError("Scaled fillet calculation did not create valid geometry.")
    result.scale(1./factor)
    if (not _valid_fillet(source,result) or len(result.Shells)!=len(source.Shells)
            or result.Shells[0].isClosed()!=source.Shells[0].isClosed()
            or result.getTolerance(1)>max(1e-4,source.getTolerance(1))):
        raise ValueError("Scaled fillet did not preserve the original topology or tolerance.")
    result.check(True)
    return result


def fillet_shape(source,names,radius):
    if not source.Faces or not source.isValid():raise ValueError("Select a valid surface or solid.")
    if radius<=0 or not names:raise ValueError("Select edges and enter a positive radius.")
    source,names=_fillet_source(source,names)
    edges=[]
    for name in names:
        if not name.startswith("Edge") or not name[4:].isdigit():raise ValueError("Fillet requires edges.")
        i=int(name[4:])-1
        if not 0<=i<len(source.Edges):raise ValueError("Missing fillet edge.")
        edge=source.Edges[i]
        if len(source.ancestorsOfType(edge,Part.Face))!=2:raise ValueError("Edge fillet requires two adjoining faces.")
        if not any(edge.isSame(e) for e in edges):edges.append(edge)
    try:
        # OCCT can alter the input tolerances even when construction fails.
        # Keep the original source pristine for the numerical-scale retries.
        working=source.copy()
        indices=[next(i for i,g in enumerate(source.Edges) if g.isSame(e)) for e in edges]
        result=working.makeFillet(radius,[working.Edges[i] for i in indices])
        if _valid_fillet(source,result):return result
    except Exception:
        pass
    # Retry the identical radius, never clamp it or accept a failed BOP check.
    for factor in (10.,4.):
        try:return _scaled_fillet(source,edges,radius,factor)
        except Exception:pass
    if len(edges)==1:
        try:
            from .concave_fillet import concave_cylinder_fillet
            return concave_cylinder_fillet(source,edges[0],radius)
        except Exception:pass
    raise ValueError("Could not create a valid fillet at this radius.")


class SurfaceFillet:
    def __init__(self,obj):
        obj.addProperty("App::PropertyLinkSubGlobal","Edges","Fillet")
        obj.addProperty("App::PropertyLength","Radius","Fillet");obj.Radius=1.
        obj.addProperty("App::PropertyString","StatusMessage","Fillet");obj.setEditorMode("StatusMessage",1)
        self.add_properties(obj,new=True)
        obj.Proxy=self

    def add_properties(self,obj,new=False):
        if "Mode" not in obj.PropertiesList:
            obj.addProperty("App::PropertyEnumeration","Mode","Fillet")
            obj.Mode=list(FILLET_MODES)
            obj.Mode=FILLET_MODES[0]
        if "ComputedRadius" not in obj.PropertiesList:
            obj.addProperty("App::PropertyLength","ComputedRadius","Fillet","Actual automatic Full Round radius.")
        if "TangentChain" not in obj.PropertiesList:
            obj.addProperty("App::PropertyBool","TangentChain","Fillet",
                            "Automatically include unambiguous tangent edge continuations.")
            # New features default to chain selection. Keep old saved features
            # geometrically unchanged when restoring them after an update.
            obj.TangentChain=bool(new)
        if "ExpandedEdges" not in obj.PropertiesList:
            obj.addProperty("App::PropertyStringList","ExpandedEdges","Fillet",
                            "Additional edges found by Tangent Chain; explicit Edges stay unchanged.")
        obj.setEditorMode("ExpandedEdges",1)
        obj.setEditorMode("ComputedRadius",1)
        full=str(obj.Mode)=="Full Round"
        obj.setEditorMode("Radius",1 if full else 0)
        obj.setEditorMode("TangentChain",1 if full else 0)

    def onDocumentRestored(self,obj):
        self.add_properties(obj)

    def onChanged(self,obj,prop):
        if prop=="Mode" and "Radius" in obj.PropertiesList:
            full=str(obj.Mode)=="Full Round"
            obj.setEditorMode("Radius",1 if full else 0)
            if "TangentChain" in obj.PropertiesList:
                obj.setEditorMode("TangentChain",1 if full else 0)

    def execute(self,obj):
        obj.ExpandedEdges=[]
        try:
            ref=obj.Edges
            if not ref or not ref[0]:raise ValueError("Select fillet edges on one object.")
            source=_world_shape(ref[0],"")
            if str(obj.Mode)=="Full Round":
                from .full_round import full_round_shape
                source,names=_fillet_source(source,ref[1])
                shape,radius=full_round_shape(source,names)
                obj.Shape=shape;obj.ComputedRadius=radius
            else:
                names=list(ref[1])
                if obj.TangentChain:
                    from .fillet_chain import tangent_fillet_names
                    names=tangent_fillet_names(source,names)
                    obj.ExpandedEdges=[n for n in names if n not in ref[1]]
                obj.Shape=fillet_shape(source,names,obj.Radius.Value)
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

# SPDX-License-Identifier: LGPL-2.1-or-later
"""Independent CAMPSMITH 3D Offset and Thickness parametric features.

Use FreeCAD's exposed OCCT shape operations directly; do not create
Part::Offset/Part::Thickness objects or call their GUI commands. Keep
legacy SurfaceWall (offset_thickness.py) unchanged for saved projects.
"""
import math
import FreeCAD as App
import Part
from .loft import _world_shape
from .offset_thickness import _skin

MODES=("Skin","Pipe","Recto verso")
JOINS=("Arc","Tangent","Intersection")
DEFAULT_TOLERANCE=1e-4  # Existing Thickness default.
NATIVE_OFFSET_TOLERANCE=1e-7  # Part::Offset uses OCCT Precision::Confusion().


def default_tolerance(kind):
    return NATIVE_OFFSET_TOLERANCE if kind=="Offset" else DEFAULT_TOLERANCE


def _source_geometry(source,names):
    if source.isNull() or not source.Faces or not source.isValid():
        raise ValueError("Select valid surface or solid geometry.")
    if not names or not any(names):
        return source, []
    faces=[]
    for name in names:
        if not name.startswith("Face") or not name[4:].isdigit():
            raise ValueError("Select faces, not edges or vertices.")
        index=int(name[4:])-1
        if not 0<=index<len(source.Faces):
            raise ValueError("A selected face no longer exists: "+name)
        face=source.Faces[index]
        if not any(face.isSame(f) for f in faces):faces.append(face)
    return source,faces


def _validate_result(result,require_solid=False):
    if result.isNull() or not result.Faces or not result.isValid():
        raise ValueError("The operation did not produce valid geometry. Try another distance or join.")
    if require_solid and (len(result.Solids)!=1 or result.Volume<=0):
        raise ValueError("The operation did not produce one positive-volume solid.")
    return result


def _offset(shape,value,tol,intersection,self_intersection,mode,join,fill):
    return shape.makeOffsetShape(value,tol,intersection,self_intersection,mode,join,fill)


def _thickness(solid,openings,value,tol,intersection,self_intersection,mode,join):
    try:
        # Full signature is supported by FreeCAD's TopoShape bindings;
        # some versions document only the required first three arguments.
        return solid.makeThickness(openings,value,tol,intersection,self_intersection,mode,join)
    except TypeError as exc:
        if intersection or self_intersection or mode!=0 or join!=0:
            raise ValueError("This FreeCAD build does not expose the requested Thickness kernel options.") from exc
        return solid.makeThickness(openings,value,tol)


def build_wall(source,names=(),kind="Offset",value=1.,tolerance=None,
               mode="Skin",join="Arc",intersection=False,self_intersection=False,
               fill=False,refine=False):
    """Return the native shape-operation result and a method label."""
    if kind not in ("Offset","Thickness"):raise ValueError("Unknown wall command.")
    value=float(value);tolerance=float(default_tolerance(kind) if tolerance is None else tolerance)
    if not math.isfinite(value) or abs(value)<1e-7:raise ValueError("Enter a nonzero signed distance.")
    if not math.isfinite(tolerance) or not 1e-7<=tolerance<=.01:
        raise ValueError("Tolerance must be 0.0000001–0.01 mm.")
    if mode not in MODES or join not in JOINS:raise ValueError("Invalid offset mode or join.")
    source,faces=_source_geometry(source,names)
    m,j=MODES.index(mode),JOINS.index(join)
    repaired=False
    if kind=="Thickness" and source.Solids:
        if len(source.Solids)!=1 or len(source.Faces)!=len(source.Solids[0].Faces):
            raise ValueError("Select one solid, not a mixed compound.")
        if not faces:raise ValueError("Select the solid face(s) to remove as openings.")
        solid=source.Solids[0]
        openings=[f for f in solid.Faces if any(f.isSame(g) for g in faces)]
        if len(openings)!=len(faces):raise ValueError("Cannot identify selected opening faces.")
        if len(openings)>=len(solid.Faces):raise ValueError("At least one wall face must remain.")
        r=_thickness(solid,openings,value,tolerance,intersection,self_intersection,m,j)
        method="Solid hollowing";requires_solid=True
    else:
        input_shape=_skin(faces) if faces else source
        filled=kind=="Thickness" or bool(fill)
        if filled and input_shape.Solids:
            raise ValueError("Fill offset requires an open surface; use Thickness with opening faces on a solid.")
        r=_offset(input_shape,value,tolerance,intersection,self_intersection,m,j,filled)
        method="Filled surface offset" if filled else "3D offset"
        requires_solid=filled
    r=_validate_result(r,requires_solid)
    # The native offset can be BRep-valid yet contain incorrect pcurves.
    # Restrict the recovery to open Skin/Arc source surfaces.
    if not source.Solids and m==0 and j==0 and not intersection and not self_intersection:
        from .offset_repair import repair_offset_result
        try:r,repaired=repair_offset_result(input_shape,r,tolerance)
        except Exception as exc:
            raise ValueError("Offset curve-on-surface repair failed: "+str(exc).splitlines()[0]) from exc
        if repaired:method+=" / verified pcurve repair"
    if refine:
        try:
            clean=_validate_result(r.removeSplitter(),requires_solid)
            before=r.Volume if r.Solids else r.Area
            after=clean.Volume if clean.Solids else clean.Area
            if len(clean.Solids)==len(r.Solids) and abs(before-after)<=max(1e-5,abs(before)*1e-7):
                if repaired:
                    clean.check(True)
                    if clean.getTolerance(1)>max(1e-4,tolerance):
                        raise ValueError("Refine exceeded the verified offset tolerance.")
                r=clean;method+=" / refined"
        except Exception:pass  # native result still valid; optional cleanup
    return r,method


class WallFeature:
    def __init__(self,obj,kind):
        self.kind=kind
        obj.addProperty("App::PropertyLinkSubGlobal","Source","Input",
                        "Source object; optional selected faces (solid Thickness: openings).")
        obj.addProperty("App::PropertyDistance","Value","Parameters","Signed offset or wall distance.")
        # PropertyDistance permits negative offsets, unlike a positive-only length.
        obj.Value=1.
        obj.addProperty("App::PropertyLength","Tolerance","Parameters");obj.Tolerance=default_tolerance(kind)
        obj.addProperty("App::PropertyEnumeration","Mode","Parameters");obj.Mode=list(MODES)
        obj.addProperty("App::PropertyEnumeration","Join","Parameters");obj.Join=list(JOINS)
        for name in ("Intersection","SelfIntersection","Refine"):
            obj.addProperty("App::PropertyBool",name,"Parameters")
        if kind=="Offset":obj.addProperty("App::PropertyBool","Fill","Parameters")
        for name in ("StatusMessage","Method"):
            obj.addProperty("App::PropertyString",name,"Result");obj.setEditorMode(name,1)
        obj.setEditorMode("Placement",1)
        obj.Proxy=self

    def execute(self,obj):
        try:
            ref=obj.Source
            if not ref or not ref[0]:raise ValueError("Select source geometry.")
            shape=_world_shape(ref[0],"")
            result,method=build_wall(shape,ref[1],self.kind,obj.Value.Value,obj.Tolerance.Value,
                str(obj.Mode),str(obj.Join),obj.Intersection,obj.SelfIntersection,
                getattr(obj,"Fill",False),obj.Refine)
            obj.Shape=result;obj.Method=method;obj.StatusMessage="OK"
        except Exception as exc:
            obj.Shape=Part.Shape();obj.Method="";obj.StatusMessage=str(exc)
            raise RuntimeError("Campsmith "+self.kind+": "+str(exc)) from exc

    def dumps(self):return self.kind
    def loads(self,state):self.kind=state or "Offset"


def create_wall_feature(doc,kind,ref=None):
    obj=doc.addObject("Part::FeaturePython","Campsmith3DOffset" if kind=="Offset" else "CampsmithWallThickness")
    obj.Label="3D Offset" if kind=="Offset" else "Thickness"
    WallFeature(obj,kind)
    if ref:obj.Source=ref
    return obj

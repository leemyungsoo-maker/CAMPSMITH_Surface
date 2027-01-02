# SPDX-License-Identifier: LGPL-2.1-or-later
"""One bounded face from curves and surface edges, with per-edge G0/G1/G2 and interior constraints."""
import Part
from .loft import normalize_refs
from .patch import edge_records, _support, constrained_filling, curve_support, _same_geometry


def _key(obj,name):return obj.Name,name


def _records(refs):
    return edge_records(refs) if refs else []


def make_boundary(curves,edges,tangents=(),curvatures=(),internal=(),curve_tangents=()):
    """All input references form one simple loop; tangency is selective."""
    curve_records=_records(curves);edge_items=_records(edges)
    if any(obj.Shape.Faces for obj,_,_ in curve_records):
        raise ValueError("Boundary Curves must be sketch or standalone curves.")
    if any(not obj.Shape.Faces for obj,_,_ in edge_items):
        raise ValueError("Boundary Edges must belong to existing surfaces or solids.")
    tangent_keys={_key(obj,name) for obj,name,_ in _records(tangents)}
    curvature_keys={_key(obj,name) for obj,name,_ in _records(curvatures)}
    curve_keys={_key(obj,name) for obj,name,_ in _records(curve_tangents)}
    if not curve_keys.issubset({_key(obj,name) for obj,name,_ in curve_records}):
        raise ValueError("Curve G1 settings must reference selected Boundary Curves.")
    tangent_keys |= curvature_keys
    if not tangent_keys.issubset({_key(obj,name) for obj,name,_ in edge_items}):
        raise ValueError("Tangent settings must reference selected Boundary Edges.")
    records=curve_records+edge_items
    if not records:raise ValueError("Select boundary curves and/or surface edges.")
    wire_edges=[e for _,_,e in records]
    groups=Part.sortEdges(wire_edges)
    if len(groups)!=1:raise ValueError("Boundary Surface needs one connected closed loop.")
    wire=Part.Wire(groups[0])
    if not wire.isClosed() or not wire.isValid() or len(wire.Edges)!=len(wire_edges):
        raise ValueError("Boundary Surface needs a valid, closed, unbranched loop.")
    supports=[];orders=[]
    for obj,name,e in records:
        k=_key(obj,name)
        if k in tangent_keys:
            supports.append(_support(obj,name,e));orders.append(2 if k in curvature_keys else 1)
        elif k in curve_keys:
            supports.append(curve_support(obj,e));orders.append(1)
        else:
            supports.append(None);orders.append(0)
    inner=_records(internal)
    if any(obj.Shape.Faces for obj,_,_ in inner):
        raise ValueError("Internal Curves must be sketches or standalone curves.")
    if any(_same_geometry(e,b) for _,_,e in inner for b in wire_edges):
        raise ValueError("An internal curve cannot also be a boundary edge.")
    if not inner and len(curve_records)==2 and len(edge_items)==5 and max(orders)<=1:
        from .guided_region import automatic_center_guide,guided_region_filling
        guide=automatic_center_guide(wire_edges,[e for _,_,e in curve_records],supports,orders)
        if guide is not None:
            region=guided_region_filling(wire_edges,[guide],supports,orders)
            if region is not None:return region
    return constrained_filling(wire,wire_edges,supports,orders,[e for _,_,e in inner],
                               precise_g1=bool(curve_keys) or all(o==1 for o in orders))


class SurfaceBoundary:
    def __init__(self,obj):
        for name,description in (
            ("BoundaryCurves","Sketch or standalone boundary curves."),
            ("BoundaryEdges","Edges of surfaces or solids."),
            ("TangentEdges","Subset of Boundary Edges with G1 to their unique adjacent face.")):
            obj.addProperty("App::PropertyLinkSubList",name,"Boundary Surface",description)
        obj.addProperty("App::PropertyString","StatusMessage","Boundary result")
        obj.setEditorMode("StatusMessage",1);self.add_properties(obj);obj.Proxy=self

    @staticmethod
    def add_properties(obj):
        for name,description in (
            ("CurvatureEdges","Boundary edges with G2 to their adjacent face."),
            ("InternalCurves","Interior G0 shape constraints, not part of the boundary loop."),
            ("TangentCurves","Planar boundary curves with G1 to a normal-extruded virtual face.")):
            if name not in obj.PropertiesList:
                obj.addProperty("App::PropertyLinkSubList",name,"Boundary Surface",description)

        obj.setEditorMode("CurvatureEdges",2)

        if "MaximumTolerance" not in obj.PropertiesList:
            obj.addProperty("App::PropertyLength","MaximumTolerance","Boundary result","Maximum actual BRep tolerance, not the solver target.")
            obj.setEditorMode("MaximumTolerance",1)

    def onDocumentRestored(self,obj):
        self.add_properties(obj)

    def execute(self,obj):
        try:
            self.add_properties(obj)
            obj.Shape=make_boundary(obj.BoundaryCurves,obj.BoundaryEdges,obj.TangentEdges,
                                    obj.CurvatureEdges,obj.InternalCurves,obj.TangentCurves)
            obj.MaximumTolerance=obj.Shape.getTolerance(1);obj.StatusMessage="OK"
        except Exception as exc:
            obj.Shape=Part.Shape();obj.MaximumTolerance=0.;obj.StatusMessage=str(exc)
            raise RuntimeError("Campsmith Boundary Surface: "+str(exc)) from exc

    def dumps(self):return None
    def loads(self,state):pass


def create_boundary(doc,curves=(),edges=(),tangents=(),curvatures=(),internal=(),curve_tangents=()):
    obj=doc.addObject("Part::FeaturePython","CampsmithBoundary")
    obj.Label="Boundary Surface";SurfaceBoundary(obj)
    obj.BoundaryCurves=normalize_refs(curves);obj.BoundaryEdges=normalize_refs(edges)
    obj.TangentEdges=normalize_refs(tangents)
    obj.CurvatureEdges=normalize_refs(curvatures)
    obj.InternalCurves=normalize_refs(internal);obj.TangentCurves=normalize_refs(curve_tangents)
    return obj

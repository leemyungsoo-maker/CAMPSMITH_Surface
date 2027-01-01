# SPDX-License-Identifier: LGPL-2.1-or-later
"""One bounded face from curves and surface edges, with per-edge G0/G1."""
import Part
from .loft import normalize_refs
from .patch import edge_records, _support, constrained_filling


def _key(obj,name):return obj.Name,name


def _records(refs):
    return edge_records(refs) if refs else []


def make_boundary(curves,edges,tangents=()):
    """All input references form one simple loop; tangency is selective."""
    curve_records=_records(curves);edge_items=_records(edges)
    if any(obj.Shape.Faces for obj,_,_ in curve_records):
        raise ValueError("Boundary Curves must be sketch or standalone curves.")
    if any(not obj.Shape.Faces for obj,_,_ in edge_items):
        raise ValueError("Boundary Edges must belong to existing surfaces or solids.")
    tangent_keys={_key(obj,name) for obj,name,_ in _records(tangents)}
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
    supports=[(e,_support(obj,name,e)) if _key(obj,name) in tangent_keys else (e,None)
              for obj,name,e in records]
    return constrained_filling(wire,wire_edges,[s for _,s in supports],[1 if s is not None else 0 for _,s in supports])


class SurfaceBoundary:
    def __init__(self,obj):
        for name,description in (
            ("BoundaryCurves","Sketch or standalone curves; position only."),
            ("BoundaryEdges","Edges of surfaces or solids."),
            ("TangentEdges","Subset of Boundary Edges with G1 to their unique adjacent face.")):
            obj.addProperty("App::PropertyLinkSubList",name,"Boundary Surface",description)
        obj.addProperty("App::PropertyString","StatusMessage","Boundary result")
        obj.setEditorMode("StatusMessage",1);obj.Proxy=self

    def execute(self,obj):
        try:
            obj.Shape=make_boundary(obj.BoundaryCurves,obj.BoundaryEdges,obj.TangentEdges)
            obj.StatusMessage="OK"
        except Exception as exc:
            obj.Shape=Part.Shape();obj.StatusMessage=str(exc)
            raise RuntimeError("Campsmith Boundary Surface: "+str(exc)) from exc

    def dumps(self):return None
    def loads(self,state):pass


def create_boundary(doc,curves=(),edges=(),tangents=()):
    obj=doc.addObject("Part::FeaturePython","CampsmithBoundary")
    obj.Label="Boundary Surface";SurfaceBoundary(obj)
    obj.BoundaryCurves=normalize_refs(curves);obj.BoundaryEdges=normalize_refs(edges)
    obj.TangentEdges=normalize_refs(tangents)
    return obj

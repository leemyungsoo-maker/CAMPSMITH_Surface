# SPDX-License-Identifier: LGPL-2.1-or-later
"""One bounded face from curves and surface edges, with per-edge G0/G1."""
import math
import Part
from .loft import normalize_refs
from .patch import edge_records, _support, _verify_boundary
from .end_conditions import unit

TANGENT_TOL=math.radians(.5)


def _key(obj,name):return obj.Name,name


def _records(refs):
    return edge_records(refs) if refs else []


def _check_tangency(face,edge,support):
    for i in range(1,16):
        p=edge.valueAt(edge.FirstParameter+(edge.LastParameter-edge.FirstParameter)*i/16)
        a=unit(face.normalAt(*face.Surface.parameter(p)))
        b=unit(support.normalAt(*support.Surface.parameter(p)))
        if abs(a.dot(b))<math.cos(TANGENT_TOL):
            raise ValueError("A selected Tangent edge did not meet G1 within 0.5 degrees.")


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
    face=None
    # Preserve an exact plane if all requested constraints permit it.
    if wire.findPlane() is not None:
        planar=Part.Face(wire)
        try:
            for e,support in supports:
                if support is not None:_check_tangency(planar,e,support)
            face=planar
        except ValueError:pass
    if face is None:
        filler=Part.BRepOffsetAPI.MakeFilling()
        filler.setConstrParam(1e-5,1e-4,TANGENT_TOL,.1)
        filler.setResolParam(3,25,3,False)
        filler.setApproxParam(8,12)
        for e,support in supports:
            if support is None:filler.add(e,0,True)
            else:filler.add(e,support,1,True)
        filler.build()
        if not filler.isDone():raise ValueError("Could not solve the selected boundary and tangent conditions.")
        shape=filler.shape()
        if len(shape.Faces)!=1:raise ValueError("Boundary Surface did not produce one face.")
        face=shape.Faces[0]
        if filler.G0Error()>1e-4:raise ValueError("Boundary tolerance exceeded 0.0001 mm.")
        if tangent_keys and filler.G1Error()>TANGENT_TOL:
            raise ValueError("Boundary tangent tolerance exceeded 0.5 degrees.")
    if face.isNull() or not face.isValid():raise ValueError("Boundary Surface is not a valid face.")
    _verify_boundary(face,wire_edges,1e-4)
    for e,support in supports:
        if support is not None:_check_tangency(face,e,support)
    return face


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

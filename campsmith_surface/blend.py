# SPDX-License-Identifier: LGPL-2.1-or-later
"""Parametric 3D blend curves using FreeCAD's native Surface blending engine."""
import FreeCAD as App
import Part
from .loft import _world_shape

CONTINUITY = ("G0 - Position", "G1 - Tangent", "G2 - Curvature", "G3 - Curvature rate")


def resolve_edge(ref):
    if not ref or not ref[0]:
        raise ValueError("Pick two curve edges.")
    obj, names = ref
    name = names[0] if isinstance(names,(tuple,list)) and names else names
    shape = _world_shape(obj, name or "")
    if shape.ShapeType=="Edge":
        return shape
    if not shape.Faces and len(shape.Edges)==1:
        return shape.Edges[0]
    raise ValueError("Pick one curve edge or a single-edge curve feature.")


def edge_point(edge, parameter):
    p=edge.FirstParameter + float(parameter)*(edge.LastParameter-edge.FirstParameter)
    return edge.valueAt(p)


def default_parameters(ref1,ref2, picked1=None,picked2=None):
    """Choose the end nearest a click, or the nearest pair if no click exists."""
    a,b=resolve_edge(ref1),resolve_edge(ref2)
    options=[]
    for u in (0.0,1.0):
        for v in (0.0,1.0):
            p,q=edge_point(a,u),edge_point(b,v)
            if picked1 is not None and (p-picked1).Length>(edge_point(a,1-u)-picked1).Length+1e-8:
                continue
            if picked2 is not None and (q-picked2).Length>(edge_point(b,1-v)-picked2).Length+1e-8:
                continue
            options.append(((p-q).Length,u,v))
    _,u,v=min(options)
    return u,v


def build_blend(start_ref,end_ref,start_parameter=1.0,end_parameter=0.0,
                start_continuity=1,end_continuity=1,start_magnitude=1.0,
                end_magnitude=1.0,start_reverse=False,end_reverse=False):
    # Surface.BlendPoint uses the actual OCCT curve parameter, not 0..1.
    import Surface
    a,b=resolve_edge(start_ref),resolve_edge(end_ref)
    for g in (start_continuity,end_continuity):
        if int(g) not in (0,1,2,3):
            raise ValueError("Continuity must be G0, G1, G2 or G3.")
    for k in (start_parameter,end_parameter):
        if not 0 <= float(k) <= 1:
            raise ValueError("Connection parameter must be between 0 and 1.")
    p,q=edge_point(a,start_parameter),edge_point(b,end_parameter)
    if (p-q).Length<1e-7:
        raise ValueError("The two connection points coincide.")
    ga,gb=int(start_continuity),int(end_continuity)
    ua=a.FirstParameter+start_parameter*(a.LastParameter-a.FirstParameter)
    ub=b.FirstParameter+end_parameter*(b.LastParameter-b.FirstParameter)
    pa=Surface.BlendPoint(a,ua,ga);pb=Surface.BlendPoint(b,ub,gb)
    curve=Surface.BlendCurve(pa,pb)
    # Positive magnitude follows natural continuation at an edge endpoint.
    # For interior parameters, automatic direction is towards the other point.
    signa = (-1 if start_parameter<=1e-9 else 1) if start_parameter in (0.0,1.0) else (1 if a.tangentAt(ua).dot(q-p)>=0 else -1)
    signb = (1 if end_parameter<=1e-9 else -1) if end_parameter in (0.0,1.0) else (1 if b.tangentAt(ub).dot(q-p)>=0 else -1)
    if ga:
        if start_magnitude<=0: raise ValueError("Start magnitude must be positive.")
        curve.setSize(0,start_magnitude*signa*(-1 if start_reverse else 1),True)
    if gb:
        if end_magnitude<=0: raise ValueError("End magnitude must be positive.")
        curve.setSize(1,end_magnitude*signb*(-1 if end_reverse else 1),True)
    geom=curve.compute()
    shape=geom.toShape()
    if shape.isNull() or not shape.isValid() or shape.Length<1e-7:
        raise ValueError("Blend failed to create a valid curve.")
    if (geom.StartPoint-p).Length>1e-6 or (geom.EndPoint-q).Length>1e-6:
        raise ValueError("Blend endpoints did not match the source curves.")
    return shape


class BlendCurve:
    def __init__(self,obj):
        for label,parameter in (("Start",1.0),("End",0.0)):
            obj.addProperty("App::PropertyLinkSub",label+"Edge","Blend Curve","Source curve edge.")
            obj.addProperty("App::PropertyFloatConstraint",label+"Parameter","Blend Curve","Normalized edge parameter (0 to 1).")
            setattr(obj,label+"Parameter",(parameter,0.0,1.0,0.01))
            obj.addProperty("App::PropertyEnumeration",label+"Continuity","Blend Curve","Geometric continuity at this connection.")
            setattr(obj,label+"Continuity",list(CONTINUITY));setattr(obj,label+"Continuity",CONTINUITY[1]);obj.setEditorMode(label+"Continuity",1)
            obj.addProperty("App::PropertyFloatConstraint",label+"Magnitude","Blend Curve","Tangent size proportional to the connection distance.")
            setattr(obj,label+"Magnitude",(1.0,0.01,100.0,0.1))
            obj.addProperty("App::PropertyBool",label+"Reverse","Blend Curve","Reverse the automatic tangent direction.")
        obj.addProperty("App::PropertyString","StatusMessage","Blend Curve","Last modelling result.")
        obj.setEditorMode("StatusMessage",1)
        obj.Proxy=self

    def onDocumentRestored(self,obj):
        for prefix in ("Start","End"):obj.setEditorMode(prefix+"Continuity",1)

    def execute(self,obj):
        try:
            obj.Shape=build_blend(obj.StartEdge,obj.EndEdge,obj.StartParameter,obj.EndParameter,
                                 CONTINUITY.index(str(obj.StartContinuity)),CONTINUITY.index(str(obj.EndContinuity)),
                                 obj.StartMagnitude,obj.EndMagnitude,obj.StartReverse,obj.EndReverse)
            obj.StatusMessage="OK"
        except Exception as exc:
            obj.Shape=Part.Shape();obj.StatusMessage=str(exc)
            raise RuntimeError("Campsmith Blend Curve: "+str(exc)) from exc

    def dumps(self):return None
    def loads(self,state):pass


def create_blend(doc,start=None,end=None,start_parameter=1.0,end_parameter=0.0):
    obj=doc.addObject("Part::FeaturePython","CampsmithBlend")
    obj.Label="Blend Curve"
    BlendCurve(obj)
    if start: obj.StartEdge=start
    if end: obj.EndEdge=end
    obj.StartParameter=start_parameter;obj.EndParameter=end_parameter
    return obj

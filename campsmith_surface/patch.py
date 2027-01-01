# SPDX-License-Identifier: LGPL-2.1-or-later
"""Parametric bounded patch and optional sewing to the source shell."""
import math
import Part
from .loft import _world_shape, normalize_refs
from .end_conditions import distance, unit

PATCH_MODES=("G0 Position","G1 Tangent","G2 Curvature")


def free_edge_indices(shape):
    if not shape.Faces:return list(range(len(shape.Edges)))
    result=[]
    for i,e in enumerate(shape.Edges):
        faces=shape.ancestorsOfType(e,Part.Face)
        if len(faces)==1 and not e.isSeam(faces[0]):result.append(i)
    return result


def boundary_chain(obj,seed,tol=1e-6):
    """For shells, expand only naked edges, never internal or seam edges."""
    if not seed.startswith("Edge") or not seed[4:].isdigit():return [seed] if seed else []
    i=int(seed[4:])-1
    edges=obj.Shape.Edges
    if i not in range(len(edges)):raise ValueError("Missing boundary edge.")
    allowed=free_edge_indices(obj.Shape)
    if i not in allowed:return [seed] # manual internal edge constraints allowed
    points={j:[v.Point for v in edges[j].Vertexes] for j in allowed}
    seen={i};todo=[i]
    while todo:
        j=todo.pop()
        for k in allowed:
            if k not in seen and any((a-b).Length<=tol for a in points[j] for b in points[k]):
                seen.add(k);todo.append(k)
    return ["Edge"+str(j+1) for j in sorted(seen)]


def edge_records(refs):
    records=[]
    for obj,names in refs:
        if obj is None:raise ValueError("A source boundary was deleted.")
        if not any(names):
            if obj.Shape.Faces:raise ValueError("Select boundary edges of a surface, not the whole surface.")
            names=["Edge"+str(i+1) for i in range(len(obj.Shape.Edges))]
        for name in names:
            if not name:raise ValueError("Invalid boundary reference.")
            edge=_world_shape(obj,name)
            if edge.ShapeType!="Edge":raise ValueError("Patch requires edge references.")
            if not any(obj==o and name==n for o,n,_ in records):records.append((obj,name,edge))
    if not records:raise ValueError("Select a closed boundary.")
    return records


def _support(obj,name,edge):
    shape=_world_shape(obj,"")
    # Find by actual boundary geometry; getSubObject may have copied topology.
    candidates=[]
    for f in shape.Faces:
        for e in f.Edges:
            if abs(e.Length-edge.Length)<1e-5 and all(distance(edge.valueAt(edge.FirstParameter+(edge.LastParameter-edge.FirstParameter)*i/6),e)<1e-5 for i in range(7)):
                candidates.append(f);break
    if len(candidates)!=1:raise ValueError("G1/G2 needs one unambiguous adjacent support face on "+obj.Label+" / "+name+".")
    return candidates[0]


def _verify_boundary(face,edges,tol):
    for e in edges:
        for i in range(17):
            p=e.valueAt(e.FirstParameter+(e.LastParameter-e.FirstParameter)*i/16)
            if distance(p,face)>tol:raise ValueError("Patch does not follow its boundary within tolerance.")


def make_patch(edges, mode="G0 Position", supports=None):
    if mode not in PATCH_MODES:raise ValueError("Unknown continuity.")
    if not edges:raise ValueError("Select a closed boundary.")
    groups=Part.sortEdges(edges)
    if len(groups)!=1:raise ValueError("Select exactly one connected closed boundary.")
    wire=Part.Wire(groups[0])
    if not wire.isClosed() or not wire.isValid() or len(wire.Edges)!=len(edges):
        raise ValueError("Patch needs one valid, closed, unbranched loop.")
    if mode==PATCH_MODES[0] and wire.findPlane() is not None:
        face=Part.Face(wire) # exact planar cap
    else:
        order=PATCH_MODES.index(mode)
        filler=Part.BRepOffsetAPI.MakeFilling()
        filler.setConstrParam(1e-5,1e-4,.0087,.1)
        filler.setResolParam(3,25,3,False)
        filler.setApproxParam(8,12)
        if order and (not supports or len(supports)!=len(edges)):
            raise ValueError("G1/G2 requires an adjacent support face for every boundary edge.")
        for i,e in enumerate(edges):
            if order:filler.add(e,supports[i],order,True)
            else:filler.add(e,0,True)
        filler.build()
        if not filler.isDone():raise ValueError("Could not solve the requested patch continuity.")
        result=filler.shape()
        if len(result.Faces)!=1:raise ValueError("Filling did not produce exactly one face.")
        face=result.Faces[0]
        if filler.G0Error()>1e-4:raise ValueError("Patch boundary tolerance was exceeded.")
        if order and filler.G1Error()>.0087:raise ValueError("Patch tangent tolerance was exceeded.")
        if order==2 and filler.G2Error()>.1:raise ValueError("Patch curvature tolerance was exceeded.")
        if order:
            for e,support in zip(edges,supports):
                for i in range(1,16):
                    p=e.valueAt(e.FirstParameter+(e.LastParameter-e.FirstParameter)*i/16)
                    u,v=face.Surface.parameter(p);x,y=support.Surface.parameter(p)
                    if abs(unit(face.normalAt(u,v)).dot(unit(support.normalAt(x,y))))<math.cos(math.radians(.5)):
                        raise ValueError("Patch tangent continuity could not be verified.")
    if face.isNull() or not face.isValid():raise ValueError("Patch is not a valid face.")
    _verify_boundary(face,edges,1e-4)
    return face


def join_patch(source,patch):
    """Join one face to an open surface; make a solid only if truly closed."""
    if source.Solids or not source.Faces:raise ValueError("Join requires an open source surface, not a solid.")
    if len(source.Shells)>1:raise ValueError("Join requires one connected source shell.")
    # Part.makeShell sews matching edges and may preserve initial orientations.
    # Try both patch directions and verify shared topology and solid validity.
    for reverse in (False,True):
        cap=patch.copy()
        if reverse:cap.reverse()
        shell=Part.makeShell(source.Faces+[cap])
        if len(shell.Shells)!=1 or len(shell.Faces)!=len(source.Faces)+1 or not shell.isValid():continue
        # Every cap edge must be a shared edge after sewing.
        if len(free_edge_indices(shell))>=len(free_edge_indices(source)):continue
        if not shell.isClosed():
            if any(len(shell.ancestorsOfType(e,Part.Face))==2 and
                   _same_edge_orientation(shell,e) for e in shell.Edges):continue
            return shell
        solid=Part.makeSolid(shell)
        if solid.Volume<0:solid.reverse()
        if solid.isValid() and len(solid.Solids)==1 and solid.Volume>0:return solid
    raise ValueError("Patch could not be joined into one valid shell or solid.")


def _same_edge_orientation(shell,edge):
    directions=[]
    for f in shell.ancestorsOfType(edge,Part.Face):
        for e in f.Edges:
            if e.isSame(edge):directions.append(e.Orientation);break
    return len(directions)==2 and directions[0]==directions[1]


def build_patch(refs,mode=PATCH_MODES[0],join=False):
    records=edge_records(refs)
    edges=[e for _,_,e in records]
    supports=[_support(o,n,e) for o,n,e in records] if mode!=PATCH_MODES[0] else None
    face=make_patch(edges,mode,supports)
    if join:
        sources={o.Name:o for o,_,_ in records}
        if len(sources)!=1:raise ValueError("Join requires all boundary edges from one source surface.")
        obj=next(iter(sources.values()))
        return join_patch(_world_shape(obj,""),face)
    return face


class SurfacePatch:
    def __init__(self,obj):
        obj.addProperty("App::PropertyLinkSubList","Boundary","Patch","Edges of one closed boundary.")
        obj.addProperty("App::PropertyEnumeration","Continuity","Patch","Boundary continuity; G1/G2 use adjacent faces.")
        obj.Continuity=list(PATCH_MODES);obj.Continuity=PATCH_MODES[0]
        obj.addProperty("App::PropertyBool","JoinSource","Patch","Sew to one source surface and make a solid if closed.")
        obj.JoinSource=False
        obj.addProperty("App::PropertyString","StatusMessage","Patch","Last modelling result.")
        obj.setEditorMode("StatusMessage",1)
        obj.Proxy=self

    def execute(self,obj):
        try:
            obj.Shape=build_patch(obj.Boundary,str(obj.Continuity),obj.JoinSource)
            obj.StatusMessage="OK"
        except Exception as exc:
            obj.Shape=Part.Shape();obj.StatusMessage=str(exc)
            raise RuntimeError("Campsmith Surface Patch: "+str(exc)) from exc

    def dumps(self):return None
    def loads(self,state):pass


def create_patch(doc,refs=()):
    obj=doc.addObject("Part::FeaturePython","CampsmithPatch")
    obj.Label="Surface Patch";SurfacePatch(obj)
    obj.Boundary=normalize_refs(refs)
    return obj

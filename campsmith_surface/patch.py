# SPDX-License-Identifier: LGPL-2.1-or-later
"""Parametric bounded patch and optional sewing to the source shell."""
import math
import Part
from .loft import _world_shape, normalize_refs
from .end_conditions import distance, unit

# Keep persisted enum values for FCStd compatibility. The task panel
# displays the short G0/G1/G2 labels independently.
PATCH_MODES=("G0 Position","G1 Tangent","G2 Curvature")
PATCH_LABELS=("G0","G1","G2")
TANGENT_TOL=math.radians(.5)
BOUNDARY_TOL=1e-4


def free_edge_indices(shape):
    if not shape.Faces:return list(range(len(shape.Edges)))
    result=[]
    for i,e in enumerate(shape.Edges):
        if e.Degenerated:continue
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


def _same_geometry(a,b,tol=1e-5):
    if a.isSame(b):return True
    if abs(a.Length-b.Length)>tol:return False
    return all(distance(a.valueAt(a.FirstParameter+(a.LastParameter-a.FirstParameter)*i/8),b)<tol
               for i in range(9))


def _edge_on_face(edge,face):
    """Return the topological edge owned by the face, including its pcurve.

    An independently copied, merely coincident edge is not a valid
    MakeFilling G1/G2 constraint. Passing one can crash native OCCT.
    """
    matches=[e for e in face.Edges if e.isSame(edge)]
    if not matches:
        matches=[e for e in face.Edges if _same_geometry(edge,e)]
    if len(matches)!=1 or matches[0].isSeam(face):
        raise ValueError("G1/G2 requires an unambiguous non-seam edge of the support face.")
    return matches[0]


def _support(obj,name,edge):
    shape=_world_shape(obj,"")
    # Resolve the actual indexed edge and its incident face in one shape
    # copy, not independently copied coincident edges.
    if not name.startswith("Edge") or not name[4:].isdigit():
        raise ValueError("G1/G2 requires a surface edge.")
    i=int(name[4:])-1
    if not 0<=i<len(shape.Edges) or not _same_geometry(edge,shape.Edges[i]):
        raise ValueError("Cannot resolve the selected edge on its source surface.")
    owned=shape.Edges[i]
    candidates=shape.ancestorsOfType(owned,Part.Face)
    if len(candidates)!=1 or owned.isSeam(candidates[0]):
        raise ValueError("G1/G2 needs one unambiguous adjacent support face on "+obj.Label+" / "+name+".")
    return candidates[0]


def _check_tangent(face,edge,support):
    for i in range(1,32):
        p=edge.valueAt(edge.FirstParameter+(edge.LastParameter-edge.FirstParameter)*i/32)
        a=unit(face.normalAt(*face.Surface.parameter(p)))
        b=unit(support.normalAt(*support.Surface.parameter(p)))
        if abs(a.dot(b))<math.cos(TANGENT_TOL):
            raise ValueError("Selected G1 edge did not meet tangency within 0.5 degrees.")


def _circular_cap(wire,edges,supports):
    """One analytic hemisphere for a circular, normal-ended boundary.

    Matched Loft profiles are segmented approximations to circles.
    Accept a circle fit only within 0.00005 mm, verify the input support
    tangent planes independently, and point the dome away from the source.
    """
    plane=wire.findPlane()
    if plane is None:return None
    planar=Part.Face(wire)
    if not planar.isValid() or planar.Area<=1e-12:return None
    center=planar.CenterOfMass;radius=math.sqrt(planar.Area/math.pi)
    n=unit(plane.Axis)
    fit_tol=5e-5
    if radius<1e-5:return None
    directions=[]
    for edge,support in zip(edges,supports):
        for i in range(33):
            p=edge.valueAt(edge.FirstParameter+(edge.LastParameter-edge.FirstParameter)*i/32)
            if abs((p-center).Length-radius)>fit_tol:return None
            if i==0 or i==32:continue
            sn=unit(support.normalAt(*support.Surface.parameter(p)))
            if abs(sn.dot(n))>math.sin(TANGENT_TOL):return None
            # The axial tangent pointing away from the trimmed support is
            # the side with a larger distance to that face.
            eps=max(1e-5,min(.01,radius*.001))
            plus=distance(p+n*eps,support);minus=distance(p-n*eps,support)
            if abs(plus-minus)<eps*.2:return None
            directions.append(1 if plus>minus else -1)
    if not directions or min(directions)!=max(directions):return None
    sphere=Part.makeSphere(radius,center,n*directions[0],0,90,360)
    candidates=[f for f in sphere.Faces if isinstance(f.Surface,Part.Sphere)]
    if len(candidates)!=1:return None
    face=candidates[0]
    try:
        if not face.isValid():return None
        _verify_boundary(face,edges,BOUNDARY_TOL)
        for e,support in zip(edges,supports):_check_tangent(face,e,support)
        face.check(True)
    except Exception:return None
    return face


def constrained_filling(wire,edges,supports,orders):
    """Common safe solver for Patch and Boundary Surface (per-edge orders)."""
    if len(edges)!=len(supports) or len(edges)!=len(orders):
        raise ValueError("Invalid boundary constraints.")
    # Rebind every non-G0 constraint to the *actual* support face edge.
    # Do not invoke MakeFilling with mismatched edge/face topology.
    bound=[]
    for e,s,order in zip(edges,supports,orders):
        if order:
            if s is None:raise ValueError("G1/G2 requires an adjacent support face.")
            actual=_edge_on_face(e,s)
            if not any(actual.isSame(k) for k in s.Edges):
                raise ValueError("Support edge is not owned by its face.")
            bound.append(actual)
        else:bound.append(e)
    if all(o==1 for o in orders):
        cap=_circular_cap(wire,edges,supports)
        if cap is not None:return cap
    # Exact plane where allowed. G2 still uses native curvature constraints.
    if wire.findPlane() is not None and max(orders,default=0)<=1:
        planar=Part.Face(wire)
        try:
            if not planar.isValid():raise ValueError("Invalid planar boundary.")
            for e,s,order in zip(edges,supports,orders):
                if order:_check_tangent(planar,e,s)
            _verify_boundary(planar,edges,BOUNDARY_TOL)
            return planar
        except ValueError:pass
    errors=[]
    # First use the original resolution, then a denser approximation only
    # if a G1/G2 solution needs refinement. Never downgrade continuity.
    settings=[(25,3,8,12)]
    if any(orders):settings.append((40,5,12,20))
    for samples,iterations,max_degree,max_segments in settings:
        try:
            filler=Part.BRepOffsetAPI.MakeFilling()
            filler.setConstrParam(1e-5,BOUNDARY_TOL,TANGENT_TOL,.1)
            filler.setResolParam(3,samples,iterations,False)
            filler.setApproxParam(max_degree,max_segments)
            for e,s,order in zip(bound,supports,orders):
                if order:filler.add(e,s,order,True)
                else:filler.add(e,0,True)
            filler.build()
            if not filler.isDone():raise ValueError("Could not solve the requested boundary continuity.")
            result=filler.shape()
            if len(result.Faces)!=1:raise ValueError("Filling did not produce exactly one face.")
            face=result.Faces[0]
            if face.isNull() or not face.isValid():raise ValueError("Filling is not a valid face.")
            if filler.G0Error()>BOUNDARY_TOL:raise ValueError("Boundary tolerance exceeded 0.0001 mm.")
            if any(orders) and filler.G1Error()>TANGENT_TOL:
                raise ValueError("Filling tangent tolerance exceeded 0.5 degrees.")
            if 2 in orders and filler.G2Error()>.1:raise ValueError("Filling curvature tolerance was exceeded.")
            _verify_boundary(face,edges,BOUNDARY_TOL)
            for e,s,order in zip(edges,supports,orders):
                if order:_check_tangent(face,e,s)
            return face
        except Exception as exc:
            errors.append(str(exc) or "Native constrained filling failed.")
    raise ValueError(errors[-1]+" Check boundary/support compatibility.") from None


def _verify_boundary(face,edges,tol):
    for e in edges:
        for i in range(17):
            p=e.valueAt(e.FirstParameter+(e.LastParameter-e.FirstParameter)*i/16)
            if distance(p,face)>tol:raise ValueError("Patch does not follow its boundary within tolerance.")


def make_patch(edges, mode=PATCH_MODES[0], supports=None):
    if mode in PATCH_LABELS:mode=PATCH_MODES[PATCH_LABELS.index(mode)]
    if mode not in PATCH_MODES:raise ValueError("Unknown continuity.")
    if not edges:raise ValueError("Select a closed boundary.")
    groups=Part.sortEdges(edges)
    if len(groups)!=1:raise ValueError("Select exactly one connected closed boundary.")
    wire=Part.Wire(groups[0])
    if not wire.isClosed() or not wire.isValid() or len(wire.Edges)!=len(edges):
        raise ValueError("Patch needs one valid, closed, unbranched loop.")
    order=PATCH_MODES.index(mode)
    if order and (not supports or len(supports)!=len(edges)):
        raise ValueError("G1/G2 requires an adjacent support face for every boundary edge.")
    return constrained_filling(wire,edges,supports if order else [None]*len(edges),[order]*len(edges))


def join_patch(source,patch):
    """Sew one cap to a source shell, using the existing checked Stitch path."""
    if source.Solids or not source.Faces:raise ValueError("Join requires an open source surface, not a solid.")
    if len(source.Shells)>1:raise ValueError("Join requires one connected source shell.")
    from .stitch import stitch_shapes
    result,free,_=stitch_shapes([source,patch])
    if free>=len(free_edge_indices(source)):
        raise ValueError("Patch could not close a source boundary.")
    return result


def build_patch(refs,mode=PATCH_MODES[0],join=False):
    records=edge_records(refs)
    edges=[e for _,_,e in records]
    supports=[_support(o,n,e) for o,n,e in records] if mode not in (PATCH_MODES[0],PATCH_LABELS[0]) else None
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

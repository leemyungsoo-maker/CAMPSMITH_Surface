# SPDX-License-Identifier: LGPL-2.1-or-later
"""Stitch complete surface objects into one manifold shell or closed solid."""
import math
import Part
from .loft import _world_shape

DEFAULT_TOLERANCE=0.0001
MIN_TOLERANCE=0.0000001
MAX_TOLERANCE=0.1


def _inspect_shell(shell,face_count):
    """Count naked edges and ensure one edge-connected, orientable manifold."""
    if shell.isNull() or shell.ShapeType!="Shell" or len(shell.Shells)!=1:
        raise ValueError("The selected surfaces do not form one connected shell.")
    faces=shell.Faces
    if len(faces)!=face_count:
        raise ValueError("Stitch lost or duplicated faces.")
    if not shell.isValid():
        raise ValueError("Stitch created an invalid shell.")
    graph=[set() for _ in faces]
    free=0
    for edge in shell.Edges:
        if edge.Degenerated:
            continue
        adjacent=shell.ancestorsOfType(edge,Part.Face)
        ids=[i for i,f in enumerate(faces) if any(f.isSame(a) for a in adjacent)]
        incidences=sum(2 if edge.isSeam(faces[i]) else 1 for i in ids)
        if incidences==1:
            free+=1
        elif incidences!=2:
            raise ValueError("Non-manifold boundary: more or fewer than two face sides meet an edge.")
        if len(ids)==2:
            i,j=ids
            graph[i].add(j);graph[j].add(i)
            orientations=[]
            for k in ids:
                matches=[e for e in faces[k].Edges if e.isSame(edge)]
                if len(matches)!=1:raise ValueError("Could not verify stitched edge orientation.")
                orientations.append(matches[0].Orientation)
            if orientations[0]==orientations[1]:
                raise ValueError("Adjacent face orientations are inconsistent.")
    seen={0};pending=[0]
    while pending:
        i=pending.pop()
        for j in graph[i]-seen:
            seen.add(j);pending.append(j)
    if len(seen)!=len(faces):
        raise ValueError("The surfaces are disconnected or touch only at a point.")
    if (free==0)!=bool(shell.isClosed()):
        raise ValueError("Shell closure could not be verified.")
    return free


def _attempt(faces,tolerance=None):
    # Native Part.makeShell sews and orients the faces. Copy them first so
    # sewing (including tolerance adjustments) cannot alter source objects.
    copies=[face.copy() for face in faces]
    if tolerance is not None:
        for face in copies:
            # Raise the minimum working tolerance only; never lower a
            # pre-existing tolerance or move underlying surface geometry.
            face.limitTolerance(tolerance)
    shell=Part.makeShell(copies)
    free=_inspect_shell(shell,len(faces))
    if free:
        return shell,free
    solid=Part.makeSolid(shell)
    if solid.Volume<0:solid.reverse()
    if (solid.isNull() or solid.ShapeType!="Solid" or len(solid.Solids)!=1
        or not solid.isValid() or not math.isfinite(solid.Volume) or solid.Volume<=0):
        raise ValueError("The closed shell could not be converted to a valid solid.")
    return solid,0


def stitch_shapes(shapes,tolerance=DEFAULT_TOLERANCE):
    """Return (shape, free-edge count, used tolerance fallback).

    Stitch first uses existing geometric tolerances. Only when necessary,
    retry with the chosen working tolerance on copies. Prefer the exact
    attempt unless the retry improves connectivity/closure.
    """
    tolerance=float(tolerance)
    if not math.isfinite(tolerance) or not MIN_TOLERANCE<=tolerance<=MAX_TOLERANCE:
        raise ValueError("Stitch tolerance must be between 0.0000001 and 0.1 mm.")
    if len(shapes)<2:raise ValueError("Select at least two surface objects.")
    def checked(result,free,used):
        from .precise_boundary import reconcile_sewn_pcurves
        return reconcile_sewn_pcurves(result,tolerance),free,used
    faces=[]
    for shape in shapes:
        if shape.isNull() or not shape.Faces or shape.Solids:
            raise ValueError("Stitch accepts surfaces and shells, not solids, wires or sketches.")
        if not shape.isValid():raise ValueError("A source surface is invalid.")
        faces.extend(shape.Faces)
    primary=None
    primary_error=None
    try:
        shape,free=_attempt(faces)
        primary=(shape,free,False)
        if free==0:return checked(*primary)
    except Exception as exc:
        primary_error=exc
    # Native sewing may increase effective BRep tolerances slightly. Report
    # the actual maximum separately instead of claiming a precise gap limit.
    try:
        shape,free=_attempt(faces,tolerance)
        if primary is None or free<primary[1]:
            return checked(shape,free,True)
    except Exception:
        if primary is None:
            raise ValueError("Cannot stitch the selected surfaces into one valid shell. "
                             "Check for gaps, overlaps or non-manifold edges. "
                             +str(primary_error)) from None
    return checked(*primary)


def build_stitch(sources,tolerance=DEFAULT_TOLERANCE):
    if not sources or len(sources)<2:raise ValueError("Select at least two surface objects.")
    names=set()
    shapes=[]
    for obj in sources:
        if obj is None:raise ValueError("A source surface was deleted.")
        if obj.Name in names:raise ValueError("A surface was selected more than once.")
        names.add(obj.Name)
        shapes.append(_world_shape(obj,""))
    return stitch_shapes(shapes,tolerance)


class SurfaceStitch:
    def __init__(self,obj):
        obj.addProperty("App::PropertyLinkList","Sources","Stitch","Complete surface or shell objects to stitch, in world coordinates.")
        obj.addProperty("App::PropertyFloatConstraint","Tolerance","Stitch","Working sewing tolerance in mm, used only when native sewing is insufficient.")
        obj.Tolerance=(DEFAULT_TOLERANCE,MIN_TOLERANCE,MAX_TOLERANCE,MIN_TOLERANCE)
        for name,typ,description in (
            ("ResultType","App::PropertyString","Open Shell or Solid, determined automatically."),
            ("FreeEdges","App::PropertyInteger","Number of remaining naked edges."),
            ("UsedToleranceFallback","App::PropertyBool","Whether the working tolerance improved sewing."),
            ("MaximumTolerance","App::PropertyFloat","Actual maximum resulting BRep tolerance in mm."),
            ("StatusMessage","App::PropertyString","Last modelling result.")):
            obj.addProperty(typ,name,"Stitch result",description);obj.setEditorMode(name,1)
        obj.Proxy=self

    def execute(self,obj):
        try:
            shape,free,used=build_stitch(obj.Sources,obj.Tolerance)
            obj.Shape=shape
            obj.ResultType="Shell" if free else "Solid"
            obj.FreeEdges=free
            obj.UsedToleranceFallback=used
            obj.MaximumTolerance=shape.getTolerance(1)
            obj.StatusMessage="OK"
        except Exception as exc:
            obj.Shape=Part.Shape();obj.ResultType="";obj.FreeEdges=0
            obj.UsedToleranceFallback=False;obj.MaximumTolerance=0.
            obj.StatusMessage=str(exc)
            raise RuntimeError("Campsmith Surface Stitch: "+str(exc)) from exc

    def dumps(self):return None
    def loads(self,state):pass


def create_stitch(doc,sources=()):
    obj=doc.addObject("Part::FeaturePython","CampsmithStitch")
    obj.Label="Stitch";SurfaceStitch(obj);obj.Sources=list(sources)
    return obj

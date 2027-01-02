# SPDX-License-Identifier: LGPL-2.1-or-later
"""Exact rolling-radius fallback for an orthogonal plane/cylinder junction.

The two surfaces define an analytic torus. Limit the material addition to
the selected arc and the actual planar support. This is deliberately not a
general-purpose variable-radius or freeform fillet.
"""
import math
import FreeCAD as App
import Part

V=App.Vector
TOL=1e-5


def _normal(face,point):
    return face.normalAt(*face.Surface.parameter(point))


def _points(edge):
    return [edge.valueAt(edge.FirstParameter+(edge.LastParameter-edge.FirstParameter)*i/16)
            for i in range(17)]


def _edge_match(shape,edge):
    candidates=[e for e in shape.Edges if e.isSame(edge)]
    if len(candidates)==1:return candidates[0]
    candidates=[e for e in shape.Edges if abs(e.Length-edge.Length)<=TOL and
                (e.CenterOfMass-edge.CenterOfMass).Length<=TOL and
                all(Part.Vertex(p).distToShape(e)[0]<=TOL for p in _points(edge))]
    if len(candidates)!=1:raise ValueError("Cannot identify the original circular edge.")
    return candidates[0]


def _naked(shape):
    edges=[]
    for edge in shape.Edges:
        faces=shape.ancestorsOfType(edge,Part.Face)
        if len(faces)==1 and not edge.isSeam(faces[0]) and not edge.Degenerated:
            edges.append(edge)
    return edges


def _same_boundary(before,after):
    if not before or not after:return False
    if abs(sum(e.Length for e in before)-sum(e.Length for e in after))>TOL:
        return False
    for a,b in ((before,after),(after,before)):
        compound=Part.makeCompound(b)
        if any(Part.Vertex(p).distToShape(compound)[0]>TOL for e in a for p in _points(e)):
            return False
    return True


def _torus_fillet(solid,edge,radius):
    if not isinstance(edge.Curve,Part.Circle):
        raise ValueError("Analytic fallback requires a circular edge.")
    adjacent=solid.ancestorsOfType(edge,Part.Face)
    planes=[f for f in adjacent if isinstance(f.Surface,Part.Plane)]
    cylinders=[f for f in adjacent if isinstance(f.Surface,Part.Cylinder)]
    if len(planes)!=1 or len(cylinders)!=1:
        raise ValueError("Select an orthogonal plane-cylinder junction.")
    plane,cylinder=planes[0],cylinders[0]
    circle=edge.Curve
    center,R=circle.Center,circle.Radius
    if abs(R-cylinder.Surface.Radius)>TOL:
        raise ValueError("The circular edge does not match the cylinder.")
    middle=edge.valueAt((edge.FirstParameter+edge.LastParameter)/2)
    normal=_normal(plane,middle)
    if abs(normal.dot(cylinder.Surface.Axis))<1-1e-10 or abs(normal.dot(circle.Axis))<1-1e-10:
        raise ValueError("The planar support must be perpendicular to the cylinder.")
    if (center-cylinder.Surface.Center).cross(cylinder.Surface.Axis).Length>TOL:
        raise ValueError("The cylinder and circular edge are not coaxial.")
    radial=(middle-center)/R
    if _normal(cylinder,middle).dot(radial)<1-1e-8:
        raise ValueError("Only an exterior cylinder at a concave junction is supported.")
    if not plane.isInside(middle+radial*radius,TOL,True):
        raise ValueError("The requested radius exceeds the planar support.")
    for p in _points(edge)[1:-1]:
        if not cylinder.isInside(p+normal*radius,TOL,True):
            raise ValueError("The requested radius exceeds the cylindrical support.")
    start=(edge.valueAt(edge.FirstParameter)-center)/R
    direction=1 if normal.cross(start).dot(edge.tangentAt(edge.FirstParameter))>0 else -1
    sweep=math.degrees(edge.Length/R)
    if not 0<sweep<=360+1e-7:raise ValueError("Invalid circular sweep.")
    a=center+start*R
    b=center+start*(R+radius)
    c=a+normal*radius
    m=center+start*(R+radius-radius/math.sqrt(2))+normal*(radius-radius/math.sqrt(2))
    section=Part.Face(Part.Wire([Part.makeLine(a,b),Part.Arc(b,m,c).toShape(),Part.makeLine(c,a)]))
    ring=section.revolve(center,normal*direction,min(sweep,360.))
    # Clip by the actual face, not an infinite plane or a guessed rectangle.
    fill=ring.common(plane.extrude(normal*radius))
    if not fill.isValid() or len(fill.Solids)!=1 or fill.Volume<=0:
        raise ValueError("The toroidal fillet does not fit the planar support.")
    result=solid.fuse(fill).removeSplitter()
    # Numerical volume integration across nearly tangent toroidal trims can
    # differ slightly even for an exact Boolean union. This is only a
    # supplementary mass check: never relax topology or BOP tolerances.
    volume_tol=max(1e-5,min(solid.Volume*1e-6,fill.Volume*.005))
    if (not result.isValid() or len(result.Solids)!=1 or len(result.Shells)!=1 or
            not result.Shells[0].isClosed() or result.Volume<=solid.Volume or
            abs(result.Volume-solid.Volume-fill.Volume)>volume_tol):
        raise ValueError("The toroidal addition did not preserve the source solid.")
    toroids=[f for f in result.Faces if isinstance(f.Surface,Part.Toroid)
             and abs(f.Surface.MinorRadius-radius)<=TOL
             and abs(f.Surface.MajorRadius-R-radius)<=TOL
             and (f.Surface.Center-(center+normal*radius)).Length<=TOL]
    if not toroids:raise ValueError("The exact-radius toroidal face was not retained.")
    # Require tangent contact with both requested supports, not just a
    # geometrically valid fused body.
    tangent_plane=tangent_cylinder=False
    for e in result.Edges:
        fs=result.ancestorsOfType(e,Part.Face)
        if len(fs)!=2 or not any(any(f.isSame(t) for t in toroids) for f in fs):continue
        other=next((f for f in fs if not any(f.isSame(t) for t in toroids)),None)
        if other is None:continue
        if not all(abs(_normal(fs[0],p).dot(_normal(fs[1],p)))>1-1e-6
                   for p in _points(e)[1:-1]):continue
        tangent_plane |= isinstance(other.Surface,Part.Plane)
        tangent_cylinder |= isinstance(other.Surface,Part.Cylinder)
    if not (tangent_plane and tangent_cylinder):
        raise ValueError("The toroidal fillet is not tangent to both supports.")
    result.check(True)
    return result.Solids[0]


def concave_cylinder_fillet(source,edge,radius):
    """Return exact-radius solid or the original open shell with caps removed."""
    from .stitch import stitch_shapes,_inspect_shell
    from .edit import _fillet_source
    if len(source.Shells)!=1 or len(source.Solids)>1:
        raise ValueError("The analytic fallback requires one connected body.")
    # Reject other edge types before attempting any temporary caps.
    adjacent=source.ancestorsOfType(edge,Part.Face)
    if (not isinstance(edge.Curve,Part.Circle) or
            not any(isinstance(f.Surface,Part.Plane) for f in adjacent) or
            not any(isinstance(f.Surface,Part.Cylinder) for f in adjacent)):
        raise ValueError("The analytic fallback requires a circular plane-cylinder edge.")
    working=source.copy()
    work_edge=_edge_match(working,edge)
    if source.Solids:
        result=_torus_fillet(working,work_edge,radius)
    else:
        boundary=_naked(working)
        caps=[]
        for chain in Part.sortEdges(boundary):
            wire=Part.Wire(chain)
            if not wire.isClosed():raise ValueError("The shell has a non-closed opening.")
            cap=Part.Face(wire)
            if not isinstance(cap.Surface,Part.Plane) or not cap.isValid():
                raise ValueError("Only planar openings can be temporarily closed.")
            caps.append(cap)
        if not caps:raise ValueError("The open shell cannot be temporarily closed.")
        solid,free,_=stitch_shapes([working,*caps])
        if free or not solid.Solids:raise ValueError("Temporary closure failed.")
        solid.check(True)
        solid_edge=_edge_match(solid,work_edge)
        index=next(i+1 for i,e in enumerate(solid.Edges) if e.isSame(solid_edge))
        solid,names=_fillet_source(solid,["Edge"+str(index)])
        result=_torus_fillet(solid,solid.Edges[int(names[0][4:])-1],radius)
        faces=list(result.Faces)
        for cap in caps:
            matches=[f for f in faces if isinstance(f.Surface,Part.Plane)
                     and abs(f.Area-cap.Area)<=max(TOL,cap.Area*1e-8)
                     and abs(f.common(cap).Area-cap.Area)<=max(TOL,cap.Area*1e-8)]
            if len(matches)!=1:raise ValueError("A temporary cap was modified by the fillet.")
            faces=[f for f in faces if not f.isSame(matches[0])]
        result=Part.makeShell(faces)
        try:
            free=_inspect_shell(result,len(faces))
            result.check(True)
        except Exception:
            # Re-sew copied faces if the wrapper assigns a cylinder seam
            # incorrectly. Do not accept an invalid curve-on-surface.
            result,free,_=stitch_shapes(faces)
            result.check(True)
        if not free or result.Solids or not _same_boundary(boundary,_naked(result)):
            raise ValueError("The original shell openings did not survive.")
        # Restore the source side of the open shell using a shared,
        # unaffected face region.
        aligned=False
        for old in working.Faces:
            if aligned:break
            for new in result.Faces:
                if type(old.Surface)!=type(new.Surface):continue
                common=old.common(new)
                if common.Area<=TOL:continue
                if _normal(old,common.CenterOfMass).dot(_normal(new,common.CenterOfMass))<0:
                    result.reverse()
                aligned=True;break
        if not aligned:raise ValueError("The original shell orientation could not be restored.")
    if result.getTolerance(1)>max(1e-4,source.getTolerance(1)):
        raise ValueError("The fillet exceeded the source modeling tolerance.")
    result.check(True)
    return result

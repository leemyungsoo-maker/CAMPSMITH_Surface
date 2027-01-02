# SPDX-License-Identifier: LGPL-2.1-or-later
"""Rebuild inaccurate native Skin offset pcurves without moving the surfaces.

Some G1 spline joins are valid before offset, but OCCT's offset builder
returns incorrect 2-D edge representations and inflated tolerances.
Recover only compatible, single-wire offset/analytic faces from the actual
offset surfaces. Preserve the native offset distance and check the full BRep.
"""
import FreeCAD as App
import Part
from .precise_boundary import _pcurve_error
from .stitch import stitch_shapes

REPAIR_TOLERANCE=1e-4


def _fresh_edge(edge,budget):
    """Use the native shared vertex positions, not inconsistent spline ends."""
    curve=edge.Curve.copy();a,b=edge.FirstParameter,edge.LastParameter
    pts=[v.Point for v in edge.Vertexes]
    if len(pts)!=2 or edge.Degenerated:
        raise ValueError("Offset repair needs ordinary open trim edges.")
    p=min(pts,key=lambda v:(v-edge.valueAt(a)).Length)
    q=min(pts,key=lambda v:(v-edge.valueAt(b)).Length)
    error=max((p-edge.valueAt(a)).Length,(q-edge.valueAt(b)).Length)
    if error>1e-7:
        if error>min(10*budget,edge.getTolerance(1)*1.01):
            raise ValueError("Native offset vertex gap is too large for a bounded repair.")
        if isinstance(curve,Part.BSplineCurve):
            curve.segment(a,b);curve.setPole(1,p);curve.setPole(curve.NbPoles,q)
        elif isinstance(curve,Part.Line):
            curve=Part.LineSegment(p,q);a,b=curve.FirstParameter,curve.LastParameter
        else:
            raise ValueError("Cannot preserve an analytic edge with inconsistent vertices.")
    result=Part.Edge(curve,a,b)
    if result.Orientation!=edge.Orientation:result.reverse()
    return result


def _local_uv(surface,point,u,v):
    """Orthogonal projection initialized by the native (nearby) pcurve."""
    for _ in range(10):
        residual=point-surface.value(u,v)
        su,sv=surface.getDN(u,v,1,0),surface.getDN(u,v,0,1)
        a,b,d=su.dot(su),su.dot(sv),sv.dot(sv);det=a*d-b*b
        if det<=1e-15:raise ValueError("Singular offset surface at boundary.")
        y,z=residual.dot(su),residual.dot(sv)
        du,dv=(d*y-b*z)/det,(a*z-b*y)/det
        u+=du;v+=dv
        if max(abs(du),abs(dv))<1e-12:return u,v
    # An off-surface 3D approximation can reach a flat numerical minimum
    # without meeting the parameter step threshold. The caller checks the
    # actual 3D residual over the complete edge, including all samples.
    return u,v


def _projected_edge(face,original,edge,budget):
    entry=face.curveOnSurface(original)
    if entry is None:raise ValueError("Offset edge has no initial pcurve.")
    pc,a,b=entry;surface=face.Surface
    first,last=edge.FirstParameter,edge.LastParameter
    if last-first<=0:raise ValueError("Empty offset trim edge.")
    # Accurate independent interpolation, with the original edge's
    # parameter range; fewer samples may be lost again during sewing.
    for count in (192,384):
        ts=[first+(last-first)*i/count for i in range(count+1)]
        points=[]
        for t in ts:
            seed=pc.value(a+(b-a)*(t-first)/(last-first))
            u,v=_local_uv(surface,edge.valueAt(t),seed.x,seed.y)
            points.append(App.Base.Vector2d(u,v))
        curve=Part.Geom2d.BSplineCurve2d()
        curve.interpolate(Points=points,Parameters=ts,Tolerance=1e-10)
        error=0.
        for i in range(901):
            t=first+(last-first)*i/900
            uv=curve.value(t)
            error=max(error,(surface.value(uv.x,uv.y)-edge.valueAt(t)).Length)
        if error>budget*.3:continue
        output=curve.toShape(surface)
        if output.Orientation!=edge.Orientation:output.reverse()
        if output.getTolerance(1)>budget*.3:continue
        # The projected edges meet at common vertices to the measured
        # approximation precision. Keep the working tolerance bounded.
        output.limitTolerance(budget*.3)
        return output
    raise ValueError("Actual offset edge cannot be represented within the repair tolerance.")


def _rebuild_face(face,budget):
    if len(face.Wires)!=1:
        raise ValueError("Offset repair does not support multiple trim loops.")
    surface=face.Surface
    if not isinstance(surface,(Part.OffsetSurface,Part.Cylinder,Part.Plane)):
        raise ValueError("Offset repair cannot preserve this support surface type.")
    original=list(face.OuterWire.OrderedEdges)
    edges=[_fresh_edge(e,budget) for e in original]
    if isinstance(surface,Part.OffsetSurface):
        edges=[_projected_edge(face,old,e,budget) for old,e in zip(original,edges)]
    wire=Part.Wire(edges)
    if not wire.isClosed() or not wire.isValid():
        raise ValueError("Rebuilt offset boundary is not a valid closed wire.")
    result=Part.Face(surface,wire)
    if not result.isValid():result.fix(1e-7,1e-7,budget)
    if result.Orientation!=face.Orientation:result.reverse()
    if (not result.isValid() or len(result.Edges)!=len(face.Edges) or
        result.getTolerance(1)>budget or abs(result.Area-face.Area)>max(.001,face.Area*1e-4)):
        raise ValueError("Rebuilt offset face did not preserve geometry within tolerance.")
    # A bad pcurve after rebuilding will also be rejected by the final BOP.
    for edge in result.Edges:
        if not edge.Degenerated and _pcurve_error(result,edge,256)>budget:
            raise ValueError("Rebuilt offset pcurve exceeds tolerance.")
    return result


def repair_offset_result(source,result,tolerance):
    """Return (result, repaired).

    This is a narrowly scoped fallback. Do not change native offset results
    that have no excessive offset-surface pcurve error. Never silently
    accept an attempted repair that fails the final shape/tolerance checks.
    """
    budget=max(REPAIR_TOLERANCE,float(tolerance))
    if (result.getTolerance(1)<=budget or len(result.Shells)!=1 or
        len(result.Solids)>1 or result.ShapeType not in ("Shell","Solid") or
        not any(isinstance(f.Surface,Part.OffsetSurface) for f in result.Faces)):
        return result,False
    affected=[f for f in result.Faces if f.getTolerance(1)>budget]
    severe=False
    for face in affected:
        if not isinstance(face.Surface,Part.OffsetSurface):continue
        for edge in face.Edges:
            if not edge.Degenerated and _pcurve_error(face,edge,128)>budget:
                severe=True;break
        if severe:break
    if not severe:return result,False
    if source.getTolerance(1)>budget:
        raise ValueError("Source surface already exceeds the offset repair tolerance.")
    # An invalid source cannot be repaired implicitly by an offset command.
    source.check(True)
    faces=[_rebuild_face(f,budget) if f.getTolerance(1)>budget else f.copy()
           for f in result.Faces]
    repaired,free,_=stitch_shapes(faces,budget)
    if (len(repaired.Faces)!=len(result.Faces) or len(repaired.Solids)!=len(result.Solids)
        or repaired.ShapeType!=result.ShapeType or repaired.getTolerance(1)>budget
        or not repaired.isValid()):
        raise ValueError("Rebuilt offset did not preserve its topology or tolerance.")
    if result.Solids:
        if free or repaired.Volume<=0 or abs(repaired.Volume-result.Volume)>max(.001,result.Area*budget*2):
            raise ValueError("Rebuilt offset did not preserve the wall geometry.")
    else:
        from .patch import free_edge_indices
        if free!=len(free_edge_indices(result)):
            raise ValueError("Rebuilt offset changed the free boundaries.")
    for face in repaired.Faces:
        for edge in face.Edges:
            if not edge.Degenerated and _pcurve_error(face,edge,400)>budget:
                raise ValueError("Rebuilt offset still has an excessive curve-on-surface error.")
    repaired.check(True)
    return repaired,True

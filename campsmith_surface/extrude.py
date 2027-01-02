# SPDX-License-Identifier: LGPL-2.1-or-later
"""Planar or directional surface extrusion, with an optional planar start transition.

Line/circle boundaries retain analytic plane/cone/cylinder/torus geometry.
Other smooth planar curves use their exact NURBS base plus a checked fitted
normal field. Nothing is capped, and no source object is modified.
"""
import math
import FreeCAD as App
import Part
from .loft import profile_wire, normalize_refs, _world_shape
from .end_conditions import unit, plane_normal, distance
from .patch import _support, free_edge_indices, boundary_chain
from .stitch import _inspect_shell
from .trim_project import _direction, _planar

V=App.Vector
ANGLE_TOL=math.cos(math.radians(.1))
POSITION_TOL=1e-4
DIRECTIONS=("Normal","X","Y","Z","Selected")


def _single_face_loop(shape,names):
    """Return an unambiguous complete, free boundary wire on one face."""
    if not names or any(not n.startswith("Edge") or not n[4:].isdigit() for n in names):
        return None
    indices=[int(n[4:])-1 for n in names]
    if len(set(indices))!=len(indices) or not all(0<=i<len(shape.Edges) for i in indices):
        return None
    allowed=set(free_edge_indices(shape))
    if not all(i in allowed for i in indices):return None
    edges=[shape.Edges[i] for i in indices]
    matches=[]
    for face in shape.Faces:
        for loop in face.Wires:
            if (loop.isClosed() and len(loop.Edges)==len(edges) and
                    all(any(e.isSame(other) for other in loop.Edges) for e in edges)):
                matches.append((face,loop))
    return matches[0] if len(matches)==1 else None


def planar_profile_edge_names(obj,seed,tol=1e-5):
    """Expand only the connected coplanar subset of a picked free boundary.

    Curved picks determine their own plane. For a straight pick infer a
    unique plane from adjoining edges, preferring the largest connected
    coplanar subset. If equally plausible planes are present, preserve the
    straight chain rather than silently choosing a different face.
    """
    names=boundary_chain(obj,seed)
    if len(names)<=1 or not seed.startswith("Edge"):return names
    source=obj.Shape
    # The complete inner loop of one surface is a supported hole profile,
    # even when its constituent edges are not coplanar. Do not expand
    # ordinary outer boundaries (e.g. the other end of a swept profile).
    match=_single_face_loop(source,names)
    if match is not None and not match[1].isSame(match[0].OuterWire):
        return [seed]+[name for name in names if name!=seed]
    edges={n:source.Edges[int(n[4:])-1] for n in names}
    samples={n:[e.valueAt(e.FirstParameter+(e.LastParameter-e.FirstParameter)*i/16)
                for i in range(17)] for n,e in edges.items()}
    endpoints={n:[v.Point for v in e.Vertexes] for n,e in edges.items()}
    origin=samples[seed][0]
    base=max((p-origin for p in samples[seed]),key=lambda v:v.Length)
    if base.Length<tol:return [seed]
    line=unit(base)
    def fit(points):
        cross=max((line.cross(p-origin) for p in points),key=lambda v:v.Length)
        if cross.Length<=tol:return None
        n=unit(cross)
        if max(abs((p-origin).dot(n)) for p in points)>tol:return None
        return n
    def connected(allowed):
        seen={seed};todo=[seed]
        while todo:
            name=todo.pop()
            for other in allowed-seen:
                if any((a-b).Length<=tol for a in endpoints[name] for b in endpoints[other]):
                    seen.add(other);todo.append(other)
        return seen
    def group(n):
        return connected({name for name,ps in samples.items()
                          if max(abs((p-origin).dot(n)) for p in ps)<=tol})
    n=fit(samples[seed])
    if n is not None:
        selected=group(n)
    else:
        # A nonplanar seed is not a straight edge. Leave it picked so the
        # Extrude validation can present its ordinary nonplanar error.
        if max(line.cross(p-origin).Length for p in samples[seed])>tol:return [seed]
        candidates=set()
        for name,ps in samples.items():
            n=fit(samples[seed]+ps)
            if n is not None:candidates.add(frozenset(group(n)))
        if candidates:
            largest=max(map(len,candidates))
            best=[c for c in candidates if len(c)==largest]
            if len(best)==1:selected=set(best[0])
            else:selected=connected({name for name,ps in samples.items()
                                     if max(line.cross(p-origin).Length for p in ps)<=tol})
        else:
            selected=connected({name for name,ps in samples.items()
                                if max(line.cross(p-origin).Length for p in ps)<=tol})
    return [seed]+[name for name in names if name!=seed and name in selected]


def _tangent(e,u):
    return unit(e.tangentAt(u))*(-1 if e.Orientation=="Reversed" else 1)


def _start(e):
    return e.LastParameter if e.Orientation=="Reversed" else e.FirstParameter


def _end(e):
    return e.FirstParameter if e.Orientation=="Reversed" else e.LastParameter


def _axis(wire,obj,names):
    try:
        n=plane_normal(wire,obj)
    except ValueError:
        # A single straight surface edge has no unique profile plane. A
        # planar adjacent face provides an explicit geometrical plane.
        if len(wire.Edges)!=1 or not names or not obj.Shape.Faces:
            raise
        support=_support(obj,names[0],wire.Edges[0])
        plane=support.findPlane()
        if plane is None:raise ValueError("A straight edge needs a sketch plane or planar adjacent face.")
        n=unit(plane.Axis)
    if not obj.isDerivedFrom("Sketcher::SketchObject"):
        # Deterministic direction for an un-oriented geometric plane.
        dominant=max((n.x,n.y,n.z),key=abs)
        if dominant<0:n=-n
    return n


def _orientation(edges,n,closed):
    if not closed:return 1
    # Signed projected polygon area, retaining the actual ordered wire
    # traversal (including reversed edges). Inward/outward is independent
    # of the chosen extrusion direction.
    pts=[]
    for e in edges:
        a,b=_start(e),_end(e)
        pts.extend(e.valueAt(a+(b-a)*i/32) for i in range(32))
    origin=pts[0]
    area=sum((p-origin).cross(q-origin).dot(n) for p,q in zip(pts,pts[1:]+pts[:1]))
    if abs(area)<1e-10:raise ValueError("The closed profile has no usable planar area.")
    return 1 if area>0 else -1


def _smooth(edges,closed):
    pairs=list(zip(edges,edges[1:]))+([(edges[-1],edges[0])] if closed else [])
    return all(_tangent(a,_end(a)).dot(_tangent(b,_start(b)))>=ANGLE_TOL for a,b in pairs)


def _sew(faces,closed,edge_count):
    if len(faces)==1:
        shape=faces[0]
        if not shape.isValid():raise ValueError("Extrude produced an invalid face.")
        return shape
    shell=Part.makeShell(faces)
    if shell.ShapeType!="Shell":raise ValueError("Extrude could not join its surface faces.")
    free=_inspect_shell(shell,len(faces))
    if free==0 or (closed and free!=2*edge_count):
        raise ValueError("Extrude has an unexpected or disconnected boundary.")
    return shell


def _normal_check(shape):
    # All seams of a rounded tangent-connected extrusion must be G1:
    # longitudinal profile seams, circular-to-straight transition, and
    # the periodic seam of a rational spline.
    for edge in shape.Edges:
        fs=shape.ancestorsOfType(edge,Part.Face)
        if len(fs)!=2:continue
        for i in range(1,10):
            p=edge.valueAt(edge.FirstParameter+(edge.LastParameter-edge.FirstParameter)*i/10)
            a,b=[unit(f.normalAt(*f.Surface.parameter(p))) for f in fs]
            if abs(a.dot(b))<ANGLE_TOL:
                raise ValueError("Rounded extrusion failed the sampled G1 seam check (0.1 degrees).")


def _analytic_faces(e,n,axis,side,sections,radius):
    u=_start(e);p=e.valueAt(u);t=_tangent(e,u);out=t.cross(n)*side
    # Offset sections are represented by (outward offset, axial distance).
    def pt(dz):return p+out*dz[0]+axis*dz[1]
    paths=[]
    if radius:
        start,mid,join,end=sections
        paths.append(Part.Arc(pt(start),pt(mid),pt(join)).toShape())
    else:join,end=sections
    paths.append(Part.makeLine(pt(join),pt(end)))
    if isinstance(e.Curve,Part.Line):
        vector=e.valueAt(_end(e))-p
        return [f for path in paths for f in path.extrude(vector).Faces]
    circle=e.Curve
    radial=unit(p-circle.Center)
    if min(circle.Radius+out.dot(radial)*dz[0] for dz in sections)<=1e-7:
        raise ValueError("Inward taper collapses a circular profile segment.")
    spin=unit(radial.cross(t));angle=math.degrees(e.Length/circle.Radius)
    if abs(angle-360)<1e-7:angle=360.
    return [f for path in paths for f in path.revolve(circle.Center,spin,angle).Faces]


def _basis_matrix(ts,knots,mults,degree,weights):
    """Evaluate rational B-spline basis without SciPy (FreeCAD ships NumPy)."""
    import numpy as np
    seq=np.repeat(knots,mults);u=np.asarray(ts)[:,None]
    vals=((u>=seq[:-1]) & (u<seq[1:])).astype(float)
    for d in range(1,degree+1):
        count=len(seq)-d-1
        a=seq[d:d+count]-seq[:count]
        b=seq[d+1:d+1+count]-seq[1:1+count]
        left=np.divide(u-seq[:count],a,out=np.zeros((len(ts),count)),where=a!=0)
        right=np.divide(seq[d+1:d+1+count]-u,b,out=np.zeros((len(ts),count)),where=b!=0)
        vals=left*vals[:,:count]+right*vals[:,1:count+1]
    vals[np.asarray(ts)==knots[-1],:]=0
    vals[np.asarray(ts)==knots[-1],-1]=1
    vals*=np.asarray(weights)
    return vals/vals.sum(axis=1)[:,None]


def _normal_field(e,n,side,offsets):
    """Fit unit offset vectors in the exact profile's rational spline basis."""
    import numpy as np
    converted=e.toNurbs().Edges[0];c=converted.Curve
    lo,hi=converted.FirstParameter,converted.LastParameter
    if c.isPeriodic():c.setNotPeriodic()
    c.segment(lo,hi)
    c.increaseDegree(max(5,c.Degree))
    # The converted curve might have reversed parameterization; the source
    # edge's topological orientation determines the outward direction.
    sense=-1 if converted.Orientation=="Reversed" else 1
    def desired(u):
        return unit(c.tangent(u)[0]).cross(n)*(side*sense)
    tol=min(5e-6,POSITION_TOL/(2*max(1.,max(abs(x) for x in offsets))))
    for _ in range(9):
        knots=c.getKnots();mults=c.getMultiplicities();weights=c.getWeights();degree=c.Degree
        if c.NbPoles>320:break
        if mults[0]!=degree+1 or mults[-1]!=degree+1:
            raise ValueError("Cannot clamp the source spline for rounded extrusion.")
        ts=[knots[0]]+[a+(b-a)*j/(degree+2) for a,b in zip(knots,knots[1:]) for j in range(1,degree+3)]
        ts[-1]=knots[-1]
        mat=_basis_matrix(ts,knots,mults,degree,weights)
        values=np.array([tuple(desired(t)) for t in ts])
        first,last=values[0],values[-1]
        rhs=values-mat[:,0,None]*first-mat[:,-1,None]*last
        d=np.vstack([first,np.linalg.lstsq(mat[:,1:-1],rhs,rcond=None)[0],last])
        field=Part.BSplineCurve()
        vectors=[V(*map(float,v)) for v in d]
        field.buildFromPolesMultsKnots(vectors,mults,knots,False,degree,weights)
        bad=[]
        for a,b in zip(knots,knots[1:]):
            for i in range(17):
                t=a+(b-a)*i/16
                if (field.value(t)-desired(t)).Length>tol:
                    bad.append((a+b)/2);break
        if not bad:
            # Preserve the exact input contour, and reject fold-over at the
            # largest signed offset (including slight numerical tolerance).
            for a,b in zip(knots,knots[1:]):
                for i in range(1,9):
                    t=a+(b-a)*i/9
                    v=c.getD1(t)[1]
                    w=field.getD1(t)[1]
                    if any((v+w*x).dot(v)<=1e-8*v.dot(v) for x in (min(offsets),max(offsets))):
                        raise ValueError("Taper collapses or folds the offset curve.")
            return c,vectors
        for k in bad:c.insertKnot(k,1,1e-10)
    raise ValueError("Could not fit this spline's offset normals within the rounded extrusion tolerance.")


def _spline_faces(e,n,axis,side,sections,radius,theta,alpha,control,offsets):
    c,directions=_normal_field(e,n,side,offsets)
    uknots,umults,weights=c.getKnots(),c.getMultiplicities(),c.getWeights()
    def surface(rows,vweights):
        poles=[[p+d*x+axis*z for x,z in rows] for p,d in zip(c.getPoles(),directions)]
        vs=len(rows)
        s=Part.BSplineSurface()
        s.buildFromPolesMultsKnots(poles,umults,[vs,vs],uknots,[0.,1.],False,False,c.Degree,vs-1,
                                  [[w*v for v in vweights] for w in weights])
        return s.toShape()
    faces=[]
    if radius:
        start,mid,join,end=sections
        # Rational quadratic circular arc: the middle control point is
        # intersection of the first and last tangents, not an arc sample.
        faces.append(surface([start,control,join],[1.,math.cos((theta-alpha)/2),1.]))
    else:join,end=sections
    faces.append(surface([join,end],[1.,1.]))
    if e.isClosed():
        for face in faces:
            u0,u1,v0,v1=face.ParameterRange
            for i in range(11):
                v=v0+(v1-v0)*i/10
                if (face.valueAt(u0,v)-face.valueAt(u1,v)).Length>POSITION_TOL or abs(unit(face.normalAt(u0,v)).dot(unit(face.normalAt(u1,v))))<ANGLE_TOL:
                    raise ValueError("The closed spline extrusion failed its seam continuity check.")
    return faces


def _verify_source(wire,shape,n,require_g1):
    for edge in wire.Edges:
        for i in range(17):
            u=edge.FirstParameter+(edge.LastParameter-edge.FirstParameter)*i/16
            p=edge.valueAt(u)
            if distance(p,shape)>POSITION_TOL:raise ValueError("Extrude did not retain its source boundary.")
            if require_g1 and 0<i<16:
                expected=unit(edge.tangentAt(u)).cross(n)
                fs=[f for f in shape.Faces if distance(p,f)<POSITION_TOL]
                if not fs or any(abs(unit(f.normalAt(*f.Surface.parameter(p))).dot(expected))<ANGLE_TOL for f in fs):
                    raise ValueError("Start fillet is not tangent to the normal extrusion direction.")


def _source_tangent(obj,names,wire,shape):
    if not obj.Shape.Faces:return "Start tangent to normal extrusion"
    # Actual surface-edge support may be sloped. Do not claim G1 to it
    # simply because the generated fillet is tangent to the profile normal.
    from .segments import _check_g1
    try:
        supports=[_support(obj,name,_world_shape(obj,name)) for name in names if name]
        if not supports:return "Start tangency to source surface not verified"
        _check_g1(wire,Part.makeCompound(supports),shape,POSITION_TOL)
        return "G1 verified to source surface (sampled ≤ 0.5°)"
    except Exception:
        return "Source surface is not G1 with this normal extrusion; check direction/support"


def _start_angle(obj,names,edges,n,axis,side):
    """Infer a common starting slope from real adjacent support faces.

    For a sketch the start is the sketch normal. For surface edges, require
    a coherent support slope rather than creating a cosmetically smooth
    fillet that leaves a G0 kink against the preceding surface.
    """
    if not obj.Shape.Faces:return 0.
    if not names or any(not name for name in names):
        raise ValueError("Select actual surface edges for a tangent start fillet.")
    support_pairs=[(_world_shape(obj,name),_support(obj,name,_world_shape(obj,name))) for name in names]
    angles=[]
    for e in edges:
        for i in range(1,10):
            u=e.FirstParameter+(e.LastParameter-e.FirstParameter)*i/10
            p=e.valueAt(u);out=_tangent(e,u).cross(n)*side
            matches=[f for edge,f in support_pairs if distance(p,edge)<POSITION_TOL]
            if len(matches)!=1:raise ValueError("Cannot resolve the adjacent face for Start fillet.")
            face=matches[0];m=unit(face.normalAt(*face.Surface.parameter(p)))
            across=unit(axis*m.dot(out)-out*m.dot(axis))
            if abs(across.dot(axis))<1e-6:
                # A flat support has a horizontal tangent. Leave its trimmed
                # interior, not back across the existing face.
                eps=max(1e-4,min(.01,e.Length*1e-4))
                plus=distance(p+across*eps,face);minus=distance(p-across*eps,face)
                if abs(plus-minus)<eps*.1:
                    raise ValueError("Cannot determine the outward tangent of the planar support.")
                if plus<minus:across=-across
            elif across.dot(axis)<0:across=-across
            angles.append(math.atan2(across.dot(out),max(0.,across.dot(axis))))
    ref=sum(angles)/len(angles)
    if max(abs(a-ref) for a in angles)>math.radians(.05):
        raise ValueError("Start fillet needs a consistent support slope along the selected edges; use Loft for varying tangency.")
    return ref


def _directional_extrude(wire,axis,length):
    for e in wire.Edges:
        if isinstance(e.Curve,Part.Line) and abs(unit(e.tangentAt(e.FirstParameter)).dot(axis))>1-1e-12:
            raise ValueError("Extrusion direction is parallel to a profile edge.")
    shape=wire.extrude(axis*length)
    if shape.isNull() or not shape.isValid() or shape.Solids or len(shape.Faces)!=len(wire.Edges):
        raise ValueError("Direction does not create a valid open extrusion. Check for collapsed edges.")
    try:shape.check(True)
    except Exception as exc:raise ValueError("Directional extrusion has invalid or intersecting geometry.") from exc
    translated=wire.copy();translated.translate(axis*length)
    _verify_source(wire,shape,axis,False)
    _verify_source(translated,shape,axis,False)
    if wire.isClosed():
        groups=Part.sortEdges([shape.Edges[i] for i in free_edge_indices(shape)])
        if len(groups)!=2 or not all(Part.Wire(g).isClosed() for g in groups):
            raise ValueError("Directional extrusion did not retain two closed boundary loops.")
    return shape


def _face_center_normal(face):
    """Oriented normal at the closest point to the trimmed face's area centroid.

    The surface support can extend far beyond a trimmed button patch; use
    the bounded face for the closest-point search, never its UV midpoint.
    This yields one translation axis, not an offset along a varying normal.
    """
    plane=_planar(face)
    if plane is not None:return plane[1]
    message="Cannot determine a unique center normal for this face. Choose X, Y, Z or Selected direction."
    try:
        center=face.CenterOfMass;surface=face.Surface
        # OCCT can return just one arbitrary seam point for a rotational
        # surface whose centroid lies on its axis (e.g. a complete tube).
        # Such a radial direction is ambiguous even with one closest pair.
        tol=max(1e-7,min(POSITION_TOL,face.BoundBox.DiagonalLength*1e-8))
        if isinstance(surface,(Part.Cylinder,Part.Cone,Part.Toroid)):
            radial=center-surface.Center
            radial=radial-unit(surface.Axis)*radial.dot(unit(surface.Axis))
            if radial.Length<=tol:raise ValueError(message)
        elif isinstance(surface,Part.Sphere):
            if (center-surface.Center).Length<=tol:raise ValueError(message)
        _,pairs,supports=Part.Vertex(center).distToShape(face)
        normals=[]
        for (_,point),support in zip(pairs,supports):
            if not face.isInside(point,POSITION_TOL,True):
                raise ValueError(message)
            if support[3]=="Face":
                u,v=support[5]
            else:
                u,v=surface.parameter(point)
            if (face.valueAt(u,v)-point).Length>POSITION_TOL:
                raise ValueError(message)
            # normalAt is already aware of reversed face orientation.
            n=unit(face.normalAt(u,v))
            if not all(math.isfinite(x) for x in (n.x,n.y,n.z)):
                raise ValueError(message)
            normals.append(n)
        if not normals or any(n.dot(normals[0])<ANGLE_TOL for n in normals[1:]):
            raise ValueError(message)
        return normals[0]
    except Exception as exc:
        raise ValueError(message) from exc


def _edge_loop_center_normal(wire,obj,names):
    """Recover the enclosed portion of a single curved support for Normal.

    A trimmed hole has no selectable face at its center. Use the support
    surface's original parameter rectangle and split it by the selected
    complete boundary loop. Keep only a valid bounded face whose entire
    free perimeter coincides with that loop. The recovered face is
    temporary geometry for the direction, never added to the document.
    """
    message=("Normal needs a planar profile or a closed boundary loop on one surface face. "
             "For an incomplete or ambiguous nonplanar edge/curve choose X, Y, Z or Selected direction.")
    if not wire.isClosed() or not names or not obj.Shape.Faces:raise ValueError(message)
    try:
        match=_single_face_loop(_world_shape(obj,""),names)
        if match is None:raise ValueError(message)
        support,loop=match
        if loop.isSame(support.OuterWire) and len(support.Wires)==1:
            return _face_center_normal(support)
        from .trim_project import _trim_with_cutters
        rectangle=support.Surface.toShape(*support.ParameterRange)
        regions=_trim_with_cutters(rectangle,"Curves on surface",list(loop.Edges))
        candidates=[]
        for region in regions:
            if region.ShapeType!="Face" or not region.isValid() or region.Area<=0:continue
            edges=[region.Edges[i] for i in free_edge_indices(region)]
            if not edges:continue
            if abs(sum(e.Length for e in edges)-loop.Length)>POSITION_TOL*max(1,len(edges)):continue
            boundary=Part.makeCompound(edges)
            if any(distance(p,boundary)>POSITION_TOL for e in loop.Edges for p in e.discretize(33)):continue
            if any(distance(p,loop)>POSITION_TOL for e in edges for p in e.discretize(33)):continue
            candidates.append(region)
        if len(candidates)!=1:raise ValueError(message)
        face=candidates[0]
        # Use the adjacent face's orientation, not the arbitrary orientation
        # returned by the temporary split. Both sides of the button should
        # therefore agree even on a reversed shell.
        edge=loop.Edges[0];point=edge.valueAt((edge.FirstParameter+edge.LastParameter)*.5)
        a=unit(support.normalAt(*support.Surface.parameter(point)))
        b=unit(face.normalAt(*face.Surface.parameter(point)))
        if a.dot(b)<0:face.reverse()
        return _face_center_normal(face)
    except Exception as exc:
        raise ValueError(message) from exc


def build_extrude(profiles,length=10.,reverse=False,taper=0.,fillet_radius=0.,direction="Normal",direction_ref=None):
    """Return (open shape, geometry method, start-continuity information)."""
    if len(profiles)!=1:raise ValueError("Select one face, sketch or connected curve/edge profile.")
    obj,names=profiles[0]
    if not obj:raise ValueError("The source profile was deleted.")
    length,taper,radius=map(float,(length,taper,fillet_radius))
    if not all(map(math.isfinite,(length,taper,radius))) or length<=0 or abs(taper)>=89 or radius<0:
        raise ValueError("Use positive length, taper between -89 and 89 degrees, and nonnegative radius.")
    if direction not in DIRECTIONS:raise ValueError("Unknown extrusion direction.")
    # Face references belong to Extrude only; the loft/sweep profile
    # parser deliberately continues to reject faces.
    picked_face=None
    subnames=[name for name in names if name]
    if len(subnames)==1 and subnames[0].startswith("Face"):
        picked_face=_world_shape(obj,subnames[0])
    elif not subnames and len(obj.Shape.Faces)==1 and not obj.Shape.Solids:
        picked_face=_world_shape(obj,"Face1")
    elif any(name.startswith("Face") for name in subnames):
        raise ValueError("Select one face, or one connected curve/edge profile, not both.")
    if picked_face is not None:
        if picked_face.ShapeType!="Face" or not picked_face.isValid():
            raise ValueError("Select a valid surface face.")
        if abs(taper)>1e-10 or radius:
            raise ValueError("Face boundary extrusion requires zero taper and no start fillet. Select curve/edge profiles for taper.")
        if direction=="Normal":axis=_face_center_normal(picked_face)
        else:axis=_direction(direction,direction_ref,profiles)
        if reverse:axis=-axis
        # True face boundaries only (also inner/hole loops). Suppress
        # periodic seam and degenerated pole edges so they cannot create
        # artificial walls. Do not cap or modify the input face.
        edges=[picked_face.Edges[i] for i in free_edge_indices(picked_face)]
        if not edges:raise ValueError("The face has no extrudable boundary edges.")
        wires=[Part.Wire(group) for group in Part.sortEdges(edges)]
        if any(not wire.isValid() or not wire.isClosed() for wire in wires):
            raise ValueError("Face boundaries do not form separate closed loops; select the intended edges instead.")
        results=[_directional_extrude(wire,axis,length) for wire in wires]
        shape=results[0] if len(results)==1 else Part.Compound(results)
        if not shape.isValid():raise ValueError("Face boundary extrusion produced invalid geometry.")
        try:shape.check(True)
        except Exception as exc:raise ValueError("Extruded face boundaries intersect or are invalid.") from exc
        method="Face boundary extrusion ("+("center normal" if direction=="Normal" and _planar(picked_face) is None else direction)+")"
        return shape,method,"Open walls; no cap. G1 to source is not enforced."
    if direction!="Normal":
        if abs(taper)>1e-10 or radius:
            raise ValueError("Directional extrusion requires zero taper and no start fillet.")
        wire=profile_wire(obj,names)
        axis=_direction(direction,direction_ref,profiles)
        if reverse:axis=-axis
        shape=_directional_extrude(wire,axis,length)
        return shape,"Directional extrusion ("+direction+")","G1 to source is not enforced" if obj.Shape.Faces else "Straight directional extrusion"
    wire=profile_wire(obj,names)
    try:n=_axis(wire,obj,names)
    except ValueError:
        if abs(taper)>1e-10 or radius:
            raise ValueError("Curved boundary normal extrusion requires zero taper and no start fillet.")
        n=_edge_loop_center_normal(wire,obj,names)
        axis=-n if reverse else n
        return (_directional_extrude(wire,axis,length),"Curved boundary extrusion (center normal)",
                "Open walls; no cap. G1 to source is not enforced.")
    if radius and abs(taper)<1e-8:raise ValueError("Start fillet requires a nonzero taper angle.")
    axis=-n if reverse else n
    theta=math.radians(taper)
    if abs(theta)<1e-10:
        shape=wire.extrude(axis*length)
        if not shape.Faces or shape.Solids or not shape.isValid():raise ValueError("Normal extrusion failed.")
        return shape,"Normal extrusion",_source_tangent(obj,names,wire,shape)
    edges=list(wire.OrderedEdges);closed=wire.isClosed()
    side=_orientation(edges,n,closed)
    smooth=_smooth(edges,closed)
    if radius and not smooth:
        raise ValueError("Start fillet requires a tangent-connected profile (e.g. circle, slot or smooth spline).")
    alpha=0.;control=None
    if radius:
        alpha=_start_angle(obj,names,edges,n,axis,side)
        delta=theta-alpha
        if abs(delta)<math.radians(.001):
            raise ValueError("The existing slope already matches the requested taper; no start fillet is needed.")
        sign=1 if delta>0 else -1
        def arc_point(a):
            return (sign*radius*(math.cos(alpha)-math.cos(a)),
                    sign*radius*(math.sin(a)-math.sin(alpha)))
        d,z=arc_point(theta)
        if length-z<=1e-7:raise ValueError("Fillet radius is too large for the extrusion length and taper.")
        end=(d+(length-z)*math.tan(theta),length)
        sections=[(0.,0.),arc_point((theta+alpha)/2),(d,z),end]
        l=radius*math.tan(abs(delta)/2)
        control=(l*math.sin(alpha),l*math.cos(alpha))
        extremes=[x for x,_ in sections]+([arc_point(0.)[0]] if alpha*theta<0 else [])
    else:
        sections=[(0.,0.),(length*math.tan(theta),length)]
        extremes=[x for x,_ in sections]
    if closed:
        start_face=Part.Face(wire)
        if not start_face.isValid():raise ValueError("The planar profile is self-intersecting or invalid.")
    if not smooth:
        if not closed:raise ValueError("Taper on sharp-cornered open profiles is not supported; use separate smooth chains.")
        offset=wire.makeOffset2D(sections[-1][0],2,False,False)
        if offset.ShapeType!="Wire" or not offset.isClosed() or not offset.isValid() or len(offset.Edges)!=len(edges):
            raise ValueError("Taper offset changes the profile topology or collapses.")
        offset.translate(axis*length)
        shape=Part.makeLoft([wire,offset],False,True)
        method="Native offset / ruled taper"
    else:
        faces=[];analytic=True
        for e in edges:
            if isinstance(e.Curve,(Part.Line,Part.Circle)):
                if isinstance(e.Curve,Part.Circle):
                    p=e.valueAt(_start(e));out=_tangent(e,_start(e)).cross(n)*side
                    radial=unit(p-e.Curve.Center)
                    if min(e.Curve.Radius+out.dot(radial)*d for d in extremes)<=1e-7:
                        raise ValueError("Taper collapses a circular profile segment.")
                faces.extend(_analytic_faces(e,n,axis,side,sections,radius))
            else:
                analytic=False
                faces.extend(_spline_faces(e,n,axis,side,sections,radius,theta,alpha,control,extremes))
        shape=_sew(faces,closed,len(edges))
        method="Analytic line/arc" if analytic else "Exact NURBS profile / fitted normal field"
        method+=" + start fillet" if radius else " taper"
        _normal_check(shape)
    if shape.isNull() or not shape.isValid() or not shape.Faces or shape.Solids:
        raise ValueError("Extrude did not create a valid open surface.")
    _verify_source(wire,shape,n,bool(radius) and not obj.Shape.Faces)
    if closed:
        free=[shape.Edges[i] for i in free_edge_indices(shape)]
        groups=Part.sortEdges(free)
        if len(groups)!=2:raise ValueError("Closed-profile extrusion must have two open boundary loops.")
        end_groups=[g for g in groups if all(abs((e.CenterOfMass-wire.CenterOfMass).dot(axis)-length)<POSITION_TOL for e in g)]
        if len(end_groups)!=1:raise ValueError("Could not verify the end profile of the extrusion.")
        end_wire=Part.Wire(end_groups[0]);end_face=Part.Face(end_wire)
        if not end_wire.isClosed() or not end_face.isValid():
            raise ValueError("Taper creates an invalid or self-intersecting end profile.")
        d=sections[-1][0]
        if (d>POSITION_TOL and end_face.Area<=start_face.Area) or (d<-POSITION_TOL and end_face.Area>=start_face.Area):
            raise ValueError("The offset end profile collapsed or moved in the wrong direction.")
    continuity=_source_tangent(obj,names,wire,shape) if radius else "No start fillet (taper begins at profile)"
    if radius and obj.Shape.Faces and not continuity.startswith("G1 verified"):
        raise ValueError("Start fillet failed G1 verification against the selected surface edges.")
    return shape,method,continuity


class SurfaceExtrude:
    def __init__(self,obj):
        obj.addProperty("App::PropertyLinkSubList","Profile","Extrude","One face, sketch or connected curve/edge group.")
        obj.addProperty("App::PropertyLength","Length","Extrude","Axial distance from the original profile.")
        obj.Length=10.
        obj.addProperty("App::PropertyBool","Reversed","Extrude","Reverse extrusion direction.")
        obj.addProperty("App::PropertyFloatConstraint","TaperAngle","Extrude","Degrees; positive expands a closed profile.")
        obj.TaperAngle=(0.,-88.9,88.9,.1)
        obj.addProperty("App::PropertyLength","FilletRadius","Extrude","Optional circular start transition; zero disables.")
        obj.FilletRadius=0.
        for name in ("GeometryMethod","StartContinuity","StatusMessage"):
            obj.addProperty("App::PropertyString",name,"Extrude result");obj.setEditorMode(name,1)
        self._direction_properties(obj)
        obj.Proxy=self

    def _direction_properties(self,obj):
        if "Direction" not in obj.PropertiesList:
            obj.addProperty("App::PropertyEnumeration","Direction","Extrude","Normal to planar profile or face center, world axis or selected direction.")
            obj.Direction=list(DIRECTIONS);obj.Direction="Normal"
        if "DirectionReference" not in obj.PropertiesList:
            obj.addProperty("App::PropertyLinkSubGlobal","DirectionReference","Extrude","Straight edge, axis, planar face or datum plane.")

    def onDocumentRestored(self,obj):
        self._direction_properties(obj)

    def execute(self,obj):
        try:
            obj.Shape,obj.GeometryMethod,obj.StartContinuity=build_extrude(obj.Profile,obj.Length.Value,obj.Reversed,obj.TaperAngle,obj.FilletRadius.Value,str(obj.Direction),obj.DirectionReference)
            obj.StatusMessage="OK"
        except Exception as exc:
            obj.Shape=Part.Shape();obj.GeometryMethod="";obj.StartContinuity="";obj.StatusMessage=str(exc)
            raise RuntimeError("Campsmith Surface Extrude: "+str(exc)) from exc

    def dumps(self):return None
    def loads(self,state):pass


def create_extrude(doc,refs=()):
    obj=doc.addObject("Part::FeaturePython","CampsmithExtrude")
    obj.Label="Surface Extrude";SurfaceExtrude(obj);obj.Profile=normalize_refs(refs)
    return obj

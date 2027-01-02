# SPDX-License-Identifier: LGPL-2.1-or-later
"""Exact semicircular cap for a constant-width, extruded capsule or circular rim.

OCCT's simultaneous exact-limit fillets can fail on spline/offset supports.
Recover only verified analytic annular geometry, never an approximate cap.
"""
import math
import FreeCAD as App
import Part
from .full_round import _unit, _same, _g1, _single_body

TOL = 1e-5


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _points(edge, count=25):
    return [edge.valueAt(edge.FirstParameter+(edge.LastParameter-edge.FirstParameter)*i/(count-1))
            for i in range(count)]


def _ends(edge):
    return edge.valueAt(edge.FirstParameter), edge.valueAt(edge.LastParameter)


def _same_curve(a, b):
    if abs(a.Length-b.Length)>TOL:
        return False
    return all(Part.Vertex(p).distToShape(y)[0]<=TOL
               for x,y in ((a,b),(b,a)) for p in _points(x))


def _line(e):
    a,b=_ends(e)
    return (b-a).Length>TOL and abs(e.Length-(b-a).Length)<=TOL and all(
        (p-a).cross(_unit(b-a)).Length<=TOL for p in _points(e))


def _paired(e,f,radius):
    a,b=_ends(e); c,d=_ends(f)
    if (a-c).Length+(b-d).Length>(a-d).Length+(b-c).Length:
        c,d=d,c
    _require(max(abs((a-c).Length-2*radius),abs((b-d).Length-2*radius))<=TOL,
             "Rim width is not constant.")
    return (a+c)*.5,(b+d)*.5


def _shift(shape, delta):
    out=shape.copy()
    out.translate(delta)
    return out


def _plane_height(point, origin, normal):
    return (point-origin).dot(normal)


def _flat_on(face, origin, normal):
    return face.findPlane(TOL) is not None and all(
        abs(_plane_height(p,origin,normal))<=TOL
        for edge in face.Edges for p in _points(edge,9))


def _side_face_verified(face, edge, origin, normal, depth):
    """Check the entire regular wall patch against its analytic extrusion."""
    expected=edge.extrude(-normal*depth).Faces[0]
    # Surface-area integration of rational/offset supports has a separate
    # numerical error; keep the actual boundary/point distance at TOL.
    _require(abs(expected.Area-face.Area)<=max(TOL,expected.Area*1e-6),
             "Rim wall is not a constant-section extrusion.")
    for a,b in ((face,expected),(expected,face)):
        _require(len(a.Edges)==len(b.Edges)==4 and
                 all(any(_same_curve(e,f) for f in b.Edges) for e in a.Edges),
                 "Rim wall boundaries differ from a straight extrusion.")
        u0,u1,v0,v1=a.ParameterRange
        for i in range(1,8):
            for j in range(1,8):
                q=a.valueAt(u0+(u1-u0)*i/8,v0+(v1-v0)*j/8)
                _require(Part.Vertex(q).distToShape(b)[0]<=TOL,
                         "Rim wall has non-extruded geometry.")


def capsule_rim(source, middle, radius):
    """Round a connected planar capsule or circular band, or reject safely."""
    _require(len(source.Solids)==1 and source.Volume>0 and middle.findPlane(TOL) is not None,
             "Not a planar solid rim.")
    origin=middle.CenterOfMass
    normal=_unit(middle.normalAt(*middle.Surface.parameter(origin)))
    planar=[f for f in source.Faces if _flat_on(f,origin,normal)]
    band=[middle]
    for f in band:
        for edge in f.Edges:
            for neighbor in source.ancestorsOfType(edge,Part.Face):
                if any(_same(neighbor,p) for p in planar) and not any(_same(neighbor,p) for p in band):
                    band.append(neighbor)
    records=[]
    for f in band:
        boundary=[]
        for edge in f.Edges:
            adjacent=source.ancestorsOfType(edge,Part.Face)
            other=[a for a in adjacent if not any(_same(a,p) for p in band)]
            if other:
                _require(len(other)==1,"Non-manifold rim.")
                boundary.append((edge,other[0]))
        _require(len(boundary)==2 and len(f.Edges)==4,"Not a segmented annular rim.")
        a,b=_paired(boundary[0][0],boundary[1][0],radius)
        records.append((boundary,a,b,all(_line(e) for e,_ in boundary)))
    straights=[rec for rec in records if rec[3]]
    circular=not straights
    if circular:
        _require(len(records)>=3,"Not a segmented circular rim.")
        # Each segment of the band has concentric inner/outer arcs. Derive
        # the common circle from an actual edge, not a fit to the whole model.
        boundary,a,b,_=max(records,key=lambda rec:rec[0][0][0].Length)
        e=boundary[0][0]
        pts=_points(e,3)
        circle=Part.Arc(*pts).toShape().Curve
        c0=c1=circle.Center
        major=((a-c0).Length+(b-c0).Length)*.5
        length=0.
        _require(major>radius+TOL and abs(_plane_height(c0,origin,normal))<=TOL,
                 "Invalid circular rim center or radius.")
    else:
        _require(len(straights)==2 and len(records)>=4,
                 "Not a stadium/capsule rim.")
        _,p0,p1,_=straights[0]
        _,p2,p3,_=straights[1]
        axis=_unit(p1-p0)
        if (p2-p0).Length>(p3-p0).Length:
            p2,p3=p3,p2
        length=(p1-p0).Length
        across=p0-p2
        major=across.Length*.5
        lateral=_unit(across)
        _require(major>radius+TOL and abs(axis.dot(lateral))*length<=TOL and
                 abs(normal.dot(lateral))*major<=TOL and
                 (p3-p2-(p1-p0)).Length<=TOL,
                 "Rim is not a parallel, constant-radius capsule.")
        # Orthogonalize the basis without changing verified dimensions.
        axis=_unit(axis-normal*axis.dot(normal))
        lateral=_unit(lateral-axis*lateral.dot(axis)-normal*lateral.dot(normal))
        c0=(p0+p2)*.5
        c1=c0+axis*length
    segments=[]
    sides=[]
    depths=[]
    for boundary,a,b,isline in records:
        if isline:
            sign=1 if ((a+b)*.5-c0).dot(lateral)>0 else -1
            f0=c0+lateral*(sign*major);f1=c1+lateral*(sign*major)
            path=Part.makeLine(f0,f1)
            profiles=[Part.makeLine(c0+lateral*(sign*r),c1+lateral*(sign*r))
                      for r in (major-radius,major+radius)]
        else:
            midpoint=sum((e.valueAt((e.FirstParameter+e.LastParameter)*.5)
                          for e,_ in boundary),App.Vector())*.5
            center=min((c0,c1),key=lambda c:(midpoint-c).Length)
            def radial(q):
                delta=q-center
                return _unit(delta-normal*delta.dot(normal))
            va,vb,vm=map(radial,(a,b,midpoint))
            if not circular:
                direction=-axis if center==c0 else axis
                _require(min(va.dot(direction),vb.dot(direction),vm.dot(direction))>=-TOL/major,
                         "Rim end is not a semicircle.")
            def arc(r):
                return Part.Arc(center+va*r,center+vm*r,center+vb*r).toShape()
            path=arc(major)
            profiles=[arc(major-radius),arc(major+radius)]
        segments.append(path)
        for actual,side in boundary:
            matches=[e for e in profiles if _same_curve(actual,e)]
            _require(len(matches)==1,"Rim curve is not exactly circular or straight.")
            _require(not any(_same(side,s) for s,_ in sides),"Rim wall is not separately segmented.")
            depth=max(-_plane_height(v.Point,origin,normal) for v in side.Vertexes)
            _require(depth>radius+TOL,"Not enough straight wall for the full round.")
            depths.append(depth)
            sides.append((side,matches[0]))
    _require(max(depths)-min(depths)<=TOL,"Rim wall depths are not equal.")
    depth=sum(depths)/len(depths)
    for face,edge in sides:
        _side_face_verified(face,edge,origin,normal,depth)
    # Sort the connected centerline; prefer starting at a straight segment.
    # The profile lies in the normal plane at the actual first endpoint.
    first=next((e for e in segments if _line(e)),segments[0])
    ordered=Part.sortEdges([first]+[e for e in segments if not e.isSame(first)])
    _require(len(ordered)==1,"Rim centerline is disconnected.")
    path=Part.Wire(ordered[0])
    _require(path.isClosed() and path.isValid() and
             abs(path.Length-(2*length+2*math.pi*major))<=TOL,
             "Rim centerline is not a closed circle or stadium.")
    path=_shift(path,-normal*radius)
    start=path.Vertexes[0].Point
    center=min((c0,c1),key=lambda c:(start+normal*radius-c).Length)
    radial=_unit(start+normal*radius-center)
    a=start-radial*radius;b=start+radial*radius
    profile=Part.Wire([Part.Arc(a,start+normal*radius,b).toShape(),Part.makeLine(b,a)])
    cap=path.makePipeShell([profile],True,False)
    _require(cap.isValid() and len(cap.Solids)==1 and
             abs(cap.Volume-path.Length*math.pi*radius**2/2)<=max(TOL,cap.Volume*1e-7),
             "Exact semicircular sweep failed.")
    cap.check(True)
    cap_faces=[f for f in cap.Faces if not _flat_on(f,origin-normal*radius,normal)]
    _require(len(cap_faces)==len(segments) and all(
        (isinstance(f.Surface,Part.Cylinder) and abs(f.Surface.Radius-radius)<=TOL) or
        (isinstance(f.Surface,Part.Toroid) and abs(f.Surface.MinorRadius-radius)<=TOL)
        for f in cap_faces),"Swept cap is not analytically round.")
    retained=[f for f in source.Faces if not any(_same(f,g) for g in band) and
              not any(_same(f,g) for g,_ in sides)]
    walls=[_shift(e,-normal*depth).extrude(normal*(depth-radius)).Faces[0] for _,e in sides]
    from .stitch import stitch_shapes
    result,free,_=stitch_shapes(retained+walls+cap_faces,TOL)
    _require(free==0 and result.isValid() and len(result.Solids)==1 and
             result.getTolerance(1)<=max(2*TOL,source.getTolerance(1)),
             "Rim sewing failed or exceeded tolerance.")
    # The whole original band must be removed, not left at a smaller radius.
    removed=path.Length*radius**2*(2-math.pi/2)
    _require(abs(source.Volume-result.Volume-removed)<=max(.002,source.Volume*1e-7),
             "Unexpected volume change in Full Round.")
    rounded=[f for f in result.Faces if _plane_height(f.CenterOfMass,origin,normal)>-radius+TOL
             and any(abs(f.Area-g.Area)<=max(TOL,g.Area*1e-7) and
                     (f.CenterOfMass-g.CenterOfMass).Length<=TOL for g in cap_faces)]
    _require(len(rounded)==len(cap_faces),"Could not identify all sewn round faces.")
    for e in result.Edges:
        adj=result.ancestorsOfType(e,Part.Face)
        if any(_same(f,g) for f in adj for g in rounded):
            _require(len(adj)==2,"Open cap seam.")
            _g1(e,*adj)
    result.check(True)
    return _single_body(result)

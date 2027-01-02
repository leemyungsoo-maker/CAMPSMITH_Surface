# SPDX-License-Identifier: LGPL-2.1-or-later
"""Parametric uncapped Surface Sweep and Revolve using native OCCT geometry."""
import math
import FreeCAD as App
import Part
from .loft import _world_shape, normalize_refs, profile_wire
from .end_conditions import unit, distance

V=App.Vector
ORIENTATIONS=("Minimum twist","Frenet")
TRANSITIONS=("Transformed","Right corner","Round corner")
AXES=("X","Y","Z","Selected axis")
GUIDE_MODES=("Orientation","Contact on border")


def single_wire(refs):
    if not refs:raise ValueError("Select a connected curve or wire.")
    edges=[]
    for obj,names in refs:
        if not obj:raise ValueError("A source curve was deleted.")
        edges.extend(profile_wire(obj,names).Edges)
    groups=Part.sortEdges(edges)
    if len(groups)!=1:raise ValueError("Select one connected wire.")
    wire=Part.Wire(groups[0])
    if not wire.isValid() or len(wire.Edges)!=len(edges):raise ValueError("Invalid or branched wire.")
    return wire


def checked_surface(shape):
    if shape.isNull() or not shape.Faces or shape.Solids or not shape.isValid():
        raise ValueError("Operation did not produce a valid surface or shell.")
    return shape


STATION_TOL=1e-4


def _section_points(section):
    return [p for edge in section.Edges for p in edge.discretize(9)]


def _fits_plane(section,plane,tol=STATION_TOL):
    n=unit(plane.Axis)
    return all(abs((p-plane.Position).dot(n))<=tol for p in _section_points(section))


def _linear_section(section):
    points=_section_points(section)
    a=points[0];b=max(points,key=lambda p:(p-a).Length)
    if (b-a).Length<=1e-7:return False
    axis=unit(b-a)
    return all((p-a).cross(axis).Length<=STATION_TOL for p in points)


def sweep_sections(refs,with_planes=False):
    """Gather connected sections and, when requested, their sketch planes.

    A line has no unique geometric plane. Keep the originating sketch's
    actual placement so offset straight open profiles are not misclassified
    as nonplanar or required to intersect the path itself.
    """
    if not refs:raise ValueError("Select at least one profile.")
    edges=[];owners=[]
    for obj,names in refs:
        if not obj:raise ValueError("A source profile was deleted.")
        for name in names or [""]:
            shape=_world_shape(obj,name)
            if shape.Faces or not shape.Edges:raise ValueError("Select profile curves or edges, not faces.")
            for e in shape.Edges:
                if not any(e.isSame(f) for f in edges):
                    edges.append(e);owners.append(obj)
    groups=Part.sortEdges(edges);wires=[];planes=[]
    for group in groups:
        ends=[e.valueAt(u) for e in group for u in (e.FirstParameter,e.LastParameter)]
        if any(sum((p-q).Length<1e-6 for q in ends)>2 for p in ends):
            raise ValueError("Profile edges form a branched section.")
        w=Part.Wire(group)
        if not w.isValid() or len(w.Edges)!=len(group):raise ValueError("Invalid connected section.")
        wires.append(w)
        if with_planes:
            plane=None
            sources=list(dict.fromkeys(o for e,o in zip(edges,owners) if any(e.isSame(g) for g in group)))
            for obj in sources:
                if not obj.isDerivedFrom("Sketcher::SketchObject"):continue
                placement=obj.getGlobalPlacement() if hasattr(obj,"getGlobalPlacement") else obj.Placement
                candidate=Part.Plane(placement.Base,placement.Rotation.multVec(V(0,0,1)))
                if _fits_plane(w,candidate):
                    if plane is not None and abs(unit(plane.Axis).dot(unit(candidate.Axis)))<1-1e-9:
                        # A line shared by different sketch planes has no
                        # unambiguous hint; defer to the spine.
                        plane=None;break
                    plane=candidate
            if plane is None and not _linear_section(w):plane=w.findPlane()
            planes.append(plane)
    if not wires or sum(len(w.Edges) for w in wires)!=len(edges):raise ValueError("Could not retain all profile edges.")
    return (wires,planes) if with_planes else wires


def _unique_points(points,tol=STATION_TOL):
    unique=[]
    for q in points:
        if not any((p-q).Length<=tol for p in unique):unique.append(q)
    return unique


def _plane_intersections(plane,spine):
    tol=STATION_TOL
    n=unit(plane.Axis);c=spine.BoundBox.Center
    c=c-n*((c-plane.Position).dot(n))
    x=unit(n.cross(V(0,0,1) if abs(n.z)<.9 else V(0,1,0)));y=n.cross(x)
    r=max(1.,spine.BoundBox.DiagonalLength)*2
    cutter=Part.makePlane(2*r,2*r,c-x*r-y*r,n,x)
    hit=spine.section(cutter)
    if hit.Edges:raise ValueError("A path segment lies in a profile plane; the section station is ambiguous.")
    points=[v.Point for v in hit.Vertexes]
    points.extend(v.Point for v in spine.OrderedVertexes if abs((v.Point-plane.Position).dot(n))<=tol)
    return _unique_points(points)


def _plane_station(plane,spine):
    unique=_plane_intersections(plane,spine)
    if len(unique)!=1:raise ValueError("Each profile must meet the path at exactly one station (check its plane and path).")
    return unique[0]


def _transverse_start_plane(section,spine,start):
    edge=spine.OrderedEdges[0]
    a,b=edge.FirstParameter,edge.LastParameter
    t=a if (edge.valueAt(a)-start).Length<=(edge.valueAt(b)-start).Length else b
    plane=Part.Plane(start,unit(edge.tangentAt(t)))
    return plane if _fits_plane(section,plane) else None


def _offset_line_station(section,spine):
    """Infer a transverse station only for an unambiguous straight wire."""
    _,pairs,_=spine.distToShape(section)
    points=_unique_points([q for q,_ in pairs])
    if len(points)!=1:return None
    q=points[0];planes=[]
    for edge in spine.Edges:
        if distance(q,edge)>STATION_TOL:continue
        try:
            t=edge.Curve.parameter(q)
            t=max(edge.FirstParameter,min(edge.LastParameter,t))
            candidate=Part.Plane(q,unit(edge.tangentAt(t)))
            if not _fits_plane(section,candidate):return None
            if planes and abs(unit(planes[0].Axis).dot(unit(candidate.Axis)))<1-1e-9:return None
            planes.append(candidate)
        except Exception:return None
    if not planes:return None
    try:
        points=_plane_intersections(planes[0],spine)
        if not spine.isClosed() and len(points)!=1:return None
    except ValueError:return None
    return q if any((p-q).Length<=STATION_TOL for p in points) else None


def _station(section,spine,plane=None):
    """Find a unique path station, using the profile plane when known."""
    if plane is not None:return _plane_station(plane,spine)
    hit=spine.section(section)
    if hit.Edges:raise ValueError("A nonplanar profile overlaps the path.")
    points=[v.Point for v in hit.Vertexes]
    points.extend(v.Point for v in spine.OrderedVertexes if distance(v.Point,section)<=STATION_TOL)
    unique=_unique_points(points)
    if not unique and _linear_section(section):
        station=_offset_line_station(section,spine)
        if station is not None:return station
    if len(unique)!=1:raise ValueError("Each profile must meet the path at exactly one station (check its plane and path).")
    return unique[0]


def _closed_path_station(section,spine,plane):
    """Choose the actual contact, or the unique closest planar crossing."""
    start=spine.OrderedVertexes[0].Point
    hit=spine.section(section)
    if hit.Edges:
        raise ValueError("The profile overlaps the closed path; choose an unambiguous section.")
    contacts=_unique_points([v.Point for v in hit.Vertexes]+
                           [v.Point for v in spine.OrderedVertexes if distance(v.Point,section)<=STATION_TOL])
    if len(contacts)==1:return contacts[0]
    if len(contacts)>1:
        if any((p-start).Length<=STATION_TOL for p in contacts):return start
        raise ValueError("The profile meets the closed path more than once. Place it at one unambiguous station.")
    if plane is not None:
        candidates=_plane_intersections(plane,spine)
        if candidates:
            ranked=sorted((distance(q,section),i,q) for i,q in enumerate(candidates))
            if len(ranked)==1 or ranked[1][0]-ranked[0][0]>STATION_TOL:return ranked[0][2]
            # Preserve an existing unambiguous topological seam if equal
            # distances make geometry alone insufficient to choose one.
            if any((q-start).Length<=STATION_TOL and d-ranked[0][0]<=STATION_TOL for d,_,q in ranked):return start
            raise ValueError("Several closed-path crossings are equally close to the profile. Move it nearer the intended start.")
    elif _linear_section(section):
        q=_offset_line_station(section,spine)
        if q is not None:return q
    raise ValueError("Place the profile at a unique closed-path station, in its section plane or touching the path.")


def _edge_start(edge):
    return edge.valueAt(edge.LastParameter if edge.Orientation=="Reversed" else edge.FirstParameter)


def _rebase_closed_path(spine,point):
    """Rotate edge order, splitting the exact containing edge if necessary.

    Do not move or edit the linked path. The new topological seam is only
    used by the native sweep builder; the original path remains unchanged.
    """
    edges=list(spine.OrderedEdges)
    start=spine.OrderedVertexes[0].Point
    if (start-point).Length<=STATION_TOL:return spine
    candidates=[i for i,e in enumerate(edges) if (_edge_start(e)-point).Length<=STATION_TOL]
    if len(candidates)==1:
        i=candidates[0];ordered=edges[i:]+edges[:i]
    else:
        matches=[i for i,e in enumerate(edges) if distance(point,e)<=STATION_TOL]
        if len(matches)!=1:raise ValueError("Cannot resolve a unique edge for the closed-path start.")
        i=matches[0];e=edges[i];curve=e.Curve
        t=curve.parameter(point);a,b=e.FirstParameter,e.LastParameter
        if not a<t<b or (e.valueAt(t)-point).Length>STATION_TOL:
            raise ValueError("Cannot split the closed path at the profile.")
        lo=curve.toShape(a,t);hi=curve.toShape(t,b)
        if e.Orientation=="Reversed":
            lo.reverse();hi.reverse();first,last=lo,hi
        else:first,last=hi,lo
        ordered=[first]+edges[i+1:]+edges[:i]+[last]
    w=Part.Wire(ordered)
    if (not w.isValid() or not w.isClosed() or
        (w.OrderedVertexes[0].Point-point).Length>STATION_TOL or
        abs(w.Length-spine.Length)>max(STATION_TOL,spine.Length*1e-8)):
        raise ValueError("Could not relocate the closed-path start without changing its geometry.")
    return w


def _start_section_error(section,plane,spine):
    """Test the existing start-plane rule at the supplied wire direction."""
    start=spine.OrderedVertexes[0].Point
    linear=_linear_section(section)
    if plane is None and linear:plane=_transverse_start_plane(section,spine,start)
    if plane is not None:
        if abs((start-plane.Position).dot(unit(plane.Axis)))>STATION_TOL:
            return "Place the section on the start plane of the path."
    elif distance(start,section)>STATION_TOL:
        if linear:
            return "An offset straight section needs its sketch plane at the path start, or a transverse line in the start plane."
        return "A nonplanar section must touch the start of the path."
    return None


def _reverse_wire(wire):
    result=wire.copy()
    result.reverse()
    return result


def make_sweep(profile,path,orientation=ORIENTATIONS[0],transition=TRANSITIONS[0],
               correction=False,guide=None,guide_mode=GUIDE_MODES[0]):
    sections,planes=sweep_sections(profile,with_planes=True)
    return _make_sweep_wires(sections,single_wire(path),orientation,transition,correction,
                             single_wire(guide) if guide else None,guide_mode,planes)


def _make_sweep_wires(sections,spine,orientation,transition,correction,rail,guide_mode,planes=None,prefer_contact=True):
    if not sections or any(s.isNull() for s in sections) or spine.Length<1e-7:raise ValueError("Empty section or path.")
    if orientation not in ORIENTATIONS or transition not in TRANSITIONS:raise ValueError("Invalid sweep options.")
    start=spine.OrderedVertexes[0].Point
    if planes is None:planes=[None if _linear_section(s) else s.findPlane() for s in sections]
    if len(sections)==1 and spine.isClosed():
        # A closed path has no geometric start point. Use the selected
        # profile's position rather than the arbitrary first sketch edge.
        station=_closed_path_station(sections[0],spine,planes[0])
        if (station-start).Length>STATION_TOL:
            spine=_rebase_closed_path(spine,station)
            if rail:
                if not rail.isClosed():
                    raise ValueError("An automatically relocated closed path needs a closed guide, or no guide.")
                rail_station=_closed_path_station(sections[0],rail,planes[0])
                rail=_rebase_closed_path(rail,rail_station)
        start=spine.OrderedVertexes[0].Point
    if len(sections)==1:
        section=sections[0];plane=planes[0]
        error=_start_section_error(section,plane,spine)
        if not spine.isClosed():
            # Auto-orient only from a compatible endpoint. If both fit,
            # prefer a unique actual contact in automatic mode; otherwise
            # keep the requested direction (including manual Reverse path).
            end=spine.OrderedVertexes[-1].Point
            unique_end_contact=(prefer_contact and
                distance(end,section)<=STATION_TOL and distance(start,section)>STATION_TOL)
            if error is not None or unique_end_contact:
                candidate=_reverse_wire(spine)
                if _start_section_error(section,plane,candidate) is None:
                    spine=candidate
                    if rail:rail=_reverse_wire(rail)
                    start=spine.OrderedVertexes[0].Point
                    error=None
        if error is not None:raise ValueError(error+" For an open path, place the section at either endpoint.")
        start_section=section
    else:
        if len({s.isClosed() for s in sections})!=1:
            raise ValueError("All variable sweep profiles must be open or all closed.")
        stations=[_station(section,spine,plane) for section,plane in zip(sections,planes)]
        if any((p-q).Length<=STATION_TOL for i,p in enumerate(stations) for q in stations[:i]):
            raise ValueError("Variable sweep profiles must occupy different path stations.")
        first=[i for i,p in enumerate(stations) if (p-start).Length<=STATION_TOL]
        if not first and not spine.isClosed():
            end=spine.OrderedVertexes[-1].Point
            last=[i for i,p in enumerate(stations) if (p-end).Length<=STATION_TOL]
            if len(last)==1:
                spine=_reverse_wire(spine)
                if rail:rail=_reverse_wire(rail)
                start=spine.OrderedVertexes[0].Point
                first=last
        if len(first)!=1:
            raise ValueError("One profile must be placed at the start of the path (either endpoint for an open path).")
        start_section=sections[first[0]]
    if rail and guide_mode not in GUIDE_MODES:raise ValueError("Invalid guide mode.")
    if rail and guide_mode=="Contact on border" and distance(rail.OrderedVertexes[0].Point,start_section)>1e-4:
        raise ValueError("A contact guide must meet the start section boundary.")
    # Parallel straight rails keep one constant auxiliary direction.
    parallel=False
    if rail and not correction and all(len(w.Edges)==1 and isinstance(w.Edges[0].Curve,Part.Line) for w in (spine,rail)):
        delta=spine.OrderedVertexes[-1].Point-start
        rail_delta=rail.OrderedVertexes[-1].Point-rail.OrderedVertexes[0].Point
        parallel=(delta-rail_delta).Length<1e-7
        if parallel and len(sections)==1:return checked_surface(start_section.extrude(delta))
    builder=Part.BRepOffsetAPI.MakePipeShell(spine)
    builder.setFrenetMode(orientation=="Frenet")
    builder.setTransitionMode(TRANSITIONS.index(transition))
    if rail and not parallel:
        builder.setAuxiliarySpine(rail,True,2 if guide_mode=="Contact on border" else 0)
    # OCCT locates and orders the individual wire sections by the spine.
    # WithContact=False: never translate an input profile onto the path.
    for section in sections:builder.add(section,False,bool(correction))
    if not builder.isReady():raise ValueError("Sweep profiles and path are not ready.")
    builder.build()
    result=checked_surface(builder.shape())
    if not correction:
        for i,section in enumerate(sections,1):
            for edge in section.Edges:
                for p in edge.discretize(33):
                    if distance(p,result)>1e-4:raise ValueError("Sweep does not preserve profile {} within 0.0001 mm.".format(i))
    if rail and guide_mode=="Contact on border":
        for edge in rail.Edges:
            for p in edge.discretize(33):
                if distance(p,result)>1e-4:raise ValueError("Guide rail was not followed within 0.0001 mm.")
    return result


def axis_from_ref(ref):
    if not ref or not ref[0]:raise ValueError("Select a straight edge or datum axis.")
    obj,names=ref;name=next((n for n in names if n),"")
    if not name and (obj.isDerivedFrom("PartDesign::Line") or obj.TypeId=="App::Line"):
        pl=obj.getGlobalPlacement() if hasattr(obj,"getGlobalPlacement") else obj.Placement
        return pl.Base,unit(pl.Rotation.multVec(V(0,0,1)))
    wire=profile_wire(obj,[name] if name else [])
    if len(wire.Edges)!=1 or not isinstance(wire.Edges[0].Curve,Part.Line):
        raise ValueError("Select one straight edge or datum axis.")
    e=wire.Edges[0];a,b=e.valueAt(e.FirstParameter),e.valueAt(e.LastParameter)
    return a,unit(b-a)


def make_revolve(profile,axis="Z",angle=360.,reverse=False,symmetric=False,ref=None):
    limit=180. if symmetric else 360.
    if not 0.<float(angle)<=limit:raise ValueError("Angle must be greater than zero and at most {} degrees.".format(int(limit)))
    total=float(angle)*(2 if symmetric else 1)
    wire=single_wire(profile)
    if axis=="Selected axis":p,n=axis_from_ref(ref)
    else:p,n=V(),{"X":V(1,0,0),"Y":V(0,1,0),"Z":V(0,0,1)}[axis]
    if reverse:n=-n
    if symmetric:wire=wire.copy();wire.rotate(p,n,-float(angle))
    # An edge lying on the rotation axis sweeps no face; reject explicitly
    # rather than silently omitting profile edges.
    for e in wire.Edges:
        if all((q-p).cross(n).Length<1e-7 for q in e.discretize(5)):
            raise ValueError("Remove profile segments lying on the axis; only endpoints may touch it.")
    result=checked_surface(wire.revolve(p,n,total))
    if len(result.Faces)<len(wire.Edges):raise ValueError("Revolution lost profile edges.")
    return result


class SurfaceSweep:
    def __init__(self,obj):
        for name in ("Profile","Path","Guide"):
            obj.addProperty("App::PropertyLinkSubListGlobal",name,"Sweep")
        for name,values in (("Orientation",ORIENTATIONS),("Transition",TRANSITIONS),("GuideMode",GUIDE_MODES)):
            obj.addProperty("App::PropertyEnumeration",name,"Sweep");setattr(obj,name,list(values))
        obj.addProperty("App::PropertyBool","CorrectSection","Sweep")
        obj.addProperty("App::PropertyBool","ReversePath","Sweep",
                        "Prefer the reversed path direction when either direction is valid. Open paths automatically start at the compatible profile endpoint.")
        obj.addProperty("App::PropertyString","StatusMessage","Sweep");obj.setEditorMode("StatusMessage",1)
        obj.Proxy=self

    def execute(self,obj):
        try:
            path=obj.Path
            if obj.ReversePath:
                spine=single_wire(path);spine.reverse()
                # Reversing the wire must be done before adding the profile.
                obj.Shape=_sweep_reversed(obj,spine)
            else:
                obj.Shape=make_sweep(obj.Profile,path,str(obj.Orientation),str(obj.Transition),obj.CorrectSection,obj.Guide,str(obj.GuideMode))
            obj.StatusMessage="OK"
        except Exception as exc:
            obj.Shape=Part.Shape();obj.StatusMessage=str(exc)
            raise RuntimeError("Campsmith Sweep: "+str(exc)) from exc

    def dumps(self):return None
    def loads(self,state):pass


def _sweep_reversed(obj,spine):
    rail=single_wire(obj.Guide) if obj.Guide else None
    if rail:rail.reverse()
    sections,planes=sweep_sections(obj.Profile,with_planes=True)
    return _make_sweep_wires(sections,spine,str(obj.Orientation),str(obj.Transition),obj.CorrectSection,
                             rail,str(obj.GuideMode),planes,prefer_contact=False)


class SurfaceRevolve:
    def __init__(self,obj):
        obj.addProperty("App::PropertyLinkSubListGlobal","Profile","Revolve")
        obj.addProperty("App::PropertyLinkSubGlobal","AxisReference","Revolve")
        obj.addProperty("App::PropertyEnumeration","Axis","Revolve");obj.Axis=list(AXES);obj.Axis="Z"
        obj.addProperty("App::PropertyAngle","Angle","Revolve","Angle per side when symmetric; total angle otherwise.");obj.Angle=360.
        self._angle_convention(obj,False)
        for name in ("Reversed","Symmetric"):
            obj.addProperty("App::PropertyBool",name,"Revolve")
        obj.addProperty("App::PropertyString","StatusMessage","Revolve");obj.setEditorMode("StatusMessage",1);obj.Proxy=self

    @staticmethod
    def _angle_convention(obj,migrate):
        if "AngleConvention" not in obj.PropertiesList:
            if migrate and obj.Symmetric:obj.Angle=obj.Angle.Value/2.
            obj.addProperty("App::PropertyString","AngleConvention","Revolve")
            obj.AngleConvention="PerSide";obj.setEditorMode("AngleConvention",2)

    def onDocumentRestored(self,obj):
        self._angle_convention(obj,True)

    def execute(self,obj):
        try:
            obj.Shape=make_revolve(obj.Profile,str(obj.Axis),obj.Angle.Value,obj.Reversed,obj.Symmetric,obj.AxisReference)
            obj.StatusMessage="OK"
        except Exception as exc:
            obj.Shape=Part.Shape();obj.StatusMessage=str(exc)
            raise RuntimeError("Campsmith Revolve: "+str(exc)) from exc

    def dumps(self):return None
    def loads(self,state):pass


def create_sweep(doc,profile=(),path=(),guide=()):
    o=doc.addObject("Part::FeaturePython","CampsmithSweep");o.Label="Surface Sweep";SurfaceSweep(o)
    o.Profile=normalize_refs(profile);o.Path=normalize_refs(path);o.Guide=normalize_refs(guide);return o


def create_revolve(doc,profile=()):
    o=doc.addObject("Part::FeaturePython","CampsmithRevolve");o.Label="Surface Revolve";SurfaceRevolve(o)
    o.Profile=normalize_refs(profile);return o

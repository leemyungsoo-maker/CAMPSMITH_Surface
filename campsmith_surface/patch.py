# SPDX-License-Identifier: LGPL-2.1-or-later
"""Parametric bounded patch and optional sewing to the source shell."""
import math
import Part
import FreeCAD as App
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


def boundary_selection(entries,chain=True,prefer_explicit=False):
    """Resolve boundary picks; a multi-pick at activation is explicit.

    Separate source edges may form the intended loop even though each
    source has more connected free edges. Never expand a multi-selection
    captured before command activation. Once the panel is open its Chain
    Selection checkbox controls subsequent picks normally.
    """
    picks=[]
    for obj,sub,_ in entries:
        if not hasattr(obj,"Shape"):continue
        if sub.startswith("Edge"):names=[sub]
        elif not sub and not obj.Shape.Faces:
            names=["Edge"+str(i+1) for i in range(len(obj.Shape.Edges))]
        else:continue
        if names and not any(obj==o and sub==n for o,n,_ in picks):
            picks.append((obj,sub,names))
    if prefer_explicit and len(picks)>1:chain=False
    refs=[]
    for obj,sub,names in picks:
        if sub and chain:names=boundary_chain(obj,sub)
        for name in names:
            if (obj,name) not in refs:refs.append((obj,name))
    return refs,chain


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


def curve_support(obj,edge):
    """Orthogonal virtual support, never added as a document object."""
    from .end_conditions import plane_normal
    normal=plane_normal(Part.Wire([edge]),obj)
    face=edge.extrude(normal*max(1.,edge.Length*.1)).Faces[0]
    _edge_on_face(edge,face)
    return face


def _line_ribbon(edge,support):
    """Exact line + fitted transverse field from a freeform support.

    Native filling on trimmed spline faces can amplify pcurve approximation.
    This regularized auxiliary surface preserves the 3D edge; the resulting
    face is still verified against the original support, not the auxiliary.
    """
    if not isinstance(edge.Curve,Part.Line) or not isinstance(support.Surface,Part.BSplineSurface):
        return None
    a=edge.valueAt(edge.FirstParameter);b=edge.valueAt(edge.LastParameter)
    d=b-a;tangent=unit(d)
    ts=[i/16. for i in range(17)]
    vectors=[]
    for t in ts:
        p=a+d*t
        n=unit(support.normalAt(*support.Surface.parameter(p)))
        vectors.append(unit(n.cross(tangent)))
    c=Part.BSplineCurve()
    c.interpolate(Points=vectors,Parameters=ts)
    knots=c.getKnots();mults=c.getMultiplicities()
    expanded=[k for k,m in zip(knots,mults) for _ in range(m)]
    rows=[]
    for i,v in enumerate(c.getPoles()):
        t=sum(expanded[i+1:i+c.Degree+1])/c.Degree
        p=a+d*t;rows.append([p,p+v])
    surface=Part.BSplineSurface()
    surface.buildFromPolesMultsKnots(rows,mults,[2,2],knots,[0.,1.],False,False,c.Degree,1)
    face=surface.toShape()
    if not face.isValid():return None
    _edge_on_face(edge,face)
    _check_tangent(face,edge,support)
    return face


def _normal_curvature(face,p,d,n):
    import numpy as np
    s=face.Surface;u,v=s.parameter(p)
    a,b=s.getDN(u,v,1,0),s.getDN(u,v,0,1)
    x,y=np.linalg.lstsq(np.array([tuple(a),tuple(b)]).T,np.array(tuple(d)),rcond=None)[0]
    second=s.getDN(u,v,2,0)*float(x*x)+s.getDN(u,v,1,1)*float(2*x*y)+s.getDN(u,v,0,2)*float(y*y)
    return second.dot(n)


def _check_curvature(face,edge,support):
    """Sample normal curvatures in three directions in the shared plane."""
    for i in range(1,16):
        t=edge.FirstParameter+(edge.LastParameter-edge.FirstParameter)*i/16
        p=edge.valueAt(t);n=unit(support.normalAt(*support.Surface.parameter(p)))
        a=unit(edge.tangentAt(t));b=unit(n.cross(a))
        for d in (a,b,unit(a+b)):
            k1=_normal_curvature(face,p,d,n);k2=_normal_curvature(support,p,d,n)
            if abs(k1-k2)>max(.001,.02*abs(k2)):
                raise ValueError("Selected G2 edge did not meet sampled curvature tolerance.")


def _circular_cap(wire,edges,supports,order=1):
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
    axis=n*directions[0]
    if order==2:
        # Quartic meridian: first three poles lie on the cylinder generator
        # (zero axial curvature). Last two share height at the smooth pole.
        if not all(isinstance(s.Surface,Part.Cylinder) for s in supports):return None
        radial=unit(edges[0].valueAt(edges[0].FirstParameter)-center)
        p=center+radial*radius
        curve=Part.BezierCurve()
        curve.setPoles([p,p+axis*(radius/3),p+axis*(2*radius/3),
                        center+radial*(radius*.55)+axis*radius,center+axis*radius])
        dome=curve.toShape().revolve(center,axis,360)
        candidates=dome.Faces
    else:
        sphere=Part.makeSphere(radius,center,axis,0,90,360)
        candidates=[f for f in sphere.Faces if isinstance(f.Surface,Part.Sphere)]
    if len(candidates)!=1:return None
    face=candidates[0]
    try:
        if not face.isValid():return None
        _verify_boundary(face,edges,BOUNDARY_TOL)
        for e,support in zip(edges,supports):
            _check_tangent(face,e,support)
            if order==2:_check_curvature(face,e,support)
        face.check(True)
    except Exception:return None
    return face


def _elliptic_bowl(edges,internal):
    """Exact affine surface of revolution for a symmetric diametric arc.

    For the common spoon sketch (circular/elliptic rim and a circular arc),
    use the half-section as meridian and scale its revolution transversely.
    The whole rim and every guide are verified independently. Other guide
    networks continue through the native filling solver.
    """
    if len(edges)!=1 or not internal:return None
    rim=edges[0];curve=rim.Curve
    if not rim.isClosed() or not isinstance(curve,(Part.Circle,Part.Ellipse)):return None
    center=curve.Center;n=unit(curve.Axis)
    for guide in internal:
        if not isinstance(guide.Curve,Part.Circle) or guide.isClosed():continue
        a,b=guide.FirstParameter,guide.LastParameter
        p,q=guide.valueAt(a),guide.valueAt(b);middle=guide.valueAt((a+b)/2)
        if (p+q-center*2).Length>1e-6 or abs((p-center).dot(n))>1e-6:continue
        radial=unit(p-center);side=unit(n.cross(radial))
        if ((middle-center)-n*(middle-center).dot(n)).Length>1e-6:continue
        r=(p-center).Length
        if isinstance(curve,Part.Ellipse):
            major=abs(radial.dot(unit(curve.XAxis)))
            if major>1-1e-8:transverse=curve.MinorRadius
            elif major<1e-8:transverse=curve.MajorRadius
            else:continue
        else:transverse=curve.Radius
        if abs((middle-center).dot(n))<1e-6:continue
        try:
            half=Part.Edge(guide.Curve,a,(a+b)/2)
            shape=half.revolve(center,n,360)
            k=transverse/r-1.
            if abs(k)>1e-12:
                mat=App.Matrix()
                for i in range(3):
                    for j in range(3):
                        setattr(mat,"A"+str(i+1)+str(j+1),float(i==j)+k*side[i]*side[j])
                    setattr(mat,"A"+str(i+1)+"4",-k*side[i]*side.dot(center))
                shape=shape.transformGeometry(mat)
            if len(shape.Faces)!=1 or not shape.isValid():continue
            face=shape.Faces[0]
            for e in list(edges)+list(internal):
                for point in e.discretize(65):
                    uv=face.Surface.parameter(point)
                    if (point-face.Surface.value(*uv)).Length>BOUNDARY_TOL or distance(point,face)>BOUNDARY_TOL:
                        raise ValueError("Bowl does not follow requested curve.")
            # Affine conics can carry rational C0 knot flags even though
            # the sampled surface is smooth; report detailed BOP separately.
            return face
        except Exception:continue
    return None


def constrained_filling(wire,edges,supports,orders,internal=(),precise_g1=False,strict_patch=False):
    """Common safe solver for Patch and Boundary Surface (per-edge orders)."""
    if len(edges)!=len(supports) or len(edges)!=len(orders):
        raise ValueError("Invalid boundary constraints.")
    if internal and not any(orders):
        exact=_elliptic_bowl(edges,internal)
        if exact is not None:return exact
        from .profile_network import diametric_profile_filling
        profile=diametric_profile_filling(edges,internal)
        if profile is not None:return profile
        from .cross_profile import crossing_profile_filling
        crossing=crossing_profile_filling(edges,internal)
        if crossing is not None:return crossing
        from .curve_network import elliptic_network
        network=elliptic_network(edges,internal)
        if network is not None:return network
        from .multi_profile import multi_profile_filling
        multiple=multi_profile_filling(edges,internal)
        if multiple is not None:return multiple
        from .quadrilateral_guide import quadrilateral_guide_filling
        quadrilateral=quadrilateral_guide_filling(edges,internal)
        if quadrilateral is not None:return quadrilateral
    if internal and not any(o>1 for o in orders):
        from .guided_region import guided_region_filling
        region=guided_region_filling(edges,internal,supports,orders)
        if region is not None:return region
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
    if not internal and (all(o==1 for o in orders) or all(o==2 for o in orders)):
        cap=_circular_cap(wire,edges,supports,orders[0])
        if cap is not None:return cap
    # Exact plane where allowed. G2 still uses native curvature constraints.
    if not internal and wire.findPlane() is not None:
        planar=Part.Face(wire)
        try:
            if not planar.isValid():raise ValueError("Invalid planar boundary.")
            for e,s,order in zip(edges,supports,orders):
                if order:_check_tangent(planar,e,s)
                if order==2:_check_curvature(planar,e,s)
            _verify_boundary(planar,edges,BOUNDARY_TOL)
            return planar
        except ValueError:pass
    errors=[]
    precise_g1=precise_g1 and not internal and len(edges)>=4 and any(orders) and max(orders)==1
    graph_tried=False;refined_graph_tried=False;graph_guide=None;rounded_tried=False
    # First use the original resolution, then a denser approximation only
    # if a G1/G2 solution needs refinement. Never downgrade continuity.
    settings=[(25,3,8,12,bound,supports)]
    if any(orders) or internal:
        # A regularized exact-edge ribbon is available for straight trimmed
        # spline supports. Try it before the expensive dense native pass.
        reg_faces=list(supports);reg_edges=list(bound)
        for i,(e,s,order) in enumerate(zip(edges,supports,orders)):
            if order!=1:continue
            try:ribbon=_line_ribbon(e,s)
            except Exception:ribbon=None
            if ribbon is not None:
                reg_faces[i]=ribbon;reg_edges[i]=_edge_on_face(e,ribbon)
        if any(a is not b for a,b in zip(reg_faces,supports)):
            settings.extend([(25,3,8,12,reg_edges,reg_faces),(40,5,12,20,reg_edges,reg_faces)])
        settings.append((40,5,12,20,bound,supports))
    for samples,iterations,max_degree,max_segments,fit_edges,fit_supports in settings:
        try:
            filler=Part.BRepOffsetAPI.MakeFilling()
            filler.setConstrParam(1e-5,BOUNDARY_TOL,TANGENT_TOL,.1)
            filler.setResolParam(3,samples,iterations,False)
            filler.setApproxParam(max_degree,max_segments)
            for e,s,order in zip(fit_edges,fit_supports,orders):
                if order:filler.add(e,s,order,True)
                else:filler.add(e,0,True)
            for e in internal:filler.add(e,0,False)
            filler.build()
            if not filler.isDone():raise ValueError("Could not solve the requested boundary continuity.")
            result=filler.shape()
            if len(result.Faces)!=1:raise ValueError("Filling did not produce exactly one face.")
            face=result.Faces[0]
            if face.isNull() or not face.isValid():raise ValueError("Filling is not a valid face.")
            if strict_patch and not rounded_tried:
                # The native approximation is an interior shape reference
                # only. A planar rounded rectangle with uniform G1
                # supports has an independently verified analytic graph.
                rounded_tried=True
                from .rounded_patch import rounded_rectangle_cap
                cap=rounded_rectangle_cap(wire,edges,supports,face,BOUNDARY_TOL,TANGENT_TOL)
                if cap is not None:return cap
            if filler.G0Error()>BOUNDARY_TOL:raise ValueError("Boundary/internal tolerance exceeded 0.0001 mm.")
            if any(orders) and filler.G1Error()>TANGENT_TOL:
                raise ValueError("Filling tangent tolerance exceeded 0.5 degrees.")
            if 2 in orders and filler.G2Error()>.1:raise ValueError("Filling curvature tolerance was exceeded.")
            _verify_boundary(face,edges,BOUNDARY_TOL)
            for e in internal:
                for i in range(33):
                    p=e.valueAt(e.FirstParameter+(e.LastParameter-e.FirstParameter)*i/32)
                    uv=face.Surface.parameter(p)
                    if (p-face.Surface.value(*uv)).Length>BOUNDARY_TOL or distance(p,face)>BOUNDARY_TOL:
                        raise ValueError("Internal curve not followed within 0.0001 mm.")
            for e,s,order in zip(edges,supports,orders):
                if order:_check_tangent(face,e,s)
                if order==2:_check_curvature(face,e,s)
            if precise_g1 or strict_patch:
                from .precise_boundary import verify_face,graph_filling
                try:
                    verify_face(face,edges,supports,orders,BOUNDARY_TOL)
                    if strict_patch:
                        # Include endpoints and a dense independent check
                        # of the native output, rather than trusting the
                        # pre-approximation MakeFilling error estimate.
                        for edge,support in zip(edges,supports):
                            for p in edge.discretize(129):
                                a=unit(face.normalAt(*face.Surface.parameter(p)))
                                b=unit(support.normalAt(*support.Surface.parameter(p)))
                                if abs(a.dot(b))<math.cos(TANGENT_TOL):
                                    raise ValueError("Final Patch exceeds G1 tangent tolerance (0.5 degrees).")
                except Exception:
                    if precise_g1 and not graph_tried:
                        graph_tried=True;graph_guide=face
                        exact=graph_filling(edges,supports,orders,face,BOUNDARY_TOL,TANGENT_TOL)
                        if exact is not None:return exact
                    elif precise_g1 and not refined_graph_tried:
                        # A higher-resolution graph fit tracks the
                        # original native guide's trimmed interior when
                        # the smaller representation cannot satisfy G1.
                        refined_graph_tried=True
                        exact=graph_filling(edges,supports,orders,graph_guide,BOUNDARY_TOL,TANGENT_TOL,refined=True)
                        if exact is not None:return exact
                    raise
            return face
        except Exception as exc:
            errors.append(str(exc) or "Native constrained filling failed.")
    if strict_patch:
        # A failed native filling need not prevent an eligible exact rim
        # from being filled using its own geometry and support normals.
        from .rounded_patch import rounded_rectangle_cap
        cap=rounded_rectangle_cap(wire,edges,supports,None,BOUNDARY_TOL,TANGENT_TOL)
        if cap is not None:return cap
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
    return constrained_filling(wire,edges,supports if order else [None]*len(edges),[order]*len(edges),
                               precise_g1=(order==1),strict_patch=(order==1))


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
        obj.Continuity=list(PATCH_MODES);obj.Continuity=PATCH_MODES[0];obj.setEditorMode("Continuity",1)
        obj.addProperty("App::PropertyBool","JoinSource","Patch","Sew to one source surface and make a solid if closed.")
        obj.JoinSource=False
        obj.addProperty("App::PropertyString","StatusMessage","Patch","Last modelling result.")
        obj.setEditorMode("StatusMessage",1)
        obj.Proxy=self

    def onDocumentRestored(self,obj):
        obj.setEditorMode("Continuity",1)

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

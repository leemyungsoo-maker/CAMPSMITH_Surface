# SPDX-License-Identifier: LGPL-2.1-or-later
"""Parametric trim and 3D projected curves using FreeCAD's OCCT bindings.

Algorithms informed by MitCad's MIT-licensed surface_edits.cpp, tool.cpp,
nearest_curve.cpp and documented intersection_curve implementation. No
external executable or native FreeCAD GUI command is invoked.
"""
import math
import FreeCAD as App
import Part
from .loft import _world_shape,normalize_refs
from .edit import is_datum_plane,plane_from_ref
from .end_conditions import unit,distance

V=App.Vector
TOL=1e-6
ON_TOL=1e-5
PLANE_NORMALS={"XY":V(0,0,1),"XZ":V(0,1,0),"YZ":V(1,0,0)}
DIRECTIONS=("Automatic","X","Y","Z","Selected")
TRIM_TOOLS=("Surface / Datum","XY","XZ","YZ","Sketch curves","Curves on surface")
PROJECTIONS=("Along Direction","Normal to Faces")


class ProjectionMiss(ValueError):
    """No intersection in the requested direction; only this permits auto-flip."""


def _compound(parts):
    return parts[0] if len(parts)==1 else Part.Compound(parts)


def _placement(obj):
    return obj.getGlobalPlacement() if hasattr(obj,"getGlobalPlacement") else getattr(obj,"Placement",App.Placement())


def _corners(bb):
    return [V(x,y,z) for x in (bb.XMin,bb.XMax) for y in (bb.YMin,bb.YMax) for z in (bb.ZMin,bb.ZMax)]


def _finite(p):
    return all(math.isfinite(x) for x in p)


def _plane_face(base,n,bb):
    n=unit(n)
    # Centre the finite representation on the projection of the target
    # centre, rather than on the arbitrary origin of a datum plane.
    c=bb.Center-n*((bb.Center-base).dot(n))
    x=unit(n.cross(V(0,0,1) if abs(n.z)<.9 else V(1,0,0)))
    y=unit(n.cross(x));r=max(1.,bb.DiagonalLength)*1.1+1.
    points=[c+x*a*r+y*b*r for a,b in ((-1,-1),(1,-1),(1,1),(-1,1),(-1,-1))]
    return Part.Face(Part.makePolygon(points))


def _planar(face):
    if isinstance(face.Surface,Part.Plane):
        return face.CenterOfMass,unit(face.Surface.Axis)*(-1 if face.Orientation=="Reversed" else 1)
    # findPlane also recognises geometrically planar spline faces.
    try:
        plane=face.findPlane(TOL)
        if plane is not None:return face.CenterOfMass,unit(plane.Axis)
    except Exception:pass
    return None


def _extended_face(face,bb):
    plane=_planar(face)
    if plane:return _plane_face(*plane,bb)
    surf=face.Surface
    if isinstance(surf,(Part.Cylinder,Part.Cone)):
        u0,u1,v0,v1=face.ParameterRange
        points=[(p-surf.Center).dot(unit(surf.Axis)) for p in _corners(bb)]
        scale=1./math.cos(surf.SemiAngle) if isinstance(surf,Part.Cone) else 1.
        margin=max(1.,bb.DiagonalLength*.1)
        lo=min([v0]+[p*scale-margin for p in points])
        hi=max([v1]+[p*scale+margin for p in points])
        if isinstance(surf,Part.Cone):
            apex=-surf.Radius/math.sin(surf.SemiAngle)
            # Do not span through the apex with a single extended face.
            if v0>=apex:lo=max(lo,apex+TOL)
            elif v1<=apex:hi=min(hi,apex-TOL)
        return surf.toShape(0.,2*math.pi,lo,hi)
    if isinstance(surf,Part.Sphere):
        return surf.toShape(0.,2*math.pi,-math.pi/2,math.pi/2)
    # General NURBS do not have a defined analytic continuation.
    return face


def _refs_shapes(refs):
    out=[]
    for obj,names in refs:
        if obj is None:raise ValueError("A source reference has been deleted.")
        out.extend(_world_shape(obj,n) for n in (list(names) or [""]))
    return out


def face_shapes(refs):
    faces=[]
    for shape in _refs_shapes(refs):
        if not shape.Faces:raise ValueError("Select a face or surface/solid object.")
        for f in shape.Faces:
            if not any(f.isSame(g) for g in faces):faces.append(f)
    if not faces:raise ValueError("Select at least one face or body.")
    return faces


def _curve_edges(refs):
    edges=[]
    for shape in _refs_shapes(refs):
        if shape.Faces or not shape.Edges:
            raise ValueError("Select sketch curves or standalone curve edges.")
        for e in shape.Edges:
            if e.Length>TOL and not any(e.isSame(f) for f in edges):edges.append(e)
    if not edges:raise ValueError("Select curves.")
    return edges


def _same_curve(a,b,tol=TOL):
    return abs(a.Length-b.Length)<=tol and all(distance(p,b)<=tol for p in a.discretize(7))


def _wires(edges):
    # Remove coincident section edges (e.g. an intersection on a shared
    # target-face boundary), without joining a branching intersection.
    unique=[]
    for e in edges:
        if e.Length>TOL and not any(e.isSame(f) or _same_curve(e,f) for f in unique):unique.append(e)
    if not unique:return []
    groups=Part.sortEdges(unique)
    out=[]
    for group in groups:
        endpoints=[p for e in group for p in (e.valueAt(e.FirstParameter),e.valueAt(e.LastParameter))]
        if any(sum((p-q).Length<=TOL for q in endpoints)>2 for p in endpoints):
            raise ValueError("The result branches. Select a smaller set of curves or faces.")
        w=Part.Wire(group)
        if not w.isValid() or len(w.Edges)!=len(group):
            raise ValueError("The result is not a valid connected curve.")
        out.append(w)
    return out


def _direction(mode,ref,curves):
    if mode in ("X","Y","Z"):return PLANE_NORMALS[{"X":"YZ","Y":"XZ","Z":"XY"}[mode]]
    if mode=="Selected":
        if not ref or not ref[0]:raise ValueError("Select a direction: axis, straight edge or planar face.")
        obj,names=ref;n=next((s for s in names if s),"")
        if is_datum_plane(obj):return unit(_placement(obj).Rotation.multVec(V(0,0,1)))
        if obj.TypeId in ("App::Line","PartDesign::Line","Part::DatumLine"):
            # FreeCAD origin axes run along their local X axis.
            return unit(_placement(obj).Rotation.multVec(V(1,0,0)))
        s=_world_shape(obj,n)
        if len(s.Faces)==1:
            pl=_planar(s.Faces[0])
            if pl:return pl[1]
        if len(s.Edges)==1 and isinstance(s.Edges[0].Curve,Part.Line):
            return unit(s.Edges[0].tangentAt(s.Edges[0].FirstParameter))
        raise ValueError("Direction must be a straight edge, axis, planar face or datum plane.")
    sketches=[o for o,_ in curves if o and o.TypeId.startswith("Sketcher::")]
    if sketches and len(sketches)==len(curves) and all(o==sketches[0] for o in sketches):
        return unit(_placement(sketches[0]).Rotation.multVec(V(0,0,1)))
    raise ValueError("Select a projection direction for a standalone curve, or use Normal to Faces.")


def _sweep_walls(edges,faces,direction,both_sides,extend=False):
    d=unit(direction)
    cb=_compound(edges).BoundBox;fb=_compound(faces).BoundBox
    cvals=[p.dot(d) for p in _corners(cb)];fvals=[p.dot(d) for p in _corners(fb)]
    margin=max(1.,cb.DiagonalLength,fb.DiagonalLength)*.2+1
    lo=min(0.,min(fvals)-max(cvals)-margin) if both_sides else 0.
    hi=max(0.,max(fvals)-min(cvals)+margin)
    if hi-lo<=TOL:raise ProjectionMiss("Curves miss the faces in this direction. Try Flip or Both Sides.")
    # Extend open sketch ends along their tangents for Trim only.
    tools=[]
    for w in _wires(edges):
        chain=list(w.Edges)
        if extend and not w.isClosed():
            ep=[(p,e,t) for e in chain for t in (e.FirstParameter,e.LastParameter) for p in [e.valueAt(t)]]
            reach=cb.DiagonalLength+fb.DiagonalLength+(cb.Center-fb.Center).Length+margin
            for p,e,t in ep:
                if sum((p-q).Length<=TOL for q,_,_ in ep)!=1:continue
                tangent=unit(e.tangentAt(t))*(-1 if abs(t-e.FirstParameter)<1e-12 else 1)
                chain.append(Part.makeLine(p,p+tangent*reach))
        for e in chain:
            # Coincidence with the projection direction has no swept area.
            if isinstance(e.Curve,Part.Line) and abs(unit(e.tangentAt(e.FirstParameter)).dot(d))>1-1e-12:
                raise ValueError("The projection direction is parallel to a source line.")
            start=e.copy();start.translate(d*lo)
            wall=start.extrude(d*(hi-lo))
            if not wall.Faces:raise ValueError("A curve could not be swept along the direction.")
            tools.extend(wall.Faces)
    return tools


def _nearest_projection(p,target):
    gap,pairs,info=Part.Vertex(p).distToShape(target)
    if not pairs:raise ValueError("No nearest point found on the faces.")
    # OCCT may report nearly equal extrema around a shared edge. Resolve
    # the actual Euclidean distances first; only genuinely tied separated
    # locations are ambiguous.
    pairs=list(pairs);info=list(info)
    for face in target.Faces:
        if not isinstance(face.Surface,Part.Plane):continue
        n=unit(face.Surface.Axis);point=p-n*((p-face.CenterOfMass).dot(n))
        if face.isInside(point,1e-9,True):
            pairs.append((p,point));info.append((None,None,None,"Face",None,None))
    ranked=sorted(enumerate(pairs),key=lambda item:(p-item[1][1]).Length)
    best,pair=ranked[0];q=pair[1];best_gap=(p-q).Length
    if any(abs((p-other[1]).Length-best_gap)<=1e-12*max(1.,best_gap)
           and (other[1]-q).Length>ON_TOL for _,other in ranked[1:]):
        raise ValueError("Nearest point is ambiguous or jumps between faces.")
    # At a free boundary a closest point can be a clamp rather than a
    # normal projection. A shared edge, however, is a legitimate nearest
    # point of the joined faces (including a sharp convex edge).
    if info and info[best][3]!="Face":
        touching=[f for f in target.Faces if distance(q,f)<=TOL]
        normal_ok=False
        for f in touching:
            try:
                u,v=f.Surface.parameter(q)
                n=unit(f.normalAt(u,v))
                if (p-q).cross(n).Length<=.01:normal_ok=True;break
            except Exception:pass
        if not normal_ok and len(touching)<2:
            raise ValueError("Normal projection goes beyond a free edge of the selected faces.")
    return q


def _planar_line_projection(edge,faces,target):
    """Exact nearest-point pieces for a line over planar polygonal faces.

    The closest point of a polygon is on its planar interior, an edge or
    a vertex. Each candidate is affine in the line parameter over its
    valid interval. The lower envelope of squared distances determines
    the corner/edge transitions without fitting lots of tiny splines.
    """
    if not isinstance(edge.Curve,Part.Line) or not all(isinstance(f.Surface,Part.Plane) and
                all(isinstance(e.Curve,Part.Line) for e in f.Edges) for f in faces):
        return None
    p0=edge.valueAt(edge.FirstParameter);pd=edge.valueAt(edge.LastParameter)-p0
    candidates=[]
    def add(lo,hi,q,d):
        lo=max(0.,lo);hi=min(1.,hi)
        if hi-lo>1e-12:candidates.append((lo,hi,q,d))
    for f in faces:
        n=unit(f.Surface.Axis);q=p0-n*((p0-f.CenterOfMass).dot(n));d=pd-n*pd.dot(n)
        if d.Length<=1e-10:
            if f.isInside(q,1e-9,True):add(0,1,q,V())
        else:
            middle=Part.makeLine(q,q+d).common(f)
            for e in middle.Edges:
                ends=[(v.Point-q).dot(d)/d.dot(d) for v in e.Vertexes]
                if len(ends)>=2:add(min(ends),max(ends),q,d)
        for e in f.Edges:
            a=e.valueAt(e.FirstParameter);b=e.valueAt(e.LastParameter);v=b-a
            if v.Length<=TOL:continue
            x=(p0-a).dot(v)/v.dot(v);y=pd.dot(v)/v.dot(v)
            if abs(y)<1e-14:
                if 0<=x<=1:add(0,1,a+v*x,V())
            else:
                l,h=sorted((-x/y,(1-x)/y));add(l,h,a+v*x,v*y)
        for vertex in f.Vertexes:add(0,1,vertex.Point,V())
    if not candidates:return None
    # Each pair of active affine candidates has squared distances whose
    # difference is quadratic. Include real switch points in the sweep.
    cuts=[0.,1.]
    for i,(lo,hi,q,d) in enumerate(candidates):
        cuts.extend((lo,hi));a=p0-q;b=pd-d
        for l,h,r,s in candidates[:i]:
            low=max(lo,l);high=min(hi,h)
            if high-low<1e-12:continue
            c=p0-r;v=pd-s
            A=b.dot(b)-v.dot(v);B=2*(a.dot(b)-c.dot(v));C=a.dot(a)-c.dot(c)
            roots=[]
            if abs(A)<1e-12:
                if abs(B)>1e-12:roots=[-C/B]
            else:
                delta=B*B-4*A*C
                if delta>=0:
                    D=math.sqrt(delta);roots=[(-B-D)/(2*A),(-B+D)/(2*A)]
            cuts.extend(t for t in roots if low+1e-12<t<high-1e-12)
    cuts=sorted(set(round(t,12) for t in cuts));path=[]
    for lo,hi in zip(cuts,cuts[1:]):
        if hi-lo<1e-11:continue
        t=(lo+hi)/2;p=p0+pd*t
        active=[c for c in candidates if c[0]-1e-12<=t<=c[1]+1e-12]
        if not active:return None
        ranked=sorted(active,key=lambda c:(p-c[2]-c[3]*t).Length)
        _,_,q,d=ranked[0];nearest=q+d*t;gap=(p-nearest).Length
        if any(abs((p-c[2]-c[3]*t).Length-gap)<1e-10 and (nearest-c[2]-c[3]*t).Length>ON_TOL for c in ranked[1:]):
            raise ValueError("Nearest point is ambiguous or jumps between faces.")
        # Verify the boundary eligibility using the same general rule.
        actual=_nearest_projection(p,target)
        if (actual-nearest).Length>ON_TOL:return None
        a,b=q+d*lo,q+d*hi
        if path and (path[-1][1]-a).Length>ON_TOL:raise ValueError("Normal projection jumps between faces.")
        if (b-a).Length<=1e-9:continue
        if path:
            x,y=path[-1]
            if (y-a).Length<=TOL and unit(y-x).dot(unit(b-a))>1-1e-12:
                path[-1]=(x,b);continue
            if unit(y-x).dot(unit(b-a))<-.9999:raise ValueError("Normal projection folds back over itself.")
        path.append((a,b))
    if not path:raise ValueError("Normal projection collapses to a point.")
    result=[Part.makeLine(a,b) for a,b in path if (b-a).Length>TOL]
    return result if result else None


def _normal_edges(edges,faces):
    target=_compound(faces);out=[]
    # Interpolate the nearest points, refining intervals independently.
    # Each accepted spline is checked against fresh closest-point queries,
    # not just the interpolation points.
    for e in edges:
        exact=_planar_line_projection(e,faces,target)
        if exact is not None:
            out.extend(exact);continue
        a,b=e.FirstParameter,e.LastParameter;cache={}
        def q(t):
            if t not in cache:cache[t]=_nearest_projection(e.valueAt(a+(b-a)*t),target)
            return cache[t]
        def fit(lo,hi,depth=0):
            for count in (8,16,32):
                ts=[lo+(hi-lo)*i/count for i in range(count+1)]
                pts=[q(t) for t in ts]
                if max((p-pts[0]).Length for p in pts)<1e-9:return []
                # Refuse a folded-back run, rather than make an edge that
                # overlaps itself.
                vecs=[p-r for p,r in zip(pts[1:],pts[:-1]) if (p-r).Length>1e-8]
                if any(unit(x).dot(unit(y))<-.9999 for x,y in zip(vecs,vecs[1:])):
                    raise ValueError("Normal projection folds back over itself.")
                if any((p-r).Length<1e-10 for p,r in zip(pts[1:],pts[:-1])):break
                try:
                    c=Part.BSplineCurve();c.interpolate(Points=pts,Parameters=ts,Tolerance=1e-10)
                    fails=False
                    for i in range(count):
                        for frac in (.25,.5,.75):
                            t=ts[i]+(ts[i+1]-ts[i])*frac
                            p=c.value(t)
                            if (p-q(t)).Length> TOL or distance(p,target)>TOL:
                                fails=True;break
                        if fails:break
                    if not fails:
                        r=c.toShape()
                        if r.isValid() and r.Length>TOL:return [r]
                except ValueError:raise
                except Exception:pass
            if depth>=23 or (hi-lo)*e.Length<1e-7:
                if (q(lo)-q(hi)).Length<=TOL:return []
                raise ValueError("Normal projection is discontinuous or could not be fitted within 0.000001 mm.")
            mid=(lo+hi)/2
            return fit(lo,mid,depth+1)+fit(mid,hi,depth+1)
        out.extend(fit(0.,1.))
    wires=_wires(out)
    if len(wires)!=1:raise ValueError("Normal projection must produce one continuous run.")
    return wires


# The strict curve/surface tolerance is unchanged. At a sewn boundary,
# OCCT can retain distinct 3D and parametric edge locations. Only a cut
# edge proven by boolean history may use its existing local BRep tolerance
# for the bounded-domain check, and only while lying on the actual surface.
MAX_BOUNDARY_TOL=0.1  # same upper bound as Stitch's working tolerance


def _on_cut_face(p,face,edge_tol):
    surface=face.Surface
    try:
        u,v=surface.parameter(p)
        if (surface.value(u,v)-p).Length>ON_TOL:return False
    except Exception:return False
    if distance(p,face)<=ON_TOL:return True
    if edge_tol<=ON_TOL:return False
    return any(distance(p,e)<=min(edge_tol,e.getTolerance(1),MAX_BOUNDARY_TOL)
               for e in face.Edges)


def _split_intersection_runs(faces,walls):
    """Recover actual section edges shared by bounded face/knife fragments.

    Use the same General Fuse operation as Trim. Do not infer a cut from
    proximity alone: the edge must occur in the history of BOTH operands.
    Its underlying face and the one/both-sided wall must still meet the
    original geometric tolerance. The narrow boundary exception handles
    sewn BRep edges whose 3D curves differ from their true surface bounds.
    """
    result,history=faces[0].generalFuse(list(faces[1:])+list(walls),TOL)
    groups=[]
    for original,images in zip(list(faces)+list(walls),history):
        fragments=[f for piece in images for f in piece.Faces]
        groups.append(fragments or [f for f in result.Faces if f.isSame(original)])
    wall_edges=[e for group in groups[len(faces):] for f in group for e in f.Edges]
    swept=_compound(walls)
    candidates=[]
    for face,group in zip(faces,groups[:len(faces)]):
        for fragment in group:
            for edge in fragment.Edges:
                if edge.Length<=TOL or not any(edge.isSame(e) for e in wall_edges):continue
                row=next((r for r in candidates if r[0].isSame(edge)),None)
                if row is None:candidates.append((edge,[face]))
                elif not any(face.isSame(f) for f in row[1]):row[1].append(face)
    if not candidates:return []
    for edge,owners in candidates:
        tol=edge.getTolerance(1)
        if not edge.isValid() or any(distance(p,swept)>ON_TOL or
                     not any(_on_cut_face(p,f,tol) for f in owners)
                     for p in edge.discretize(101)):
            raise ValueError("Recovered section failed the face/direction tolerance check.")
    return _wires([edge for edge,_ in candidates])


def _covers_reference(runs,reference):
    if not reference:return True
    combined=_compound(runs)
    return all(distance(p,combined)<=max(ON_TOL*3,min(MAX_BOUNDARY_TOL,e.getTolerance(1))*3)
               for e in reference for p in e.discretize(41))


def _directional_chain(edges,faces,d,both):
    """Project one connected input chain, retaining all of its valid runs."""
    walls=_sweep_walls(edges,faces,d,both)
    # The MitCad directional method is a swept sheet followed by a section
    # against bounded target faces, not the stock projection command.
    target=_compound(faces);swept=_compound(walls)
    reference=[];reference_runs=[]
    try:
        reference=target.section(swept,False).Edges
        runs=_wires(reference)
        if runs and all(distance(p,target)<=ON_TOL and distance(p,swept)<=ON_TOL
                        for w in runs for e in w.Edges for p in e.discretize(101)):
            reference_runs=runs
            # A boolean section can approximate a smooth spline by thousands
            # of degree-1/C0 spans. It may be within tolerance but is poor
            # input for Trim or Extrude. Prefer a smooth kernel projection
            # whenever it recovers the same complete set of section runs.
            if not any(isinstance(e.Curve,Part.BSplineCurve) and
                       str(e.Curve.Continuity).endswith("C0") for w in runs for e in w.Edges):
                return runs
    except Exception:
        pass
    # OCCT section approximation can produce relatively loose B-spline
    # edges on curved faces. Retry with the kernel's parallel-projection
    # primitive (not FreeCAD's GUI command), and constrain every returned
    # curve by the original one/both-sided swept sheet and target bounds.
    accurate=[]
    for wire in _wires(edges):
        for face in faces:
            try:
                projected=face.makeParallelProjection(wire,d)
                for candidate in projected.Edges:
                    gaps=[distance(p,swept) for p in candidate.discretize(65)]
                    if max(gaps)<=ON_TOL:accurate.append(candidate)
                    elif min(gaps)<=ON_TOL:
                        # A direction crossing the source curve can leave
                        # only part of an otherwise valid parallel result.
                        clipped=candidate.common(swept,ON_TOL)
                        accurate.extend(clipped.Edges)
            except Exception:continue
    try:
        runs=_wires(accurate)
        if not runs:
            if reference:raise ValueError("Projection retry could not recover the section geometry.")
            raise ProjectionMiss("Curves miss the faces or projection failed. Try Flip or Both Sides.")
        if any(distance(p,target)>ON_TOL or distance(p,swept)>ON_TOL
               for w in runs for e in w.Edges for p in e.discretize(101)):
            raise ValueError("Projected curve failed the face/direction tolerance check.")
        if not _covers_reference(runs,reference):
            raise ValueError("Projection retry did not recover every section run.")
        return runs
    except ValueError as error:
        # Prefer the original strict paths, then try Trim's topology-aware
        # intersection recovery if there was evidence of an actual hit.
        if reference_runs:return reference_runs
        if reference or accurate:
            try:
                recovered=_split_intersection_runs(faces,walls)
                if recovered and _covers_reference(recovered,reference):return recovered
            except Exception:
                pass
        raise error


def project_runs(curves,targets,mode="Along Direction",direction="Automatic",direction_ref=None,both=False,flip=False,cut_walls=None):
    """Project each independent input chain; never silently omit a missed chain.

    Automatic uses each sketch's own normal, trying its reverse only after a
    miss. An explicit Flip keeps its legacy meaning (reverse the sketch
    normal without guessing); explicit axes and reference directions do not
    auto-flip. Normal to Faces remains nearest-point projection.
    """
    if not curves:raise ValueError("Select curves.")
    faces=face_shapes(targets)
    automatic=mode=="Along Direction" and direction=="Automatic"
    if automatic:
        # Keep separate sketch placements, even when their edges touch.
        sources=[([ref],_direction("Automatic",None,[ref])) for ref in curves]
    else:
        d=None if mode=="Normal to Faces" else _direction(direction,direction_ref,curves)
        if d is not None:
            for obj,_ in curves:
                if obj.TypeId.startswith("Sketcher::") and abs(d.dot(_placement(obj).Rotation.multVec(V(0,0,1))))<1e-8:
                    raise ValueError("The projection direction lies in the sketch plane: "+obj.Label)
        # Preserve the existing cross-object connected-chain behavior. If
        # different source objects meet in a branch, treat them independently.
        try:
            _wires(_curve_edges(curves))
            sources=[(curves,d)]
        except ValueError:
            if len(curves)==1:raise
            sources=[([ref],d) for ref in curves]
    out=[]
    for refs,d in sources:
        labels=", ".join(o.Label for o,_ in refs)
        for i,wire in enumerate(_wires(_curve_edges(refs)),1):
            try:
                edges=wire.Edges
                if mode=="Normal to Faces":
                    runs=_normal_edges(edges,faces)
                else:
                    axis=-d if flip and not both else d
                    try:runs=_directional_chain(edges,faces,axis,both)
                    except ProjectionMiss:
                        if not automatic or flip or both:raise
                        axis=-axis
                        runs=_directional_chain(edges,faces,axis,False)
                    # A full linked projection can reuse the exact bounded
                    # cutter in Trim if a sewn seam prevents edge-only splitting.
                    if cut_walls is not None:cut_walls.extend(_sweep_walls(edges,faces,axis,both))
                if not runs:raise ValueError("No projected curve.")
                out.extend(runs)
            except ValueError as exc:
                raise ValueError("{} (chain {}): {}".format(labels,i,exc)) from exc
    if not out:raise ValueError("No projected curves.")
    return out


def _nearest_index(parts,p):
    if not _finite(p):raise ValueError("Invalid keep point.")
    ds=[distance(p,q) for q in parts];i=min(range(len(ds)),key=ds.__getitem__)
    if any(j!=i and abs(v-ds[i])<=TOL for j,v in enumerate(ds)):
        raise ValueError("Keep point is on a cut or between runs; pick inside one region.")
    return i


def _extend_on_face(edge,tip,tangent,faces):
    # Tangent line in the face parameter domain (same construction as
    # MitCad), ending outside its trimmed boundary for the boolean split.
    touching=[f for f in faces if distance(tip,f)<=ON_TOL]
    if not touching:return None
    face=touching[0]
    if any(distance(tip,e)<=ON_TOL for e in face.Edges):return None
    s=face.Surface;u,v=s.parameter(tip);du=s.getDN(u,v,1,0);dv=s.getDN(u,v,0,1)
    aa,ab,bb=du.dot(du),du.dot(dv),dv.dot(dv);det=aa*bb-ab*ab
    if det<=1e-12*aa*bb:return None
    r1,r2=tangent.dot(du),tangent.dot(dv)
    x=(bb*r1-ab*r2)/det;y=(aa*r2-ab*r1)/det
    u0,u1,v0,v1=face.ParameterRange
    limits=[]
    for t,d,lo,hi,periodic,period in ((u,x,u0,u1,s.isUPeriodic(),s.UPeriod if s.isUPeriodic() else None),
                                       (v,y,v0,v1,s.isVPeriodic(),s.VPeriod if s.isVPeriodic() else None)):
        if abs(d)<=1e-12:continue
        if periodic and hi-lo>=period()-1e-8:limits.append(period()/(2*abs(d)))
        else:limits.append(((hi-t) if d>0 else (lo-t))/d)
    reach=min((t for t in limits if t>1e-9),default=0.)
    if reach<=0:return None
    try:
        C=App.Base.Vector2d
        line=Part.Geom2d.Line2dSegment(C(u,v),C(u+x*reach,v+y*reach))
        return line.toShape(s)
    except Exception:
        if _planar(face):return Part.makeLine(tip,tip+tangent*reach)
        return None


def _on_surface_tools(edges,faces,extend):
    target=_compound(faces);tools=[]
    for e in edges:
        gap=max(distance(p,target) for p in e.discretize(65))
        if gap>ON_TOL:raise ValueError("Curve must lie on the source surface within 0.00001 mm.")
        tools.append(e)
    if extend:
        for w in _wires(edges):
            if w.isClosed():continue
            ep=[(e.valueAt(t),e,t) for e in w.Edges for t in (e.FirstParameter,e.LastParameter)]
            for p,e,t in ep:
                if sum((p-q).Length<=TOL for q,_,_ in ep)!=1:continue
                tangent=unit(e.tangentAt(t))*(-1 if abs(t-e.FirstParameter)<1e-12 else 1)
                extension=_extend_on_face(e,p,tangent,faces)
                if extension is not None:tools.append(extension)
    return tools


def _trim_cutters(source,kind,refs,offset,extend,direction,direction_ref):
    bb=source.BoundBox
    if kind in PLANE_NORMALS:
        n=PLANE_NORMALS[kind];return [_plane_face(n*offset,n,bb)]
    if kind=="Surface / Datum":
        if not refs:raise ValueError("Select a trimming surface, face or datum plane.")
        if len(refs)==1 and is_datum_plane(refs[0][0]):
            p,n=plane_from_ref((refs[0][0],[""]));return [_plane_face(p+n*offset,n,bb)]
        faces=face_shapes(refs)
        if abs(offset)>TOL:
            if len(faces)!=1 or not _planar(faces[0]):raise ValueError("Offset applies to a single planar trimming tool.")
            p,n=_planar(faces[0]);return [_plane_face(p+n*offset,n,bb)]
        return [_extended_face(f,bb) if extend else f for f in faces]
    edges=_curve_edges(refs)
    if kind=="Curves on surface":return _on_surface_tools(edges,source.Faces,extend)
    d=_direction(direction,direction_ref,refs)
    return _sweep_walls(edges,source.Faces,d,True,extend)


def _same_recovered_edge(a,b):
    # distToShape on a tolerant edge can report its displaced topological
    # vertex instead of the actual curve endpoint, even for an identical
    # curve. Compare the regenerated parameterized geometry directly.
    if abs(a.Length-b.Length)>ON_TOL:return False
    def points(e):
        lo,hi=e.FirstParameter,e.LastParameter
        return [e.valueAt(lo+(hi-lo)*i/32) for i in range(33)]
    x,y=points(a),points(b)
    return any(all((p-q).Length<=ON_TOL for p,q in zip(x,ys)) for ys in (y,list(reversed(y))))


def _projected_trim_walls(source,refs,source_obj):
    """Narrow retry for a complete linked, directional projection.

    Do not reconstruct a cutter from arbitrary edges, selected sub-runs,
    Keep Point results, other targets or a different source. Recreate the
    same bounded one/both-sided sweep on exactly the original target and
    verify the regenerated runs against the displayed projection.
    """
    if len(refs)!=1:return []
    tool,names=refs[0]
    if not tool or not isinstance(getattr(tool,"Proxy",None),ProjectedCurve):return []
    if str(tool.Projection)!="Along Direction" or tool.UseKeepPoint or tool.StatusMessage!="OK":return []
    if tool.Shape.isNull() or not tool.Shape.isValid():return []
    selected={n for n in names if n}
    if selected and selected!={"Edge"+str(i+1) for i in range(len(tool.Shape.Edges))}:return []
    targets=list(tool.Targets)
    if len(targets)!=1:return []
    target,subnames=targets[0]
    if not target or (target!=source_obj if source_obj is not None else not source.isSame(target.Shape)):return []
    picked={n for n in subnames if n}
    if picked and picked!={"Face"+str(i+1) for i in range(len(source.Faces))}:return []
    original_edges=_curve_edges(refs)
    # Only retry the specific sewn-boundary problem; preserve the normal
    # on-surface Trim validation for ordinary curves and other failures.
    if all(distance(p,source)<=ON_TOL for e in original_edges for p in e.discretize(65)):return []
    walls=[]
    runs=project_runs(tool.Curves,tool.Targets,str(tool.Projection),str(tool.Direction),
                      tool.DirectionReference,tool.BothSides,tool.Flip,cut_walls=walls)
    rebuilt=[e for w in runs for e in w.Edges]
    # Insist on identical geometry in both directions, including all runs.
    if len(rebuilt)!=len(original_edges):return []
    unmatched=list(rebuilt)
    for edge in original_edges:
        match=next((i for i,f in enumerate(unmatched) if _same_recovered_edge(edge,f)),None)
        if match is None:return []
        unmatched.pop(match)
    return walls


def trim_regions(source,kind,refs=(),offset=0.,extend=True,direction="Automatic",direction_ref=None,source_obj=None):
    if not source.Faces or source.Solids or not source.isValid():
        raise ValueError("Trim Surface needs a valid surface or shell (not a solid).")
    try:
        cutters=_trim_cutters(source,kind,refs,offset,extend,direction,direction_ref)
        return _trim_with_cutters(source,kind,cutters)
    except ValueError as error:
        if kind=="Curves on surface":
            try:
                walls=_projected_trim_walls(source,refs,source_obj)
                if walls:return _trim_with_cutters(source,"Sketch curves",walls)
            except Exception:
                pass
        raise error


def _trim_with_cutters(source,kind,cutters):
    originals=list(source.Faces)
    if not cutters:raise ValueError("Select a trimming tool.")
    # Pass individual faces so GFA's provenance map unambiguously identifies
    # all target fragments; the cutting tool never becomes result geometry.
    result,history=originals[0].generalFuse(originals[1:]+cutters,ON_TOL if kind=="Curves on surface" else TOL)
    fragments=[]
    for original,images in zip(originals,history):
        fs=[f for s in images for f in s.Faces]
        if not fs:fs=[f for f in result.Faces if f.isSame(original)]
        if not fs:raise ValueError("Trim could not identify the original surface fragments.")
        for f in fs:
            if not any(f.isSame(g) for g in fragments):fragments.append(f)
    if abs(sum(f.Area for f in fragments)-source.Area)>max(1e-5,source.Area*1e-5):
        raise ValueError("Trim lost or duplicated source surface area.")
    cutter=_compound(cutters);groups=list(range(len(fragments)));cut_edge=False
    def root(i):
        while groups[i]!=i:i=groups[i]
        return i
    for i,f in enumerate(fragments):
        for j,g in enumerate(fragments[:i]):
            for e in f.Edges:
                if not any(e.isSame(other) for other in g.Edges):continue
                # Shared edges lying on the cutting tool are separators.
                if all(distance(p,cutter)<=ON_TOL*2 for p in e.discretize(5)):
                    cut_edge=True;continue
                groups[root(i)]=root(j);break
    components={}
    for i,f in enumerate(fragments):components.setdefault(root(i),[]).append(f)
    if len(components)<2 or (len(fragments)<=len(originals) and not cut_edge):
        raise ValueError("The tool does not separate the surface into regions.")
    parts=[]
    for ff in components.values():
        part=ff[0] if len(ff)==1 else Part.Shell(ff)
        if not part.isValid():raise ValueError("Trim produced an invalid region.")
        part.check(True);parts.append(part)
    return parts


def _set_result(obj,shape):
    if shape.isNull() or not shape.isValid():raise ValueError("Invalid modelling result.")
    obj.Shape=shape;obj.StatusMessage="OK"


class SurfaceTrim:
    def __init__(self,obj):
        group="Trim"
        obj.addProperty("App::PropertyLinkGlobal","Source",group)
        obj.addProperty("App::PropertyLinkSubListGlobal","Tools",group)
        obj.addProperty("App::PropertyEnumeration","ToolType",group);obj.ToolType=list(TRIM_TOOLS)
        obj.addProperty("App::PropertyDistance","Offset",group)
        obj.addProperty("App::PropertyBool","Extend",group);obj.Extend=True
        obj.addProperty("App::PropertyEnumeration","Direction",group);obj.Direction=list(DIRECTIONS)
        obj.addProperty("App::PropertyLinkSubGlobal","DirectionReference",group)
        obj.addProperty("App::PropertyVectorList","KeepPoints",group,"Region picks in the source object's local coordinates.")
        obj.addProperty("App::PropertyString","StatusMessage",group);obj.setEditorMode("StatusMessage",1)
        obj.Proxy=self

    def regions(self,obj):
        if not obj.Source:raise ValueError("Select the surface to trim.")
        if any(o==obj.Source for o,_ in obj.Tools):raise ValueError("A surface cannot trim itself.")
        try:
            return trim_regions(_world_shape(obj.Source,""),str(obj.ToolType),obj.Tools,obj.Offset.Value,
                                obj.Extend,str(obj.Direction),obj.DirectionReference,source_obj=obj.Source)
        except Exception as exc:
            # Pre-update projection features may still hold a polygonal
            # C0 section. Do not silently change their EdgeN references.
            if str(obj.ToolType)=="Curves on surface":
                for tool,names in obj.Tools:
                    if tool is None or not isinstance(getattr(tool,"Proxy",None),ProjectedCurve):continue
                    if any(isinstance(e.Curve,Part.BSplineCurve) and str(e.Curve.Continuity).endswith("C0")
                           for e in tool.Shape.Edges):
                        raise ValueError(str(exc)+" Recompute the Projected Curve and check the trimming edge selection.") from exc
            raise

    def picked(self,obj,parts):
        pl=_placement(obj.Source)
        return sorted({_nearest_index(parts,pl.multVec(p)) for p in obj.KeepPoints})

    def execute(self,obj):
        try:
            parts=self.regions(obj);keep=self.picked(obj,parts)
            if not keep:raise ValueError("Click the region(s) to keep.")
            _set_result(obj,_compound([parts[i] for i in keep]))
        except Exception as e:
            obj.Shape=Part.Shape();obj.StatusMessage=str(e)

    def dumps(self):return None
    def loads(self,state):pass


class ProjectedCurve:
    def __init__(self,obj):
        group="Projection"
        obj.addProperty("App::PropertyLinkSubListGlobal","Curves",group)
        obj.addProperty("App::PropertyLinkSubListGlobal","Targets",group)
        obj.addProperty("App::PropertyEnumeration","Projection",group);obj.Projection=list(PROJECTIONS)
        obj.addProperty("App::PropertyEnumeration","Direction",group);obj.Direction=list(DIRECTIONS)
        obj.addProperty("App::PropertyLinkSubGlobal","DirectionReference",group)
        obj.addProperty("App::PropertyBool","BothSides",group)
        obj.addProperty("App::PropertyBool","Flip",group)
        obj.addProperty("App::PropertyBool","UseKeepPoint",group)
        obj.addProperty("App::PropertyVector","KeepPoint",group)
        obj.addProperty("App::PropertyString","StatusMessage",group);obj.setEditorMode("StatusMessage",1)
        obj.Proxy=self

    def runs(self,obj):
        return project_runs(obj.Curves,obj.Targets,str(obj.Projection),str(obj.Direction),
                            obj.DirectionReference,obj.BothSides,obj.Flip)

    def execute(self,obj):
        try:
            runs=self.runs(obj)
            if obj.UseKeepPoint and str(obj.Projection)=="Along Direction":
                runs=[runs[_nearest_index(runs,obj.KeepPoint)]]
            _set_result(obj,_compound(runs))
        except Exception as e:
            obj.Shape=Part.Shape();obj.StatusMessage=str(e)

    def dumps(self):return None
    def loads(self,state):pass


def create_trim(doc,source=None):
    obj=doc.addObject("Part::FeaturePython","CampsmithTrim");obj.Label="Trim Surface"
    SurfaceTrim(obj)
    if source:obj.Source=source
    return obj


def create_projection(doc,curves=(),targets=()):
    obj=doc.addObject("Part::FeaturePython","CampsmithProjectedCurve");obj.Label="Projected Curve"
    ProjectedCurve(obj);obj.Curves=normalize_refs(curves);obj.Targets=normalize_refs(targets)
    return obj

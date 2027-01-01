# SPDX-License-Identifier: LGPL-2.1-or-later
"""Endpoint-constrained lofts built from FreeCAD's native through-sections surface.

The cross-section geometry is retained. Endpoint derivative rows of the
rational B-spline are replaced; for internal sections, local C2 knot support
keeps the adjustment outside those sections. No MITCAD code or binary needed.
"""
import math
import FreeCAD as App
import Part

CONDITIONS = ("Free", "Direction", "Tangent to Face", "Perpendicular to Face")
V = App.Vector


def unit(v):
    if v.Length < 1e-10:
        raise ValueError("A direction is undefined at the profile.")
    return v * (1.0 / v.Length)


def sample_wire(wire, n=13):
    return [edge.valueAt(edge.FirstParameter + (edge.LastParameter-edge.FirstParameter)*i/(n-1))
            for edge in wire.Edges for i in range(n)]


def distance(p, shape):
    return Part.Vertex(p).distToShape(shape)[0]


def plane_normal(wire, obj):
    # For a line, findPlane() is ambiguous. Prefer the sketch's actual plane.
    if obj.isDerivedFrom("Sketcher::SketchObject"):
        n = obj.getGlobalPlacement().Rotation.multVec(V(0,0,1))
        origin = sample_wire(wire, 3)[0]
        if max(abs((p-origin).dot(n)) for p in sample_wire(wire, 5)) < 1e-5:
            return unit(n)
    plane = wire.findPlane()
    if plane is None:
        raise ValueError("This condition needs a planar profile or an adjacent support face.")
    return unit(plane.Axis)


def _support_faces(ref, wire, obj):
    """Resolve an explicit common face or one actual support per profile edge.

    A source surface may have a different adjacent face at every edge.
    Ambiguous interior edges require an explicit support; never substitute
    the sketch plane for an unrelated or ambiguous surface.
    """
    from .loft import _world_shape
    if ref and ref[0]:
        names=ref[1] if isinstance(ref[1],(list,tuple)) else [ref[1]]
        faces=[_world_shape(ref[0],name) for name in names if name]
        if not faces or any(f.ShapeType!="Face" for f in faces):
            raise ValueError("Select a support face.")
    elif hasattr(obj,"Shape") and obj.Shape.Faces:
        faces=_world_shape(obj,"").Faces
    else:
        return []
    matched=[]
    tol=0.001
    for edge in wire.Edges:
        # Match the complete edge, not only its endpoints (which can touch
        # several neighboring faces).
        pts=[edge.valueAt(edge.FirstParameter+(edge.LastParameter-edge.FirstParameter)*i/6) for i in range(7)]
        candidates=[f for f in faces if max(distance(p,f) for p in pts)<tol]
        if not candidates:
            raise ValueError("Every end-profile edge must touch an adjacent support face.")
        if len(candidates)>1:
            raise ValueError("More than one support face meets a profile edge. Select the intended face.")
        if not any(candidates[0].isSame(f) for f in matched):matched.append(candidates[0])
    return matched


class EndCondition:
    def __init__(self, kind, magnitude, angle, face_ref, wire, neighbor, obj):
        if kind not in CONDITIONS and kind != "FixedDirection":
            raise ValueError("Unknown end condition: " + str(kind))
        if magnitude <= 0:
            raise ValueError("End magnitude must be positive.")
        self.kind, self.magnitude, self.angle = kind, magnitude, math.radians(angle)
        self.wire, self.neighbor = wire, neighbor
        self.center = wire.CenterOfMass
        self.toward = neighbor.CenterOfMass - self.center
        self.span = self.toward.Length
        if self.span < 1e-7:
            # Nonparallel sections can have the same centroid; estimate span.
            self.span = max(wire.BoundBox.DiagonalLength, neighbor.BoundBox.DiagonalLength)*0.25
        if self.span < 1e-7:
            raise ValueError("Coincident or degenerate profiles.")
        self.faces = []
        self.normal = None
        self.implicit_plane=False
        if kind == "FixedDirection":
            self.normal = unit(face_ref)
            return
        if kind in ("Tangent to Face", "Perpendicular to Face"):
            self.faces = _support_faces(face_ref, wire, obj)
        if kind != "Free" and not self.faces:
            self.normal = plane_normal(wire, obj)
            if self.normal.dot(self.toward) < 0:
                self.normal = -self.normal
            if kind=="Tangent to Face":
                self.implicit_plane=True
                # Closed planar sketches behave like their filled planar
                # support. This selects the same outward extension as a
                # real patch face rather than an arbitrary direction.
                if wire.isClosed():
                    self.faces=[Part.Face(wire)]

    @property
    def face(self):
        # Existing fitting code uses this property only to ask if there is
        # an actual support. Keep an explicit list for multi-face sections.
        return self.faces[0] if self.faces else None

    def support_at(self,p):
        if not self.faces:return None
        if len(self.faces)==1:return self.faces[0]
        return min(self.faces,key=lambda f:distance(p,f))

    def support_for_boundary(self,s,v):
        if len(self.faces)<2:return self.face
        a,b,_,_=s.bounds()
        points=[s.value(a+(b-a)*i/6,v) for i in range(1,6)]
        candidates=[f for f in self.faces if all(distance(p,f)<.001 for p in points)]
        return candidates[0] if len(candidates)==1 else None

    def normal_at(self,p,support=None):
        support=support if support is not None else self.support_at(p)
        if support is not None:
            u,v=support.Surface.parameter(p)
            n=unit(support.normalAt(u,v))
            return -n if n.dot(self.toward)<0 else n
        return self.normal

    def direction(self, p, tangent, support=None):
        t = unit(tangent)
        support=support if support is not None else self.support_at(p)
        n=self.normal_at(p,support)
        if self.kind in ("Perpendicular to Face","FixedDirection"):
            return n
        cross = unit(n.cross(t))
        if self.kind == "Direction":
            if self.wire.isClosed():
                radial = p - self.center
                if cross.dot(radial) < 0:
                    cross = -cross
            # For a closed multi-edge planar profile, use the common radial
            # vector at corners to preserve the seams of neighboring faces.
            if self.wire.isClosed() and len(self.wire.Edges) > 1:
                radial = p-self.center
                radial = radial - n*radial.dot(n)
                if radial.Length > 1e-8:
                    cross = unit(radial)
            return unit(n*math.cos(self.angle) + cross*math.sin(self.angle))
        # Tangent extension: leave the support face, not back into it.
        if support is None:
            # Open planar sketches have no bounded support face. Orient the
            # in-plane extension toward the projected next-section center.
            if cross.dot(self.toward)<0:cross=-cross
            return cross
        step = max(self.span*0.0001, 0.001)
        plus = distance(p + cross*step, support)
        minus = distance(p - cross*step, support)
        if abs(plus-minus) > step*0.1:
            if minus > plus:
                cross = -cross
        elif cross.dot(self.toward) < 0:
            cross = -cross
        return cross


def _iso_error(s, direction, fixed, low, high, wire):
    return max(distance(s.value(low+(high-low)*i/4,fixed) if direction=="v"
                        else s.value(fixed,low+(high-low)*i/4), wire)
               for i in range(5))


def _orient_surface(face, start, end, tolerance):
    nurbs = face.toNurbs().Faces[0]
    s = nurbs.Surface.copy()
    a,b,c,d = nurbs.ParameterRange
    # Analytic faces are first converted and clipped to their original bounds.
    s.segment(a,b,c,d)
    a,b,c,d = s.bounds()
    candidates = []
    for axis, low, high, first, last in (("v",a,b,c,d),("u",c,d,a,b)):
        direct=max(_iso_error(s,axis,first,low,high,start),_iso_error(s,axis,last,low,high,end))
        reverse=max(_iso_error(s,axis,last,low,high,start),_iso_error(s,axis,first,low,high,end))
        candidates.extend([(direct,axis,False),(reverse,axis,True)])
    error, axis, reverse = min(candidates)
    if error > tolerance:
        raise ValueError("Could not match the loft face to the end profiles.")
    if axis == "u":
        s.exchangeUV()
    # A periodic U curve is valid. Clamp it so its basis can be evaluated
    # with an ordinary B-spline curve and endpoints can share coefficients.
    if s.isUPeriodic():
        s.setUNotPeriodic()
        s.segment(*s.bounds())
    if s.isVPeriodic():
        raise ValueError("Closed longitudinal surfaces have no end conditions.")
    return s, reverse


def _inner_params(s, wires, tolerance):
    a,b,c,d = s.bounds()
    params = []
    for w in wires:
        for p in sample_wire(w, 9):
            try:
                u,v = s.parameter(p)
                if (a-1e-7 <= u <= b+1e-7 and c+1e-8 < v < d-1e-8
                    and (s.value(u,v)-p).Length < tolerance):
                    params.append(v)
            except Exception:
                continue
    return params


def _basis(s, row):
    """Rational U basis functions of the endpoint row, using OCCT evaluation."""
    count = s.NbUPoles
    weights = [s.getWeight(i,row) for i in range(1,count+1)]
    curves = []
    for i in range(count):
        curve = Part.BSplineCurve()
        curve.buildFromPolesMultsKnots(
            [V(1 if j==i else 0,0,0) for j in range(count)],
            s.getUMultiplicities(), s.getUKnots(), s.isUPeriodic(), s.UDegree, weights)
        curves.append(curve)
    return weights, curves


def _fit_row(s, condition, at_low, adjacent_v, tolerance):
    import numpy as np
    a,b,c,d = s.bounds()
    boundary = 1 if at_low else s.NbVPoles
    row = 2 if at_low else s.NbVPoles-1
    v = c if at_low else d
    vknots = s.getVKnots()
    knot_span = (min(k for k in vknots if k>c+1e-12)-c if at_low
                 else d-max(k for k in vknots if k<d-1e-12))
    interval = abs(adjacent_v-v)
    displacement = condition.span * condition.magnitude * knot_span / (s.VDegree * interval)
    if displacement < 1e-10:
        raise ValueError("End condition produces a zero derivative.")
    support=condition.support_for_boundary(s,v)
    weights, basis = _basis(s, boundary)
    count = s.NbUPoles
    # A constant normal is exact and requires no numerical solve.
    if condition.kind in ("Direction","Perpendicular to Face","FixedDirection") and condition.face is None and abs(condition.angle)<1e-12:
        vectors = [condition.normal*displacement]*count
    else:
        samples = max(31, 3*count)
        us = [a+(b-a)*i/(samples-1) for i in range(samples)]
        matrix = np.array([[curve.value(u).x for curve in basis] for u in us])
        directions = [condition.direction(s.value(u,v),s.getDN(u,v,1,0),support)*displacement for u in us]
        rhs = np.array([[p.x,p.y,p.z] for p in directions])
        # Impose the two endpoint vectors exactly, keeping adjacent patch
        # seams aligned wherever end-condition directions are compatible.
        if count >= 2 and abs(matrix[0,0]-1)<1e-7 and abs(matrix[-1,-1]-1)<1e-7:
            result = np.zeros((count,3))
            result[0],result[-1] = rhs[0],rhs[-1]
            if count>2:
                result[1:-1] = np.linalg.lstsq(matrix[:,1:-1],
                    rhs-matrix[:,[0]]*result[0]-matrix[:,[-1]]*result[-1],rcond=None)[0]
        else:
            result = np.linalg.lstsq(matrix,rhs,rcond=None)[0]
        vectors = [V(*map(float,p)) for p in result]
    for i, vec in enumerate(vectors,1):
        pole = s.getPole(i,boundary)+vec
        # The adjacent row shares endpoint weights: derivative is an exact
        # rational combination of the fitted derivative vectors.
        if s.isURational() or s.isVRational():
            s.setPole(i,row,pole,weights[i-1])
        else:
            s.setPole(i,row,pole)
    # Validate at additional sample positions, comparing *surface planes*
    # for face conditions rather than simply looking at the control points.
    for i in range(33):
        u = a+(b-a)*i/32
        point = s.value(u,v)
        deriv = s.getDN(u,v,0,1)*(1 if at_low else -1)
        expected = condition.direction(point,s.getDN(u,v,1,0),support)
        if deriv.Length < 1e-9:
            raise ValueError("An endpoint derivative became singular.")
        if condition.face or condition.implicit_plane:
            n=condition.normal_at(point,support)
            surf_n=unit(s.normal(u,v))
            err=(1-abs(surf_n.dot(n))) if condition.kind=="Tangent to Face" else abs(surf_n.dot(n))
            allowed=(1-math.cos(math.radians(0.5))) if condition.kind=="Tangent to Face" else math.sin(math.radians(0.5))
            if err>allowed:
                raise ValueError("Support-face continuity could not be verified within 0.5 degrees.")
        elif unit(deriv).dot(expected) < math.cos(math.radians(0.5)):
            raise ValueError("Endpoint direction could not be verified within 0.5 degrees.")


def constrained_loft(base, wires, profiles, start_spec, end_spec, max_degree):
    """Rebuild the native loft's NURBS faces with constrained boundary rows."""
    start = EndCondition(*start_spec, wires[0],wires[1], profiles[0][0])
    end = EndCondition(*end_spec, wires[-1],wires[-2], profiles[-1][0])
    tolerance = max(1e-4,base.BoundBox.DiagonalLength*2e-6)
    min_degree = 4 if len(wires)>2 else 3
    if max_degree < min_degree:
        raise ValueError("End conditions need Maximum degree at least {}.".format(min_degree))
    faces = []
    for original in base.Faces:
        s, reverse = _orient_surface(original,wires[0],wires[-1],tolerance)
        low,high = (end,start) if reverse else (start,end)
        a,b,c,d = s.bounds()
        # Higher U degree and small knot spans fit varying support directions.
        udegree = max(s.UDegree, 3 if any(x.kind!="Free" and (x.face or x.implicit_plane or abs(x.angle)>1e-12) for x in (low,high)) else s.UDegree)
        s.increaseDegree(udegree,max(s.VDegree,min_degree))
        if udegree<5 and any(x.face or x.implicit_plane or abs(x.angle)>1e-12 for x in (low,high)):
            for k in (a+(b-a)*i/8 for i in range(1,8)):
                s.insertUKnot(k,1,1e-10)
        if len(wires)>2:
            params = _inner_params(s,wires[1:-1],tolerance)
            if not params:
                raise ValueError("Could not locate intermediate profiles on a loft face.")
            lo_next,hi_next=min(params),max(params)
            if low.kind!="Free":
                s.insertVKnot(c+0.8*(lo_next-c),s.VDegree-2,1e-10)
            if high.kind!="Free":
                s.insertVKnot(d-0.8*(d-hi_next),s.VDegree-2,1e-10)
        else:
            lo_next,hi_next=d,c
        if low.kind!="Free":
            _fit_row(s,low,True,lo_next,tolerance)
        if high.kind!="Free":
            _fit_row(s,high,False,hi_next,tolerance)
        face=s.toShape()
        if not face.isValid():
            raise ValueError("End condition created an invalid face.")
        faces.append(face)
    if len(faces)==1:
        shape=Part.makeShell(faces)
    else:
        shape=Part.makeCompound(faces)
        shape.sewShape()
        if len(shape.Shells)!=1 or len(shape.Shells[0].Faces)!=len(faces):
            raise ValueError("End conditions caused a seam between loft faces.")
        shape=shape.Shells[0]
    for w in wires:
        if max(distance(p,shape) for p in sample_wire(w,17))>tolerance:
            raise ValueError("A section could not be preserved; reduce magnitude or use Free.")
    return shape

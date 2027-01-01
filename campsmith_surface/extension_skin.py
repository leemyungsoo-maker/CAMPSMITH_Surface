# SPDX-License-Identifier: LGPL-2.1-or-later
"""Matched-basis G1 loft extending a source surface boundary.

For smooth closed planar contours and translated ruled neighbors, construct
one compatible spline basis for all sections. Shared control rows guarantee
continuity across longitudinal patch seams rather than correcting a native
loft's independently parameterized faces.
"""
import math
import FreeCAD as App
import Part
from .end_conditions import EndCondition,unit,distance
from .smooth_skin import Contour,_align,_fit,FIT_TOL


def eligible(wires,profiles,modes,st,en,degree,g1):
    if degree<5 or (not g1 and "Ruled" in modes) or len(wires)<2 or len(wires)>6:return False
    # Use the matched path for face/plane tangencies at either end.
    if st[0]!="Tangent to Face" and en[0]!="Tangent to Face":return False
    if any(a==b=="Ruled" for a,b in zip(modes,modes[1:])):return False
    if len({len(w.Edges) for w in wires})==1:return False
    if not all(w.isClosed() for w in wires):return False
    planes=[w.findPlane() for w in wires]
    if any(p is None for p in planes):return False
    n=unit(planes[0].Axis)
    if any(abs(unit(p.Axis).dot(n))<1-1e-9 for p in planes):return False
    try:
        for w in wires:Contour(w)
    except ValueError:return False
    return True


def _check_match(f,g,vertical):
    u0,u1,v0,v1=f.ParameterRange;x0,x1,y0,y1=g.ParameterRange
    for i in range(17):
        t=i/16
        p1=(u1,v0+(v1-v0)*t) if vertical else (u0+(u1-u0)*t,v1)
        p2=(x0,y0+(y1-y0)*t) if vertical else (x0+(x1-x0)*t,y0)
        if (f.valueAt(*p1)-g.valueAt(*p2)).Length>1e-6 or abs(unit(f.normalAt(*p1)).dot(unit(g.normalAt(*p2))))<math.cos(math.radians(.05)):
            raise ValueError("Matched extension seam failed G1 verification.")


def _constant_end(condition,contour,curve,sign):
    # In the most common extension use case, the boundary belongs to a
    # preceding ruled/extruded surface. Its tangent extension is a constant
    # vector along the extrusion axis. Verify the entire boundary.
    vectors=[]
    for i in range(65):
        p,t=contour.evaluate(i/64)
        vectors.append(condition.direction(p,t))
    ref=vectors[0]
    if min(ref.dot(v) for v in vectors)<math.cos(math.radians(.01)):
        return None
    return [ref*(sign*condition.magnitude)]*curve.NbPoles


def _fit_end(condition,contour,curve,sign):
    """Fit a varying direction field in the shared periodic-seam basis.

    The clamped curve's first/last vector and its first derivatives are
    constrained equal at the seam. Thus all adjacent longitudinal patches
    have matching control-row derivatives, including the closing seam.
    """
    constant=_constant_end(condition,contour,curve,sign)
    if constant is not None:return constant
    import numpy as np
    V=App.Vector
    count=curve.NbPoles;knots=curve.getKnots();mults=curve.getMultiplicities()
    if count<4:raise NotImplementedError("Endpoint direction field needs a richer basis.")
    basis=[]
    for i in range(count):
        c=Part.BSplineCurve()
        c.buildFromPolesMultsKnots([V(float(i==j),0,0) for j in range(count)],mults,knots,False,curve.Degree)
        basis.append(c)
    ts=sorted(set([0.,1.]+[a+(b-a)*i/5 for a,b in zip(knots,knots[1:]) for i in range(5)]))
    matrix=np.array([[b.value(t).x for b in basis] for t in ts])
    rhs=[]
    for t in ts:
        p,d=contour.evaluate(t);v=condition.direction(p,d)*condition.magnitude*sign
        rhs.append([v.x,v.y,v.z])
    # Exact closure in the derivative field, including at the artificial
    # clamped seam. Other knot joins are already C1 by construction.
    ratio=(knots[-1]-knots[-2])/(knots[1]-knots[0])
    transform=np.zeros((count,count-2));transform[:count-2,:]=np.eye(count-2)
    transform[-1,0]=1.
    transform[-2,0]=1.+ratio;transform[-2,1]=-ratio
    result=transform@np.linalg.lstsq(matrix@transform,np.array(rhs),rcond=None)[0]
    vectors=[V(*map(float,x)) for x in result]
    field=Part.BSplineCurve()
    field.buildFromPolesMultsKnots(vectors,mults,knots,False,curve.Degree)
    for a,b in zip(knots,knots[1:]):
        for i in range(1,5):
            t=a+(b-a)*i/5;p,d=contour.evaluate(t)
            target=condition.direction(p,d)*sign
            if unit(field.value(t)).dot(target)<math.cos(math.radians(.5)):
                raise NotImplementedError("Matched endpoint direction field could not be fitted within 0.5 degrees.")
    return vectors


def matched_extension(wires,profiles,modes,st,en,degree):
    from .segments import translated_vector
    contours=[Contour(w) for w in wires]
    # Align all profiles to the first, independent of the seams on later
    # sketches. Identical translated contours must preserve correspondence.
    for a,b in zip(contours,contours[1:]):_align(a,b)
    curves,joins=_fit(contours)
    poles=[c.getPoles() for c in curves]
    lengths=[(b.CenterOfMass-a.CenterOfMass).Length for a,b in zip(wires,wires[1:])]
    if min(lengths)<1e-6:raise ValueError("Coincident section centers in matched extension.")
    secants=[[(b-a)*(1./l) for a,b in zip(p,q)] for p,q,l in zip(poles,poles[1:],lengths)]
    # Shared derivative at each interior smooth profile.
    ds=[secants[0]]
    for i in range(1,len(wires)-1):
        ds.append([(b-a)*(1./(lengths[i-1]+lengths[i])) for a,b in zip(poles[i-1],poles[i+1])])
    ds.append(secants[-1])
    for i,mode in enumerate(modes):
        if mode=="Ruled":
            v=translated_vector(wires[i],wires[i+1],1e-4)
            # Translated profiles should also have identical matched poles.
            if max((a+v-b).Length for a,b in zip(poles[i],poles[i+1]))>2*FIT_TOL:
                raise ValueError("Ruled extension profiles could not be matched by translation.")
            # Retain exact translation of the compatible fitted contour.
            poles[i+1]=[p+v for p in poles[i]]
            ds[i]=ds[i+1]=[v*(1./lengths[i])]*len(poles[i])
    conditions=[]
    for k,spec,sign,neighbor in ((0,st,1,1),(len(wires)-1,en,-1,len(wires)-2)):
        outer_mode=modes[0 if k==0 else -1]
        if outer_mode=="Ruled" or spec[0]=="Free":continue
        condition=EndCondition(*spec,wires[k],wires[neighbor],profiles[k][0])
        fitted=_fit_end(condition,contours[k],curves[k],sign)
        ds[k]=fitted;conditions.append((k,condition))
    basis=curves[0]
    groups=[]
    for i,mode in enumerate(modes):
        p,q=poles[i],poles[i+1];l=lengths[i]
        if mode=="Ruled":
            rows=[[a,b] for a,b in zip(p,q)];vd=1
        else:
            rows=[[a,a+da*(l/3),b-db*(l/3),b]
                  for a,b,da,db in zip(p,q,ds[i],ds[i+1])]
            vd=3
        s=Part.BSplineSurface()
        s.buildFromPolesMultsKnots(rows,basis.getMultiplicities(),[vd+1,vd+1],
                                   basis.getKnots(),[0.,1.],False,False,5,vd)
        parts=[]
        for low,high in zip(joins,joins[1:]):
            piece=s.copy();piece.segment(low,high,0.,1.)
            f=piece.toShape()
            if not f.isValid():raise ValueError("Invalid matched extension face.")
            parts.append(f)
        groups.append(parts)
    for faces in groups:
        for f,g in zip(faces,faces[1:]+faces[:1]):_check_match(f,g,True)
    for first,second in zip(groups,groups[1:]):
        for f,g in zip(first,second):_check_match(f,g,False)
    # Verify requested actual support tangent planes on every new boundary.
    for k,condition in conditions:
        if condition.kind not in ("Tangent to Face","Perpendicular to Face"):continue
        faces=groups[0] if k==0 else groups[-1]
        for f in faces:
            a,b,c,d=f.ParameterRange;v=c if k==0 else d
            for i in range(1,16):
                u=a+(b-a)*i/16
                n=condition.normal_at(f.valueAt(u,v))
                dot=abs(unit(f.normalAt(u,v)).dot(n))
                if (condition.kind=="Tangent to Face" and dot<math.cos(math.radians(.5))) or (condition.kind=="Perpendicular to Face" and dot>math.sin(math.radians(.5))):
                    raise ValueError("Matched extension support continuity was not verified.")
    faces=[f for group in groups for f in group]
    shell=Part.makeShell(faces)
    if shell.ShapeType!="Shell" or not shell.isValid() or len(shell.Faces)!=len(faces) or shell.isClosed():
        raise ValueError("Matched extension did not create one valid open shell.")
    # All source sections are still checked after surface construction.
    from .end_conditions import sample_wire
    for wire in wires:
        if max(distance(p,shell) for p in sample_wire(wire,17))>1e-4:
            raise ValueError("Matched extension could not preserve a profile.")
    return shell

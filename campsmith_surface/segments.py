# SPDX-License-Identifier: LGPL-2.1-or-later
"""Mixed ruled/smooth lofts with verified G1 transitions."""
import math
import Part
from .end_conditions import constrained_loft, distance, sample_wire, unit

SPAN_MODES=("Smooth","Ruled")
FREE=("Free",1.0,0.0,None)


def translated_vector(source,target,tol):
    """Confirm both wires are identical under one translation; return vector."""
    v=target.CenterOfMass-source.CenterOfMass
    if v.Length<tol or abs(source.Length-target.Length)>tol:
        raise ValueError("G1 at a ruled junction needs identical translated profiles.")
    shifted=source.copy();shifted.translate(v)
    if (max(distance(p,target) for p in sample_wire(shifted,21))>tol or
        max(distance(p,shifted) for p in sample_wire(target,21))>tol):
        raise ValueError("Automatic G1 at a ruled junction currently needs identical translated profiles.")
    return v


def _check_g1(wire,a,b,tol):
    """Both sides' tangent planes must agree on each matched profile edge."""
    target=math.cos(math.radians(.5))
    for edge in wire.Edges:
        for i in range(1,12):
            u=edge.FirstParameter+(edge.LastParameter-edge.FirstParameter)*i/12
            p=edge.valueAt(u)
            side=[]
            for shape in (a,b):
                normals=[]
                for face in shape.Faces:
                    if distance(p,face)<=tol:
                        try:
                            x,y=face.Surface.parameter(p);normals.append(unit(face.normalAt(x,y)))
                        except Exception: pass
                if not normals:
                    raise ValueError("Could not verify a mixed loft junction.")
                side.append(normals)
            if (any(max(abs(n.dot(m)) for m in side[1])<target for n in side[0]) or
                any(max(abs(n.dot(m)) for m in side[0])<target for n in side[1])):
                raise ValueError("A mixed loft junction did not meet G1 within 0.5 degrees.")


def mixed_loft(wires, profiles, modes, max_degree, start_spec, end_spec, g1=True):
    """Each Ruled interval is straight; contiguous Smooth intervals form one run."""
    count=len(wires)
    if len(modes)!=count-1 or any(m not in SPAN_MODES for m in modes):
        raise ValueError("There must be one Smooth/Ruled setting for every profile pair.")
    from .smooth_skin import eligible, common_skin
    if eligible(wires,modes,g1):
        return common_skin(wires,max_degree)
    scale=max(w.BoundBox.DiagonalLength for w in wires)
    tol=max(1e-4,scale*2e-6)
    chunks=[]
    i=0
    while i<count-1:
        mode=modes[i];j=i+1
        if mode=="Smooth":
            while j<count-1 and modes[j]=="Smooth":j+=1
        segment=wires[i:j+1]
        base=Part.makeLoft(segment, False, mode=="Ruled", False,int(max_degree))
        if base.isNull() or not base.isValid() or not base.Faces:
            raise ValueError("Failed loft between profiles {} and {}.".format(i+1,j+1))
        if mode=="Smooth":
            st=start_spec if i==0 else FREE
            en=end_spec if j==count-1 else FREE
            if g1 and i>0 and modes[i-1]=="Ruled":
                along=translated_vector(wires[i-1],wires[i],tol)
                st=("FixedDirection",1.0,0.0,along)
            if g1 and j<count-1 and modes[j]=="Ruled":
                along=translated_vector(wires[j+1],wires[j],tol)
                en=("FixedDirection",1.0,0.0,along)
            if st[0]!="Free" or en[0]!="Free":
                base=constrained_loft(base,segment,profiles[i:j+1],st,en,int(max_degree))
        chunks.append((i,j,mode,base))
        i=j
    if g1:
        for left,right in zip(chunks,chunks[1:]):
            if left[2]!=right[2]:
                _check_g1(wires[left[1]],left[3],right[3],tol)
    shape=Part.makeCompound([face for _,_,_,s in chunks for face in s.Faces])
    shape.sewShape()
    if len(shape.Shells)!=1 or len(shape.Faces)!=sum(len(s.Faces) for _,_,_,s in chunks):
        raise ValueError("The loft segments could not be sewn into one shell.")
    shell=shape.Shells[0]
    if not shell.isValid() or shell.Solids:
        raise ValueError("The mixed loft is not a valid surface shell.")
    return shell

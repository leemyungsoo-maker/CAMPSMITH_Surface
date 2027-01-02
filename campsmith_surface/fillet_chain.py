# SPDX-License-Identifier: LGPL-2.1-or-later
"""Expand selected fillet edges through unambiguous tangent continuations."""
import math
import Part

# Small angular tolerance accommodates spline endpoint evaluations without
# turning a deliberately angled corner into a tangent chain.
TANGENT_COS = math.cos(math.radians(0.5))
CREASE_COS = math.cos(math.radians(0.1))


def _open_ends(edge):
    vertices=edge.Vertexes
    if edge.Degenerated or len(vertices)!=2 or vertices[0].isSame(vertices[1]):
        return []
    first,last=edge.FirstParameter,edge.LastParameter
    points=(edge.valueAt(first),edge.valueAt(last))
    ends=[]
    for vertex in vertices:
        # Vertex order can differ from the curve parameter orientation.
        i=0 if (vertex.Point-points[0]).Length<(vertex.Point-points[1]).Length else 1
        t=edge.tangentAt(first if i==0 else last)
        if t.Length<1e-12:return []
        ends.append((vertex,t/t.Length*(1 if i==0 else -1)))
    return ends


def _crease(source,edge):
    if edge.Degenerated or edge.Length<1e-9:return False
    faces=source.ancestorsOfType(edge,Part.Face)
    if len(faces)!=2 or any(edge.isSeam(f) for f in faces):return False
    # Do not append a merely smooth face seam. The edge itself may join
    # two distinct support pairs at a junction (as on a rib's foot).
    for t in (.2,.5,.8):
        p=edge.valueAt(edge.FirstParameter+(edge.LastParameter-edge.FirstParameter)*t)
        normals=[f.normalAt(*f.Surface.parameter(p)) for f in faces]
        if all(n.Length>1e-12 for n in normals) and abs(
                normals[0].dot(normals[1])/(normals[0].Length*normals[1].Length))<CREASE_COS:
            return True
    return False


def tangent_fillet_names(source,names):
    """Keep explicit selections and append genuine tangent edge continuations.

    Only topologically shared endpoints qualify, not coincident independent
    geometry. Stop at corners, smooth seams, and ambiguous branches.
    """
    edges=source.Edges
    names=list(dict.fromkeys(names))
    selected=[]
    for name in names:
        if not name.startswith("Edge") or not name[4:].isdigit():
            raise ValueError("Fillet requires edges.")
        i=int(name[4:])-1
        if not 0<=i<len(edges):raise ValueError("Missing fillet edge.")
        selected.append(i)
    if not selected:return names

    ends={}
    for i,edge in enumerate(edges):
        try:
            if _crease(source,edge):ends[i]=_open_ends(edge)
        except Exception:
            # A singular/unsupported edge is not an automatic candidate.
            continue
    def continuations(i,vertex,tangent):
        return [(j,t) for j,other in ends.items() if j!=i for v,t in other
                if vertex.isSame(v) and tangent.dot(t)<=-TANGENT_COS]

    seen=set(selected);pending=list(selected)
    while pending:
        i=pending.pop()
        for vertex,tangent in ends.get(i,[]):
            matches=continuations(i,vertex,tangent)
            # Require a unique continuation in both directions at the shared
            # vertex. Do not choose arbitrarily at a tangent branch.
            if len(matches)!=1:continue
            j,other_tangent=matches[0]
            reverse=continuations(j,vertex,other_tangent)
            if len(reverse)==1 and reverse[0][0]==i and j not in seen:
                seen.add(j);pending.append(j)
    return names+["Edge%d"%(i+1) for i in sorted(seen-set(selected))]

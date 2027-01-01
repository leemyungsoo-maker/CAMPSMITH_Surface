# SPDX-License-Identifier: LGPL-2.1-or-later
"""Non-destructive cap and Thickness diagnostic for an open loft shell."""
import Part
from .patch import free_edge_indices,make_patch
from .stitch import stitch_shapes


def capped_loft(shell):
    if shell.isNull() or shell.Solids or len(shell.Shells)!=1:
        raise ValueError("Thickness check requires one open loft shell.")
    groups=Part.sortEdges([shell.Edges[i] for i in free_edge_indices(shell)])
    if len(groups)!=2 or not all(Part.Wire(g).isClosed() for g in groups):
        raise ValueError("Thickness check needs exactly two closed end boundaries.")
    caps=[make_patch(g) for g in groups]
    solid,free,_=stitch_shapes([shell]+caps)
    if free or not solid.Solids:raise ValueError("The two patches did not close the loft into a solid.")
    cap_faces=[]
    for cap in caps:
        matches=[f for f in solid.Faces if abs(f.Area-cap.Area)<=max(1e-5,cap.Area*1e-7)
                 and (f.CenterOfMass-cap.CenterOfMass).Length<=1e-5]
        if len(matches)!=1:raise ValueError("Could not identify the end patch for Thickness.")
        cap_faces.append(matches[0])
    return solid,cap_faces


def check_thickness(shell,offset=-1.,tolerance=.01,deep=True):
    """Return the actual hollow solid plus any detailed OCCT/BOP warnings."""
    if abs(offset)<1e-8:raise ValueError("Enter a nonzero thickness.")
    solid,ends=capped_loft(shell)
    result=solid.makeThickness(ends,float(offset),float(tolerance))
    if result.isNull() or not result.isValid() or len(result.Solids)!=1 or result.Volume<=0:
        raise ValueError("Thickness did not produce one valid hollow solid.")
    warnings=""
    if deep:
        try:result.check(True)
        except Exception as exc:warnings=str(exc)
    return result,warnings

# SPDX-License-Identifier: LGPL-2.1-or-later
"""Regression tests for G0 four-sided patches with an internal through-guide."""
import unittest,math
import FreeCAD as A
import Part
from campsmith_surface.quadrilateral_guide import quadrilateral_guide_filling
from campsmith_surface.patch import constrained_filling
from campsmith_surface.end_conditions import distance
V=A.Vector


def arc(a,b,c):return Part.Arc(a,b,c).toShape()


class QuadrilateralGuideTests(unittest.TestCase):
    def verify(self,face,edges,guide):
        self.assertIsNotNone(face)
        self.assertTrue(face.isValid())
        self.assertEqual(len(face.Faces),1)
        self.assertLessEqual(face.getTolerance(1),1e-4)
        face.check(True)
        for e in edges+[guide]:
            self.assertLessEqual(max(distance(p,face) for p in e.discretize(65)),1e-4)

    def test_asymmetric_sides_straight_crown(self):
        # Independent synthetic model: two parallel semicircles, different
        # curved rails in the base plane and a straight line at crown height.
        r=18.;length=76.
        a,b,c,d=V(-r,0,0),V(r,0,0),V(-r,length,0),V(r,length,0)
        end0=arc(a,V(0,0,r),b);end1=arc(d,V(0,length,r),c)
        left=arc(c,V(-r-4,length/2,0),a)
        right=arc(b,V(r+9,length/2,0),d)
        guide=Part.makeLine(V(0,length,r),V(0,0,r))
        edges=[left,end0,right,end1]
        face=constrained_filling(Part.Wire(Part.sortEdges(edges)[0]),edges,[None]*4,[0]*4,[guide])
        self.verify(face,edges,guide)
        # BRep bounding boxes can be conservative for spline control poles;
        # directly verify the parametric face's actual sampled height.
        self.assertLessEqual(max(face.Surface.value(i/80,j/80).z for i in range(81) for j in range(81)),r+1e-4)

    def test_off_center_curved_guide(self):
        a,b,c,d=V(),V(12,0,0),V(0,30,0),V(12,30,0)
        edges=[Part.makeLine(a,b),Part.makeLine(c,a),Part.makeLine(d,c),Part.makeLine(b,d)]
        guide=arc(V(4,0,0),V(7,15,3),V(8,30,0))
        face=quadrilateral_guide_filling(edges,[guide])
        self.verify(face,edges,guide)
        self.assertIsNone(quadrilateral_guide_filling(edges,[Part.makeLine(V(4,0,.01),V(8,30,0))]))


if __name__=="__main__":unittest.main()

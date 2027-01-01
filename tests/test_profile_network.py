# SPDX-License-Identifier: LGPL-2.1-or-later
import unittest,math
import FreeCAD as A,Part
from campsmith_surface.profile_network import diametric_profile_filling
V=A.Vector
class DiametricProfiles(unittest.TestCase):
    def check_profile(self,rim,guides):
        face=diametric_profile_filling([rim],guides)
        self.assertIsNotNone(face);self.assertTrue(face.isValid());face.check(True)
        for e in [rim]+guides:
            for p in e.discretize(65):
                self.assertLessEqual(face.distToShape(Part.Vertex(p))[0],1e-4)
    def test_backtracking_spline(self):
        b=Part.BSplineCurve();b.interpolate([V(-20,0,0),V(-20.2,0,-1),V(-10,0,-7),V(0,0,-10),V(10,0,-7),V(20.2,0,-1),V(20,0,0)])
        self.check_profile(Part.makeCircle(20),[b.toShape()])
    def test_tangent_three_arc_profile(self):
        sections=[(8,-95,-15),(35,-15,15),(8,15,95)]
        def step(p,r,a,b):
            a,b=math.radians(a),math.radians(b)
            return p+V(r*(math.sin(b)-math.sin(a)),0,r*(math.cos(a)-math.cos(b)))
        end=V()
        for r,a,b in sections:end=step(end,r,a,b)
        radius=end.x/2;p=V(-radius,0,0);edges=[]
        for r,a,b in sections:
            mid=step(p,r,a,(a+b)/2);q=step(p,r,a,b);edges.append(Part.Arc(p,mid,q).toShape());p=q
        self.check_profile(Part.makeCircle(radius),edges)
if __name__=='__main__':unittest.main()

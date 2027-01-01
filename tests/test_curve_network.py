# SPDX-License-Identifier: LGPL-2.1-or-later
import unittest
import FreeCAD as A, Part
from campsmith_surface.boundary import make_boundary
from campsmith_surface.end_conditions import distance
V=A.Vector

class CurveNetworkTests(unittest.TestCase):
    def setUp(self):self.doc=A.newDocument("CurveNetwork")
    def tearDown(self):A.closeDocument(self.doc.Name)
    def ref(self,name,edge):
        o=self.doc.addObject("Part::Feature",name);o.Shape=edge
        return (o,["Edge1"])
    def verify(self,rim,guides):
        self.doc.recompute()
        f=make_boundary([rim],[],internal=guides)
        self.assertTrue(f.isValid());self.assertEqual(len(f.Faces),1)
        for item in [rim]+guides:
            for p in item[0].Shape.Edges[0].discretize(257):
                u,v=(p.x/rim[0].Shape.Edges[0].Curve.MajorRadius+1)/2,(p.y/rim[0].Shape.Edges[0].Curve.MinorRadius+1)/2
                self.assertLessEqual((p-f.Surface.value(u,v)).Length,1e-4)
            for p in item[0].Shape.Edges[0].discretize(33):
                self.assertLessEqual(distance(p,f),1e-4)
        return f
    def test_two_crossing_arcs(self):
        rx,ry,depth=35.91885757,19.51373113,15.085632208712042
        rim=self.ref("Rim",Part.Ellipse(V(),rx,ry).toShape())
        a=self.ref("Long",Part.Arc(V(-rx,0,0),V(0,0,-depth),V(rx,0,0)).toShape())
        b=self.ref("Short",Part.Arc(V(0,-ry,0),V(0,0,-depth),V(0,ry,0)).toShape())
        f=self.verify(rim,[a,b])
        self.assertLessEqual(f.getTolerance(1),1e-4)
        self.assertLessEqual(max(distance(p,rim[0].Shape) for e in f.OuterWire.Edges for p in e.discretize(81)),1e-4)
        # An exact B-spline representation of the same section is supported.
        b[0].Shape=b[0].Shape.toNurbs();self.verify(rim,[a,b])
    def test_multiple_crossing_splines(self):
        rx,ry,depth=25.,18.,8.
        rim=self.ref("Rim",Part.Ellipse(V(),rx,ry).toShape())
        guides=[]
        for direction,fixed in [(0,0.),(0,.25),(1,0.),(1,-.2)]:
            import math
            r=math.sqrt(1-fixed*fixed)
            pts=[]
            for i in range(5):
                q=r*(i/2-1);u,v=(q,fixed) if direction==0 else (fixed,q)
                pts.append(V(rx*u,ry*v,-depth*(1-u*u-v*v)))
            c=Part.BSplineCurve();c.interpolate(Points=pts,Parameters=[0.,.25,.5,.75,1.])
            guides.append(self.ref("Spline",c.toShape()))
        self.verify(rim,guides)
    def test_inconsistent_crossing(self):
        rim=self.ref("Rim",Part.Ellipse(V(),20.,15.).toShape())
        a=self.ref("Long",Part.Arc(V(-20,0,0),V(0,0,-9),V(20,0,0)).toShape())
        b=self.ref("Short",Part.Arc(V(0,-15,0),V(0,0,-8),V(0,15,0)).toShape())
        with self.assertRaisesRegex(ValueError,"do not meet"):
            make_boundary([rim],[],internal=[a,b])

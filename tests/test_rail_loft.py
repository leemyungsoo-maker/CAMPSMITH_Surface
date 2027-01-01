# SPDX-License-Identifier: LGPL-2.1-or-later
import os
import tempfile
import unittest
import FreeCAD as A
import Part
from campsmith_surface.loft import build_surface,create_loft,SurfaceLoft
from campsmith_surface.rail_loft import guided_loft,rail_wire,VERIFY_TOL
from campsmith_surface.end_conditions import distance
from campsmith_surface.stitch import stitch_shapes

V=A.Vector

def spline(points):
    c=Part.BSplineCurve();c.interpolate(points);return c.toShape()

def groove_curves():
    p0=Part.Arc(V(0,0,0),V(0,5,-3),V(0,10,0)).toShape()
    p1=Part.Arc(V(50,10,0),V(50,17,-4),V(50,24,0)).toShape()
    r0=spline([V(0,0,0),V(10,1,0),V(25,7,0),V(40,9,0),V(50,10,0)])
    r1=spline([V(0,10,0),V(10,11,0),V(25,19,0),V(40,23,0),V(50,24,0)])
    return p0,p1,r0,r1

class RailLoftTests(unittest.TestCase):
    def setUp(self):
        self.doc=A.newDocument("RailLoftTest")
    def tearDown(self):
        A.closeDocument(self.doc.Name)
    def feat(self,n,s):
        o=self.doc.addObject("Part::Feature",n);o.Shape=s;return o
    def groove(self):
        p0,p1,r0,r1=groove_curves()
        a=self.feat("Profile1",p0);b=self.feat("Profile2",p1)
        # The two rail edges belong to the SAME source object and must not
        # collapse into one PropertyLinkSubList entry.
        supports=self.feat("SupportFaces",Part.Compound([r0.extrude(V(0,-5,0)),r1.extrude(V(0,5,0))]))
        def edge_index(src,e):
            return next("Edge"+str(i+1) for i,f in enumerate(src.Shape.Edges)
                        if abs(f.Length-e.Length)<1e-6 and all(distance(x,f)<1e-6 for x in e.discretize(11)))
        return [(a,["Edge1"]),(b,["Edge1"])], ([(supports,[edge_index(supports,r0)])], [(supports,[edge_index(supports,r1)])]), (p0,p1,r0,r1),supports

    def assert_boundary(self,s,curves):
        self.assertTrue(s.isValid())
        self.assertEqual(len(s.Faces),1)
        self.assertFalse(s.Solids)
        s.check(True)
        for e in curves:
            self.assertLessEqual(max(distance(p,s) for p in e.discretize(100)),VERIFY_TOL)

    def test_groove_follows_both_surface_rails_and_stitches(self):
        profiles,rails,curves,support=self.groove()
        s=build_surface(profiles,rails=rails)
        self.assert_boundary(s,curves)
        self.assertLess(s.BoundBox.ZMin,-2.9)
        result,free,_=stitch_shapes([s]+list(support.Shape.Faces))
        self.assertTrue(result.isValid())
        self.assertEqual(len(result.Shells),1)
        self.assertEqual(len(result.Faces),3)
        self.assertEqual(free,8)

    def test_reverse_profiles_and_rails(self):
        p0,p1,r0,r1=groove_curves()
        p0.reverse();r1.reverse()
        s=guided_loft([Part.Wire([p1]),Part.Wire([p0])],[Part.Wire([r1]),Part.Wire([r0])])
        self.assert_boundary(s,(p0,p1,r0,r1))

    def test_multi_edge_rail_across_sources(self):
        p0=Part.Arc(V(0,0,0),V(0,5,-2),V(0,10,0)).toShape()
        p1=Part.Arc(V(30,0,0),V(30,5,-2),V(30,10,0)).toShape()
        a=self.feat("ProfileA",p0);b=self.feat("ProfileB",p1)
        c=self.feat("RailA1",Part.makeLine(V(),V(13,0,0)))
        d=self.feat("RailA2",Part.makeLine(V(13,0,0),V(30,0,0)))
        e=self.feat("RailB",Part.makeLine(V(0,10,0),V(30,10,0)))
        refs=[(c,["Edge1"]),(d,["Edge1"])]
        s=build_surface([(a,[]),(b,[])],rails=(refs,[(e,[])]))
        self.assert_boundary(s,[p0,p1,c.Shape,d.Shape,e.Shape])
        self.assertLess(abs(s.Faces[0].Surface.value(.5,.5).z+2),.001)

    def test_save_restore_and_recompute(self):
        profiles,rails,curves,support=self.groove()
        o=create_loft(self.doc,profiles,rails)
        self.doc.recompute()
        self.assertEqual(o.StatusMessage,"OK")
        with tempfile.TemporaryDirectory() as tmp:
            f=os.path.join(tmp,"Rails.FCStd");name=o.Name
            self.doc.saveAs(f);A.closeDocument(self.doc.Name);self.doc=A.openDocument(f)
            o=self.doc.getObject(name)
            self.assertEqual(o.Rail1[0][0],o.Rail2[0][0])
            self.assertNotEqual(o.Rail1[0][1],o.Rail2[0][1])
            o.touch();self.doc.recompute()
            self.assertEqual(o.StatusMessage,"OK")
            self.assert_boundary(o.Shape,curves)
            o.Rail1=[];self.doc.recompute()
            self.assertTrue(o.Shape.isNull())
            o.Rail2=[];self.doc.recompute()
            self.assertEqual(o.StatusMessage,"OK")
            self.assertEqual(o.GeometryMethod,"Native Loft")

    def test_invalid_rails_and_unsupported_conditions(self):
        profiles,rails,_,_=self.groove()
        bad=self.feat("Disconnected",Part.makeLine(V(0,0,0),V(49,10,0)))
        with self.assertRaisesRegex(ValueError,"end-profile endpoints"):
            build_surface(profiles,rails=([(bad,[])],rails[1]))
        for options in (dict(rails=(rails[0],[])),dict(rails=rails,ruled=True),
                        dict(rails=rails,start_spec=("Direction",1.,0.,None))):
            with self.assertRaises(ValueError):build_surface(profiles,**options)
        with self.assertRaises(ValueError):build_surface(profiles,rails=(rails[0],rails[0]))
        with self.assertRaises(ValueError):build_surface(profiles+profiles[:1],rails=rails)

if __name__=="__main__":unittest.main()

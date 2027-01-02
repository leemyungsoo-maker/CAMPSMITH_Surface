# SPDX-License-Identifier: LGPL-2.1-or-later
import math,os,tempfile,unittest
import FreeCAD as A,Part
from campsmith_surface.wrap import create_wrap,build_wrap,TOL
from campsmith_surface.trim_project import trim_regions
V=A.Vector

class WrapTests(unittest.TestCase):
    def setUp(self):self.doc=A.newDocument("WrapTests")
    def tearDown(self):A.closeDocument(self.doc.Name)
    def feature(self,name,s):
        o=self.doc.addObject("Part::Feature",name);o.Shape=s;return o
    def test_cylinder_arc_length_rotation_seam_and_reload(self):
        cylinder=self.feature("Tumbler",Part.makeCylinder(40,120))
        line=self.feature("Artwork",Part.makeLine(V(-50,0,0),V(50,0,0)))
        f=create_wrap(self.doc,[(line,[])],(cylinder,["Face1"]))
        for offset,rotation,flip in ((0,0,False),(110,0,False),(0,20,True)):
            f.HorizontalOffset=offset;f.Rotation=rotation;f.Flip=flip
            self.doc.recompute()
            self.assertEqual(f.StatusMessage,"OK")
            self.assertAlmostEqual(f.Shape.Length,100,places=4)
            self.assertTrue(f.Shape.isValid());self.assertLessEqual(f.LengthError.Value,TOL)
            for point in f.Shape.Edges[0].discretize(51):
                self.assertAlmostEqual(math.hypot(point.x,point.y),40,places=5)
        with tempfile.TemporaryDirectory() as tmp:
            path=os.path.join(tmp,"wrap.FCStd");name=f.Name;self.doc.saveAs(path)
            A.closeDocument(self.doc.Name);self.doc=A.openDocument(path)
            obj=self.doc.getObject(name);obj.touch();self.doc.recompute()
            self.assertEqual(obj.StatusMessage,"OK")
            self.assertAlmostEqual(obj.Shape.Length,100,places=4)

    def test_partial_cylinder_and_trimmed_closed_logo(self):
        arc=Part.makeCircle(30,V(),V(0,0,1),0,160)
        surface=self.feature("ArcExtrude",arc.extrude(V(0,0,80)))
        logo=self.feature("Logo",Part.makeCircle(7))
        result,err=build_wrap([(logo,[])],(surface,["Face1"]))
        self.assertTrue(result.isClosed());self.assertAlmostEqual(result.Length,14*math.pi,places=4)
        wrap=create_wrap(self.doc,[(logo,[])],(surface,["Face1"]));self.doc.recompute()
        split=trim_regions(surface.Shape,"Curves on surface",[(wrap,[])],extend=False)
        self.assertEqual(len(split),2)
        with self.assertRaisesRegex(ValueError,"outside|beyond"):
            build_wrap([(logo,[])],(surface,["Face1"]),offset_x=300)

    def test_ellipse_and_spline_extrusion(self):
        line=self.feature("Artwork",Part.makeLine(V(-20,0,0),V(20,12,0)))
        ellipse=Part.Ellipse(V(),30,20).toShape()
        c=Part.BSplineCurve();c.interpolate([V(0,0,0),V(30,5,0),V(60,-3,0),V(90,8,0)])
        for edge in (ellipse,c.toShape()):
            target=self.feature("Extruded",edge.extrude(V(0,0,80)))
            w,error=build_wrap([(line,[])],(target,["Face1"]))
            self.assertTrue(w.isValid());self.assertLessEqual(error,TOL)
            self.assertAlmostEqual(w.Length,line.Shape.Length,places=3)
            for p in w.Edges[0].discretize(31):
                self.assertLessEqual(Part.Vertex(p).distToShape(target.Shape)[0],TOL)

    def test_unsupported_and_outside_rejected(self):
        line=self.feature("Artwork",Part.makeLine(V(-10,0,0),V(10,0,0)))
        sphere=self.feature("Sphere",Part.makeSphere(25))
        with self.assertRaisesRegex(ValueError,"Exact Wrap"):
            build_wrap([(line,[])],(sphere,["Face1"]))
        cylinder=self.feature("Cylinder",Part.makeCylinder(30,20))
        with self.assertRaisesRegex(ValueError,"outside"):
            build_wrap([(line,[])],(cylinder,["Face1"]),offset_y=60)

if __name__=="__main__":unittest.main()

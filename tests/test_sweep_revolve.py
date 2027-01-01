# SPDX-License-Identifier: LGPL-2.1-or-later
import math,os,tempfile,unittest
import FreeCAD as A,Part
from campsmith_surface.sweep_revolve import create_sweep,create_revolve,make_sweep,make_revolve
from campsmith_surface.edit import create_mirror
from campsmith_surface.thickness_check import check_thickness
V=A.Vector

class MotionTests(unittest.TestCase):
    def setUp(self):self.doc=A.newDocument("Motion")
    def tearDown(self):A.closeDocument(self.doc.Name)
    def feature(self,name,shape):
        o=self.doc.addObject("Part::Feature",name);o.Shape=shape;return o
    def test_sweep_circular_and_thickness(self):
        profile=self.feature("Circle",Part.makeCircle(5))
        path=self.feature("Path",Part.makeLine(V(),V(0,0,20)))
        o=create_sweep(self.doc,[(profile,[])],[(path,[])]);self.doc.recompute()
        self.assertEqual(o.StatusMessage,"OK");self.assertFalse(o.Shape.Solids)
        self.assertAlmostEqual(o.Shape.Area,2*math.pi*5*20,places=5)
        for t in (-1.,1.):
            h,w=check_thickness(o.Shape,t);self.assertTrue(h.isValid());self.assertFalse(w)
    def test_curved_sweep_and_open_profile(self):
        profile=self.feature("Circle",Part.makeCircle(3))
        path=self.feature("Arc",Part.Arc(V(),V(0,5.857864376,14.142135624),V(0,20,20)).toShape())
        s=make_sweep([(profile,[])],[(path,[])]);self.assertTrue(s.isValid());self.assertFalse(s.Solids)
        line=self.feature("Line",Part.makeLine(V(-2,0,0),V(2,0,0)))
        path2=self.feature("Path",Part.makeLine(V(),V(0,0,20)))
        s=make_sweep([(line,[])],[(path2,[])]);self.assertTrue(s.isValid());self.assertAlmostEqual(s.Area,80,places=5)
    def test_parallel_guide_reverse_and_reload(self):
        p=self.feature("Profile",Part.makeCircle(5))
        l=self.feature("Path",Part.makeLine(V(),V(0,0,20)))
        g=self.feature("Guide",Part.makeLine(V(5,0,0),V(5,0,20)))
        o=create_sweep(self.doc,[(p,[])],[(l,[])],[(g,[])])
        o.GuideMode="Contact on border";self.doc.recompute()
        self.assertEqual(o.StatusMessage,"OK");self.assertAlmostEqual(o.Shape.Area,200*math.pi,places=5)
        p.Placement.Base=V(0,0,20);o.ReversePath=True;self.doc.recompute()
        self.assertEqual(o.StatusMessage,"OK")
        with tempfile.TemporaryDirectory() as tmp:
            path=os.path.join(tmp,"motion.FCStd");self.doc.saveAs(path);name=o.Name
            A.closeDocument(self.doc.Name);self.doc=A.openDocument(path)
            o=self.doc.getObject(name);o.touch();self.doc.recompute()
            self.assertEqual(o.StatusMessage,"OK");self.assertTrue(o.Shape.isValid())
    def test_revolve_angles_axis_and_thickness(self):
        p=self.feature("Profile",Part.makeLine(V(5,0,0),V(5,0,20)))
        o=create_revolve(self.doc,[(p,[])]);self.doc.recompute();self.assertEqual(o.StatusMessage,"OK")
        self.assertAlmostEqual(o.Shape.Area,2*math.pi*5*20,places=5);self.assertFalse(o.Shape.Solids)
        # A single full revolution can be returned as a face; construct the closed-side shell for the diagnostic.
        for t in (-1.,1.):
            h,w=check_thickness(Part.makeShell(o.Shape.Faces),t);self.assertTrue(h.isValid());self.assertFalse(w)
        o.Angle=90.;o.Symmetric=True;self.doc.recompute()
        self.assertEqual(o.StatusMessage,"OK");self.assertAlmostEqual(o.Shape.Area,math.pi*5*20,places=5)
        line=self.feature("Axis",Part.makeLine(V(0,0,0),V(0,0,10)))
        o.Axis="Selected axis";o.AxisReference=(line,["Edge1"]);self.doc.recompute();self.assertEqual(o.StatusMessage,"OK")
    def test_revolve_legacy_angle_migration(self):
        p=self.feature("Profile",Part.makeLine(V(5,0,0),V(5,0,20)))
        o=create_revolve(self.doc,[(p,[])]);self.doc.recompute()
        o.Symmetric=True;o.Angle=135.;self.doc.recompute()
        area=o.Shape.Area
        with tempfile.TemporaryDirectory() as tmp:
            # Simulate a legacy save with a 270 degree total angle.
            o.removeProperty("AngleConvention");o.Angle=270.
            path=os.path.join(tmp,"legacy.FCStd");self.doc.saveAs(path);name=o.Name
            A.closeDocument(self.doc.Name);self.doc=A.openDocument(path)
            o=self.doc.getObject(name);o.touch();self.doc.recompute()
            self.assertEqual(o.StatusMessage,"OK");self.assertAlmostEqual(o.Angle.Value,135.)
            self.assertAlmostEqual(o.Shape.Area,area,places=5)
    def test_datum_mirror(self):
        o=self.feature("Box",Part.makeBox(10,10,10,V(10,0,0)))
        body=self.doc.addObject("PartDesign::Body","Body");dp=body.newObject("PartDesign::Plane","DatumPlane")
        dp.Placement=A.Placement(V(5,0,0),A.Rotation(V(0,1,0),90))
        m=create_mirror(self.doc,o);m.Plane="Selected face";m.PlaneFace=(dp,[""]);self.doc.recompute()
        self.assertEqual(m.StatusMessage,"OK");self.assertAlmostEqual(m.Shape.BoundBox.XMin,-10)
        dp.Placement.Base=V(7,0,0);self.doc.recompute();self.assertAlmostEqual(m.Shape.BoundBox.XMin,-6)

if __name__=="__main__":unittest.main()

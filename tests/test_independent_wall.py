# SPDX-License-Identifier: LGPL-2.1-or-later
"""Compare CAMPSMITH-owned features to ordinary native Part geometry."""
import os,tempfile,unittest
import FreeCAD as A,Part
from campsmith_surface.wall import build_wall,create_wall_feature,NATIVE_OFFSET_TOLERANCE
from campsmith_surface.stitch import create_stitch
V=A.Vector


class IndependentWallTests(unittest.TestCase):
    def setUp(self):self.doc=A.newDocument("IndependentWalls")
    def tearDown(self):A.closeDocument(self.doc.Name)
    def feature(self,name,shape):
        o=self.doc.addObject("Part::Feature",name);o.Shape=shape;return o
    def test_native_offset_and_fill_parity(self):
        plate=self.feature("Plate",Part.makePlane(10,15,V(0,0,4)))
        box=self.feature("Box",Part.makeBox(10,12,15))
        for src,fill in ((plate,False),(plate,True),(box,False)):
            our=create_wall_feature(self.doc,"Offset",(src,[""]));our.Fill=fill
            native=self.doc.addObject("Part::Offset","NativeOffset");native.Source=src;native.Fill=fill
            for join in ("Arc","Intersection"):
                our.Join=join;native.Join=join
                for value in (1.,-1.):
                    our.Value=value;native.Value=value;self.doc.recompute()
                    self.assertEqual(our.StatusMessage,"OK")
                    self.assertEqual(our.TypeId,"Part::FeaturePython")
                    self.assertTrue(our.Shape.isValid());our.Shape.check(True)
                    self.assertEqual(len(our.Shape.Solids),len(native.Shape.Solids))
                    self.assertAlmostEqual(our.Shape.Area,native.Shape.Area,places=5)
                    self.assertAlmostEqual(our.Shape.Volume,native.Shape.Volume,places=5)
            self.assertIn(src,our.OutList)
        self.assertAlmostEqual(self.doc.Plate.Shape.Area,150)

    def test_stitched_shell_native_parity(self):
        # One connected planar seam, a sharp corner, and a tangent cylinder
        # seam. Both signed directions and native join types must match.
        a=self.feature("PlateA",Part.makePlane(10,10))
        b=self.feature("PlateB",Part.makePlane(10,10,V(10,0,0)))
        c=self.feature("Corner",Part.Face(Part.makePolygon([
            V(10,0,0),V(10,10,0),V(10,10,10),V(10,0,10),V(10,0,0)])))
        d=self.feature("CylinderA",Part.makeCircle(10,V(),V(0,0,1),0,180).extrude(V(0,0,10)))
        e=self.feature("CylinderB",Part.makeCircle(10,V(0,0,10),V(0,0,1),0,180).extrude(V(0,0,10)))
        for faces in ((a,b),(a,c),(d,e)):
            src=create_stitch(self.doc,faces);self.doc.recompute()
            self.assertEqual(src.ResultType,"Shell")
            ours=create_wall_feature(self.doc,"Offset",(src,[""]))
            native=self.doc.addObject("Part::Offset","NativeShellOffset");native.Source=src
            self.assertAlmostEqual(ours.Tolerance.Value,NATIVE_OFFSET_TOLERANCE,places=12)
            for join in ("Arc","Intersection"):
                ours.Join=join;native.Join=join
                for value in (1.,-1.):
                    ours.Value=value;native.Value=value;self.doc.recompute()
                    self.assertEqual(ours.StatusMessage,"OK")
                    self.assertTrue(ours.Shape.isValid())
                    self.assertTrue(native.Shape.isValid())
                    self.assertEqual(len(ours.Shape.Shells),1)
                    self.assertEqual(len(ours.Shape.Faces),len(native.Shape.Faces))
                    self.assertAlmostEqual(ours.Shape.Area,native.Shape.Area,places=5)
            # Explicitly stored custom tolerances stay editable and are preserved.
            ours.Tolerance=0.0001;self.doc.recompute()
            self.assertEqual(ours.StatusMessage,"OK")

    def test_thickness_native_openings_and_join_parity(self):
        box=self.feature("Box",Part.makeBox(10,12,15))
        names=["Face6"]
        our=create_wall_feature(self.doc,"Thickness",(box,names))
        native=self.doc.addObject("Part::Thickness","NativeThickness");native.Faces=(box,names)
        for join in ("Arc","Tangent","Intersection"):
            our.Join=join;native.Join=join
            for value in (1.,-1.):
                our.Value=value;native.Value=value;self.doc.recompute()
                self.assertEqual(our.StatusMessage,"OK")
                self.assertEqual(our.TypeId,"Part::FeaturePython")
                self.assertTrue(our.Shape.isValid());self.assertEqual(len(our.Shape.Solids),1)
                our.Shape.check(True)
                self.assertAlmostEqual(our.Shape.Volume,native.Shape.Volume,places=5)
                self.assertAlmostEqual(our.Shape.Area,native.Shape.Area,places=5)
        with self.assertRaisesRegex(ValueError,"openings"):
            build_wall(box.Shape,kind="Thickness")
        with self.assertRaisesRegex(ValueError,"remain"):
            build_wall(box.Shape,["Face%d"%i for i in range(1,7)],kind="Thickness")

    def test_surface_thickness_and_selected_faces_and_persistence(self):
        box=self.feature("Box",Part.makeBox(10,12,15))
        plate=self.feature("Plate",Part.makePlane(10,15,V(0,0,4)))
        for value in (2.,-2.):
            s,_=build_wall(plate.Shape,kind="Thickness",value=value)
            self.assertTrue(s.isValid());s.check(True);self.assertAlmostEqual(s.Volume,300)
        o=create_wall_feature(self.doc,"Offset",(box,["Face6"]))
        o.Fill=True;o.Value=-1.
        t=create_wall_feature(self.doc,"Thickness",(plate,[""]));t.Value=-2.
        self.doc.recompute();self.assertEqual(o.StatusMessage,"OK");self.assertEqual(t.StatusMessage,"OK")
        self.assertAlmostEqual(o.Shape.Volume,120);self.assertAlmostEqual(t.Shape.Volume,300)
        # Source placement changes must recompute without accumulating transforms.
        plate.Placement.Base=V(5,7,9);self.doc.recompute()
        self.assertAlmostEqual(t.Shape.BoundBox.ZMin,11.)
        with tempfile.TemporaryDirectory() as tmp:
            path=os.path.join(tmp,"walls.FCStd");ids=o.Name,t.Name;self.doc.saveAs(path)
            A.closeDocument(self.doc.Name);self.doc=A.openDocument(path)
            for name in ids:self.doc.getObject(name).touch()
            self.doc.recompute()
            for name in ids:
                f=self.doc.getObject(name);self.assertEqual(f.StatusMessage,"OK")
                self.assertTrue(f.Shape.isValid());self.assertEqual(f.TypeId,"Part::FeaturePython")
            self.assertAlmostEqual(self.doc.getObject(ids[1]).Shape.BoundBox.ZMin,11.)
        with self.assertRaisesRegex(ValueError,"nonzero"):build_wall(self.doc.Plate.Shape,value=0)
        with self.assertRaisesRegex(ValueError,"Fill offset"):build_wall(self.doc.Box.Shape,fill=True)


if __name__=="__main__":unittest.main()

# SPDX-License-Identifier: LGPL-2.1-or-later
import os,tempfile,unittest
import FreeCAD as A,Part,PartDesign
from campsmith_surface.unstitch import create_unstitch,split_source,default_mode
from campsmith_surface.trim_project import create_trim
from campsmith_surface.stitch import stitch_shapes
V=A.Vector

class UnstitchTests(unittest.TestCase):
    def setUp(self):self.doc=A.newDocument("UnstitchTest")
    def tearDown(self):A.closeDocument(self.doc.Name)
    def feat(self,name,shape):
        o=self.doc.addObject("Part::Feature",name);o.Shape=shape;return o

    def test_trim_regions_and_restitch(self):
        plate=self.feat("Plate",Part.makePlane(10,10))
        t=create_trim(self.doc,plate);t.ToolType="YZ";t.Offset=4;t.KeepPoints=[V(1,5,0),V(9,5,0)]
        self.doc.recompute();self.assertEqual(t.Shape.ShapeType,"Compound")
        self.assertEqual(default_mode(t),"By Region")
        out=create_unstitch(self.doc,t);self.doc.recompute()
        self.assertEqual(len(out),2)
        for o in out:
            self.assertEqual(o.StatusMessage,"OK");self.assertEqual(o.Source,t);self.assertTrue(o.Shape.isValid())
            self.assertEqual(o.Shape.ShapeType,"Face")
        self.assertEqual(sorted(round(o.Shape.Area) for o in out),[40,60])
        stitched,_,_=stitch_shapes([o.Shape for o in out])
        self.assertEqual(stitched.ShapeType,"Shell");self.assertAlmostEqual(stitched.Area,100)
        t.Offset=6;self.doc.recompute()
        self.assertTrue(all(o.StatusMessage=="OK" for o in out))
        self.assertAlmostEqual(sum(o.Shape.Area for o in out),100)
        self.assertAlmostEqual(t.Shape.Area,100)

    def test_shell_regions_and_solid_faces(self):
        shell=Part.makeShell([Part.makePlane(4,4),Part.makePlane(4,4,V(4,0,0))])
        compound=self.feat("Compound",Part.Compound([shell,Part.makePlane(4,4,V(0,0,5))]))
        self.doc.recompute()
        regions=create_unstitch(self.doc,compound,"By Region");self.doc.recompute()
        self.assertEqual(sorted(len(o.Shape.Faces) for o in regions),[1,2])
        faces=create_unstitch(self.doc,compound,"By Face");self.doc.recompute()
        self.assertEqual(len(faces),3)
        solid=self.feat("Box",Part.makeBox(3,4,5));self.doc.recompute()
        with self.assertRaisesRegex(ValueError,"compound"):split_source(solid,"By Region")
        parts=create_unstitch(self.doc,solid);self.doc.recompute()
        self.assertEqual(len(parts),6);self.assertTrue(all(o.Shape.ShapeType=="Face" for o in parts))
        closed,free,_=stitch_shapes([o.Shape for o in parts]);self.assertEqual(closed.ShapeType,"Solid")
        self.assertEqual(free,0);self.assertAlmostEqual(closed.Volume,60)
        with self.assertRaisesRegex(ValueError,"fewer than two"):split_source(next(o for o in regions if len(o.Shape.Faces)==1),"By Face")

    def test_independent_placement_persistence_and_count_change(self):
        source=self.feat("Compound",Part.Compound([Part.makePlane(5,5),Part.makePlane(5,5,V(5,0,0))]))
        source.Placement.Base=V(0,0,3);self.doc.recompute()
        out=create_unstitch(self.doc,source);self.doc.recompute()
        o=out[0];start=o.Shape.CenterOfMass;other=out[1].Shape.CenterOfMass
        o.Placement.Base=o.Placement.Base+V(8,0,0);o.touch();self.doc.recompute()
        self.assertLess((o.Shape.CenterOfMass-start-V(8,0,0)).Length,1e-7)
        self.assertLess((out[1].Shape.CenterOfMass-other).Length,1e-7)
        source.Placement.Base=source.Placement.Base+V(0,0,10);self.doc.recompute()
        expected=start+V(8,0,10);self.assertLess((o.Shape.CenterOfMass-expected).Length,1e-7)
        with tempfile.TemporaryDirectory() as tmp:
            path=os.path.join(tmp,"Unstitch.FCStd");name=o.Name;srcname=source.Name
            self.doc.saveAs(path);A.closeDocument(self.doc.Name);self.doc=A.openDocument(path)
            source=self.doc.getObject(srcname);o=self.doc.getObject(name);o.touch();self.doc.recompute()
            self.assertEqual(o.StatusMessage,"OK");self.assertLess((o.Shape.CenterOfMass-expected).Length,1e-7)
            source.Shape=Part.Compound([Part.makePlane(4,4,V(0,0,13)),Part.makePlane(4,4,V(4,0,13)),Part.makePlane(4,4,V(8,0,13))])
            self.doc.recompute()
            self.assertIn("count changed",o.StatusMessage);self.assertTrue(o.Shape.isNull())

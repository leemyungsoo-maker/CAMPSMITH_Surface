# SPDX-License-Identifier: LGPL-2.1-or-later
import os,tempfile,unittest
import FreeCAD as A,Part,PartDesign
from campsmith_surface.unstitch import create_unstitch,split_source,default_mode,SELECTED_MODE
from campsmith_surface.trim_project import create_trim
from campsmith_surface.stitch import stitch_shapes,create_stitch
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

    def test_selected_face_partition_and_linked_placement(self):
        inputs=[self.feat("Plate"+str(i),Part.makePlane(10,10,V(i*10,0,0))) for i in range(8)]
        source=create_stitch(self.doc,inputs);self.doc.recompute()
        self.assertEqual(source.Shape.ShapeType,"Shell")
        names=["Face"+str(i+1) for i,f in enumerate(source.Shape.Faces) if f.CenterOfMass.x<20]
        self.assertEqual(len(names),2)
        out=create_unstitch(self.doc,source,selected_faces=names);self.doc.recompute()
        self.assertEqual(len(out),2)
        self.assertEqual([len(o.Shape.Faces) for o in out],[6,2])
        self.assertEqual([o.Shape.ShapeType for o in out],["Shell","Shell"])
        self.assertEqual([len(o.Shape.Edges) for o in out],[19,7])
        self.assertAlmostEqual(out[0].Shape.Area,600);self.assertAlmostEqual(out[1].Shape.Area,200)
        self.assertTrue(all(o.StatusMessage=="OK" and o.Source==source and o.Shape.isValid() for o in out))
        self.assertTrue(all(set(o.SelectedFaces[1])==set(names) for o in out))
        self.assertEqual(len(source.Shape.Faces),8)
        self.assertEqual(len(source.Sources),8)
        self.assertAlmostEqual(source.Shape.Area,800)
        rebuilt,_,_=stitch_shapes([o.Shape for o in out])
        self.assertEqual(len(rebuilt.Faces),8)
        self.assertEqual(len(rebuilt.Edges),25)
        remain,detached=out
        a,b=remain.Shape.CenterOfMass,detached.Shape.CenterOfMass
        detached.Placement.Base+=V(0,0,12);detached.touch();self.doc.recompute()
        self.assertLess((remain.Shape.CenterOfMass-a).Length,1e-7)
        self.assertLess((detached.Shape.CenterOfMass-b-V(0,0,12)).Length,1e-7)
        with tempfile.TemporaryDirectory() as tmp:
            path=os.path.join(tmp,"Partial.FCStd");labels=[o.Name for o in out];srcname=source.Name
            self.doc.saveAs(path);A.closeDocument(self.doc.Name);self.doc=A.openDocument(path)
            source=self.doc.getObject(srcname);out=[self.doc.getObject(n) for n in labels]
            for o in out:o.touch()
            self.doc.recompute()
            self.assertEqual([o.StatusMessage for o in out],["OK","OK"])
            self.assertEqual([len(o.Shape.Faces) for o in out],[6,2])
            self.assertLess((out[1].Shape.CenterOfMass-b-V(0,0,12)).Length,1e-7)
            source.Sources=list(source.Sources[:-1]);self.doc.recompute()
            self.assertTrue(all("count changed" in o.StatusMessage and o.Shape.isNull() for o in out))

    def test_selected_face_partition_disconnected_and_invalid_selection(self):
        shell=Part.makeShell([Part.makePlane(10,10,V(i*10,0,0)) for i in range(8)])
        source=self.feat("Joined",shell);self.doc.recompute()
        # Detaching the middle creates two remaining connected components,
        # still represented by exactly one remainder object.
        parts=split_source(source,SELECTED_MODE,["Face3","Face4"])
        self.assertEqual([p.ShapeType for p in parts],["Compound","Shell"])
        self.assertEqual(len(parts[0].Shells),2)
        self.assertEqual([len(p.Faces) for p in parts],[6,2])
        parts=split_source(source,SELECTED_MODE,["Face2","Face6","Face2"])
        self.assertEqual([p.ShapeType for p in parts],["Compound","Compound"])
        self.assertEqual([len(p.Faces) for p in parts],[6,2])
        for names in ([],["Face9"],["Edge1"],["Face"+str(i+1) for i in range(8)]):
            before=len(self.doc.Objects)
            with self.assertRaises(ValueError):create_unstitch(self.doc,source,SELECTED_MODE,names)
            self.assertEqual(len(self.doc.Objects),before)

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

# SPDX-License-Identifier: LGPL-2.1-or-later
import math
import os
import tempfile
import unittest
import FreeCAD as App
import Part
import Sketcher
from campsmith_surface.stitch import stitch_shapes,create_stitch
from campsmith_surface.loft import create_loft
from campsmith_surface.patch import create_patch,boundary_chain,free_edge_indices

V=App.Vector

class StitchTests(unittest.TestCase):
    def setUp(self):
        self.doc=App.newDocument("StitchTest")
    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def feature(self,shape):
        o=self.doc.addObject("Part::Feature","Surface")
        o.Shape=shape;self.doc.recompute();return o

    def circle(self,z,r=13):
        o=self.doc.addObject("Sketcher::SketchObject","Circle")
        o.addGeometry(Part.Circle(V(),V(0,0,1),r),False)
        o.Placement.Base=V(0,0,z);self.doc.recompute();return o

    def slot(self,z):
        o=self.doc.addObject("Sketcher::SketchObject","Slot")
        for g in (Part.LineSegment(V(-35,-14,0),V(35,-14,0)),
                  Part.Arc(V(35,-14,0),V(49,0,0),V(35,14,0)),
                  Part.LineSegment(V(35,14,0),V(-35,14,0)),
                  Part.Arc(V(-35,14,0),V(-49,0,0),V(-35,-14,0))):
            o.addGeometry(g,False)
        o.Placement.Base=V(0,0,z);self.doc.recompute();return o

    def caps(self,loft):
        # Two independent Patch features selected from opposite naked loops
        # of the very same original Loft, exactly the interactive workflow.
        edges=free_edge_indices(loft.Shape)
        first=boundary_chain(loft,"Edge"+str(edges[0]+1))
        seed=next("Edge"+str(i+1) for i in edges if "Edge"+str(i+1) not in first)
        other=boundary_chain(loft,seed)
        a=create_patch(self.doc,[(loft,first)])
        b=create_patch(self.doc,[(loft,other)])
        self.doc.recompute()
        self.assertEqual(a.StatusMessage,"OK")
        self.assertEqual(b.StatusMessage,"OK")
        self.assertFalse(a.JoinSource);self.assertFalse(b.JoinSource)
        return a,b

    def cap_faces(self,solid,caps):
        result=[]
        for cap in caps:
            matches=[f for f in solid.Faces if abs(f.Area-cap.Shape.Area)<1e-4
                     and (f.CenterOfMass-cap.Shape.CenterOfMass).Length<1e-5]
            self.assertEqual(len(matches),1)
            result.append(matches[0])
        return result

    def test_open_and_closed_box_with_reversed_face(self):
        faces=[f.copy() for f in Part.makeBox(10,10,10).Faces]
        faces[2].reverse()
        shell,free,used=stitch_shapes(faces[:-1])
        self.assertEqual(shell.ShapeType,"Shell");self.assertEqual(free,4)
        self.assertFalse(used)
        solid,free,used=stitch_shapes(faces)
        self.assertEqual(solid.ShapeType,"Solid");self.assertEqual(free,0)
        self.assertFalse(used);self.assertAlmostEqual(solid.Volume,1000,places=6)
        solid.check(True)

    def test_invalid_inputs_and_disconnected(self):
        a=Part.makeBox(10,10,10)
        b=Part.makeBox(2,2,2,V(50,0,0))
        for inputs in ([a.Faces[0]], [a,b], [a.Faces[0],b.Faces[0]],
                       [a.Faces[0],Part.makeLine(V(0,0,0),V(1,1,1))]):
            with self.assertRaises(ValueError):stitch_shapes(inputs)
        # Three faces sharing the same edge cannot form a manifold shell.
        base=Part.Face(Part.makePolygon([V(0,0,0),V(5,0,0),V(5,5,0),V(0,5,0),V(0,0,0)]))
        def side(z):
            return Part.Face(Part.makePolygon([V(0,0,0),V(5,0,0),V(5,0,z),V(0,0,z),V(0,0,0)]))
        with self.assertRaises(ValueError):stitch_shapes([base,side(5),side(-5)])

    def test_working_tolerance_retry_preserves_sources(self):
        faces=[f.copy() for f in Part.makeBox(10,10,10).Faces]
        faces[-1].translate(V(0,0,0.00005))
        before=[f.getTolerance(1) for f in faces]
        with self.assertRaises(ValueError):stitch_shapes(faces,0.0000001)
        solid,free,used=stitch_shapes(faces,.0001)
        self.assertTrue(used);self.assertEqual(free,0);self.assertTrue(solid.isValid())
        self.assertEqual(before,[f.getTolerance(1) for f in faces])
        faces[-1].translate(V(0,0,.01))
        with self.assertRaises(ValueError):stitch_shapes(faces,.0001)

    def test_independent_patches_cylinder_save_reload_and_thickness(self):
        a,b=self.circle(0,5),self.circle(20,5)
        loft=create_loft(self.doc,[(a,[]),(b,[])])
        self.doc.recompute()
        p1,p2=self.caps(loft)
        obj=create_stitch(self.doc,[loft,p1])
        self.doc.recompute()
        self.assertEqual(obj.StatusMessage,"OK");self.assertEqual(obj.ResultType,"Shell")
        self.assertGreater(obj.FreeEdges,0)
        obj.Sources=[loft,p1,p2];self.doc.recompute()
        self.assertEqual(obj.StatusMessage,"OK");self.assertEqual(obj.ResultType,"Solid")
        self.assertEqual(obj.FreeEdges,0);self.assertAlmostEqual(obj.Shape.Volume,500*math.pi,places=5)
        obj.Shape.check(True)
        hollow=obj.Shape.makeThickness(self.cap_faces(obj.Shape,(p1,p2)),-1.,.01)
        self.assertTrue(hollow.isValid());hollow.check(True)
        self.assertAlmostEqual(hollow.Volume,180*math.pi,places=4)
        # Source references remain parametric on edit and after saving.
        b.Placement.Base=V(0,0,25);self.doc.recompute()
        self.assertEqual(obj.StatusMessage,"OK")
        self.assertAlmostEqual(obj.Shape.Volume,625*math.pi,places=5)
        with tempfile.TemporaryDirectory() as folder:
            path=os.path.join(folder,"Stitch.FCStd");name=obj.Name
            self.doc.saveAs(path);App.closeDocument(self.doc.Name)
            self.doc=App.openDocument(path);restored=self.doc.getObject(name)
            restored.touch();self.doc.recompute()
            self.assertEqual(restored.StatusMessage,"OK")
            self.assertEqual(restored.ResultType,"Solid")
            self.assertEqual(len(restored.Sources),3)

    def test_slot_circle_caps_from_original_sketches(self):
        a,b,c,d=self.slot(60),self.slot(45),self.circle(15),self.circle(0)
        loft=create_loft(self.doc,[(o,[]) for o in (a,b,c,d)])
        loft.SpanModes=["Ruled","Smooth","Ruled"]
        # The slot↔circle loft fits source curves within a small tolerance.
        # Caps made directly from original sketches need the sewing retry.
        p=create_patch(self.doc,[(a,["Edge"+str(i+1) for i in range(4)])])
        q=create_patch(self.doc,[(d,["Edge1"])])
        self.doc.recompute()
        stitch=create_stitch(self.doc,[loft,p,q]);self.doc.recompute()
        self.assertEqual(stitch.StatusMessage,"OK")
        self.assertEqual(stitch.ResultType,"Solid")
        self.assertTrue(stitch.UsedToleranceFallback)
        stitch.Shape.check(True)
        hollow=stitch.Shape.makeThickness(self.cap_faces(stitch.Shape,(p,q)),-1.,.01)
        self.assertTrue(hollow.isValid());self.assertEqual(len(hollow.Solids),1)
        try:hollow.check(True)
        except Exception as exc:
            lines=[line for line in str(exc).splitlines() if line.startswith("Error in")]
            self.assertTrue(lines and all("GeomAbs_C0" in line for line in lines),str(exc))

    def test_slot_circle_stitch_and_thickness_release_gate(self):
        refs=[(o,[]) for o in (self.slot(60),self.slot(45),self.circle(15),self.circle(0))]
        loft=create_loft(self.doc,refs);loft.SpanModes=["Ruled","Smooth","Ruled"]
        self.doc.recompute();self.assertEqual(loft.StatusMessage,"OK")
        p1,p2=self.caps(loft)
        stitch=create_stitch(self.doc,[p2,loft,p1]) # independent of selection order
        self.doc.recompute()
        self.assertEqual(stitch.StatusMessage,"OK");self.assertEqual(stitch.ResultType,"Solid")
        self.assertEqual(stitch.FreeEdges,0)
        solid=stitch.Shape;self.assertTrue(solid.isValid());solid.check(True)
        caps=self.cap_faces(solid,(p1,p2))
        for offset in (-.5,-1.,1.):
            result=solid.makeThickness(caps,offset,.01)
            self.assertTrue(result.isValid());self.assertEqual(len(result.Solids),1)
            self.assertGreater(result.Volume,0)
            try:
                result.check(True)
            except Exception as exc:
                errors=[line for line in str(exc).splitlines() if line.startswith("Error in")]
                self.assertTrue(errors and all("GeomAbs_C0" in line for line in errors),str(exc))
                print("Stitch → Thickness {} mm: valid solid, known GeomAbs_C0 detailed check warnings".format(offset),flush=True)
            else:print("Stitch → Thickness {} mm: strict check passed".format(offset),flush=True)

if __name__=="__main__":unittest.main()

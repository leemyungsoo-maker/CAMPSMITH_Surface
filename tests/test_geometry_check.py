# SPDX-License-Identifier: LGPL-2.1-or-later
import os
import tempfile
import unittest

import FreeCAD as A
import Part

from campsmith_surface.geometry_check import create_checked_copy, check_source, inspect_geometry

V=A.Vector


class GeometryCheckTests(unittest.TestCase):
    def setUp(self):
        self.doc=A.newDocument("CheckGeometry")
    def tearDown(self):
        A.closeDocument(self.doc.Name)

    def feature(self,name,shape):
        obj=self.doc.addObject("Part::Feature",name)
        obj.Shape=shape
        return obj

    def test_detached_copy_survives_source_history_deletion(self):
        d=self.doc
        box=d.addObject("Part::Box","Box")
        box.Length=20;box.Width=15;box.Height=10
        cylinder=d.addObject("Part::Cylinder","Hole")
        cylinder.Radius=3;cylinder.Height=10;cylinder.Placement.Base=V(10,7,0)
        cut=d.addObject("Part::Cut","Cut");cut.Base=box;cut.Tool=cylinder
        d.recompute()
        self.assertTrue(cut.OutList)
        volume=cut.Shape.Volume
        obj,r=create_checked_copy(d,cut)
        self.assertEqual(r.kind,"Solid")
        self.assertEqual(r.free_edges,0)
        self.assertEqual(obj.TypeId,"Part::Feature")
        self.assertEqual(obj.OutList,[])
        self.assertEqual(obj.InList,[])
        self.assertEqual(obj.Shape.ShapeType,"Solid")
        self.assertAlmostEqual(obj.Shape.Volume,volume,places=7)
        box.Length=25;d.recompute()
        self.assertNotAlmostEqual(cut.Shape.Volume,volume,places=4)
        self.assertAlmostEqual(obj.Shape.Volume,volume,places=7)
        d.removeObject(cut.Name)
        d.removeObject(cylinder.Name)
        d.removeObject(box.Name)
        d.recompute()
        self.assertTrue(obj.Shape.isValid())
        obj.Shape.check(True)
        self.assertAlmostEqual(obj.Shape.Volume,volume,places=7)
        with tempfile.TemporaryDirectory() as t:
            path=os.path.join(t,"checked.FCStd")
            d.saveAs(path)
            A.closeDocument(d.Name)
            self.doc=A.openDocument(path)
            self.assertEqual(len(self.doc.Objects),1)
            obj=self.doc.getObject("CheckedSolid")
            self.assertEqual(obj.OutList,[])
            self.assertEqual(obj.Shape.ShapeType,"Solid")
            self.assertAlmostEqual(obj.Shape.Volume,volume,places=7)

    def test_world_placement_and_container_independence(self):
        d=self.doc
        container=d.addObject("App::Part","Container")
        container.Placement=A.Placement(V(100,200,300),A.Rotation(V(0,0,1),30))
        source=self.feature("Source",Part.makeBox(10,20,30))
        container.addObject(source)
        source.Placement=A.Placement(V(3,5,7),A.Rotation(V(1,0,0),20))
        d.recompute()
        expected=container.Placement.multVec(source.Shape.CenterOfMass)
        obj,_=create_checked_copy(d,source)
        self.assertLess((obj.Shape.CenterOfMass-expected).Length,1e-7)
        self.assertEqual(obj.InList,[])
        self.assertEqual(obj.OutList,[])
        self.assertNotIn(obj,container.Group)
        container.Placement.Base=V(40,5,8)
        d.recompute()
        self.assertLess((obj.Shape.CenterOfMass-expected).Length,1e-7)

    def test_surface_check_and_tangent_diagnostics(self):
        box=Part.makeBox(10,10,10)
        edge=box.Edges[0]
        sides=box.ancestorsOfType(edge,Part.Face)
        shell=Part.makeShell(sides)
        source=self.feature("BentShell",shell)
        before=len(self.doc.Objects)
        shape,r=check_source(self.doc,source)
        self.assertEqual(shape.ShapeType,"Shell")
        self.assertEqual(r.kind,"Surface")
        self.assertEqual(r.faces,2)
        self.assertEqual(r.free_edges,6)
        self.assertEqual(r.tangent_breaks,1)
        self.assertEqual(len(r.break_names),1)
        self.assertIn(r.break_names[0],r.summary())
        self.assertEqual(r.nonmanifold_edges,0)
        self.assertEqual(len(self.doc.Objects),before)
        self.assertTrue(r.can_copy)
        obj,report=create_checked_copy(self.doc,source)
        self.assertEqual(report.kind,"Surface")
        self.assertEqual(obj.Shape.ShapeType,"Shell")
        self.assertEqual(obj.OutList,[])
        self.assertEqual(obj.InList,[])
        self.assertAlmostEqual(obj.Shape.Area,shell.Area)
        self.doc.removeObject(source.Name);self.doc.recompute()
        self.assertTrue(obj.Shape.isValid())
        self.assertEqual(len(obj.Shape.Faces),2)
        obj.Shape.check(True)
        # Flat adjacent sewn patches are reported as G1.
        flat=Part.makeShell([Part.makePlane(10,10),Part.makePlane(10,10,V(10,0,0))])
        r=inspect_geometry(flat)
        self.assertEqual(r.tangent_edges,1)
        self.assertEqual(r.tangent_breaks,0)
        self.assertEqual(r.free_edges,6)

    def test_invalid_surface_rejected_without_output(self):
        p=Part.makePolygon([V(0,0,0),V(10,10,0),V(0,10,0),V(10,0,0),V(0,0,0)])
        source=self.feature("CrossingFace",Part.Face(p))
        before=len(self.doc.Objects)
        with self.assertRaisesRegex(ValueError,"Geometry check failed"):
            create_checked_copy(self.doc,source)
        self.assertEqual(len(self.doc.Objects),before)

    def test_single_solid_compound_and_multisolid(self):
        box=Part.makeBox(10,20,30)
        source=self.feature("CompoundOne",Part.Compound([box]))
        obj,r=create_checked_copy(self.doc,source)
        self.assertEqual(obj.Shape.ShapeType,"Solid")
        self.assertEqual(r.kind,"Solid")
        second=Part.makeBox(5,5,5,V(100,0,0))
        source=self.feature("CompoundTwo",Part.Compound([box,second]))
        before=len(self.doc.Objects)
        shape,r=check_source(self.doc,source)
        self.assertEqual(len(self.doc.Objects),before)
        self.assertEqual(r.kind,"Multi-solid")
        self.assertEqual(r.solids,2)
        self.assertTrue(r.can_copy)
        obj,r=create_checked_copy(self.doc,source)
        self.assertEqual(obj.Shape.ShapeType,"Compound")
        self.assertEqual(len(obj.Shape.Solids),2)
        self.assertEqual(obj.OutList,[])
        self.assertAlmostEqual(obj.Shape.Volume,box.Volume+second.Volume)
        obj.Shape.check(True)

    def test_surface_compound_snapshots_remain_independent(self):
        source=self.feature("SurfaceCompound",Part.Compound([
            Part.makePlane(10,20),Part.makePlane(2,5,V(30,0,0))]))
        shape,report=check_source(self.doc,source)
        self.assertEqual(len(self.doc.Objects),1)
        self.assertEqual(report.kind,"Surface")
        self.assertEqual(shape.ShapeType,"Compound")
        self.assertEqual(report.faces,2)
        obj,_=create_checked_copy(self.doc,source)
        self.assertEqual(obj.Shape.ShapeType,"Compound")
        self.assertEqual(obj.OutList,[])
        self.assertEqual(obj.InList,[])
        self.assertAlmostEqual(obj.Shape.Area,210.)
        source.Shape=Part.makePlane(4,5)
        self.doc.recompute()
        self.assertAlmostEqual(obj.Shape.Area,210.)
        # A previously passing result must not allow an invalid updated shape
        # to be copied; existing snapshots stay intact.
        p=Part.makePolygon([V(0,0,0),V(10,10,0),V(0,10,0),V(10,0,0),V(0,0,0)])
        source.Shape=Part.Face(p);self.doc.recompute()
        with self.assertRaisesRegex(ValueError,"Geometry check failed"):
            create_checked_copy(self.doc,source)
        self.assertEqual(len(self.doc.Objects),2)
        self.assertTrue(obj.Shape.isValid())

    def test_curve_and_mixed_input_rejected(self):
        curve=self.feature("Curve",Part.makeLine(V(),V(1,0,0)))
        before=len(self.doc.Objects)
        with self.assertRaisesRegex(ValueError,"not an empty object or curve"):
            create_checked_copy(self.doc,curve)
        self.assertEqual(len(self.doc.Objects),before)
        mixed=self.feature("Mixed",Part.Compound([Part.makeBox(10,10,10),Part.makeLine(V(20,0,0),V(40,0,0))]))
        with self.assertRaisesRegex(ValueError,"loose curves"):
            create_checked_copy(self.doc,mixed)


if __name__=="__main__":
    unittest.main()

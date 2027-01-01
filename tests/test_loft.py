# SPDX-License-Identifier: LGPL-2.1-or-later
"""Run with FreeCAD Python, or exec this file in the FreeCAD Python console."""
import os
import tempfile
import unittest
import FreeCAD as App
import Part
import Sketcher
from campsmith_surface.loft import build_surface, create_loft, profile_wire


class LoftTests(unittest.TestCase):
    def setUp(self):
        self.doc = App.newDocument("SurfaceLoftTest")

    def tearDown(self):
        if self.doc and App.getDocument(self.doc.Name):
            App.closeDocument(self.doc.Name)

    def circle(self, radius, height, body=None):
        sketch = (body.newObject if body else self.doc.addObject)("Sketcher::SketchObject", "Profile")
        sketch.addGeometry(Part.Circle(App.Vector(), App.Vector(0, 0, 1), radius), False)
        sketch.Placement.Base = App.Vector(0, 0, height)
        self.doc.recompute()
        return sketch

    def line(self, length, height):
        sketch = self.doc.addObject("Sketcher::SketchObject", "Profile")
        sketch.addGeometry(Part.LineSegment(App.Vector(0,0,0), App.Vector(length,0,0)), False)
        sketch.Placement.Base = App.Vector(0, 0, height)
        self.doc.recompute()
        return sketch

    def test_closed_profiles_and_recompute(self):
        lower, upper = self.circle(5, 0), self.circle(8, 10)
        obj = create_loft(self.doc, [(lower, []), (upper, [])])
        self.doc.recompute()
        self.assertEqual(obj.StatusMessage, "OK")
        self.assertTrue(obj.Shape.isValid())
        self.assertEqual(len(obj.Shape.Solids), 0)
        self.assertAlmostEqual(obj.Shape.BoundBox.ZLength, 10, places=5)
        upper.Placement.Base = App.Vector(0,0,20)
        self.doc.recompute()
        self.assertAlmostEqual(obj.Shape.BoundBox.ZLength, 20, places=5)
        self.assertTrue(obj.Shape.isValid())

    def test_open_profiles_and_ruled(self):
        a, b = self.line(5, 0), self.line(10, 10)
        s = build_surface([(a, ["Edge1"]), (b, ["Edge1"])], ruled=True)
        self.assertEqual(len(s.Faces), 1)
        self.assertEqual(len(s.Solids), 0)
        self.assertTrue(s.isValid())

    def test_multiple_edges(self):
        a = self.doc.addObject("Sketcher::SketchObject", "LProfile")
        a.addGeometry(Part.LineSegment(App.Vector(0,0,0), App.Vector(5,0,0)), False)
        a.addGeometry(Part.LineSegment(App.Vector(5,0,0), App.Vector(5,5,0)), False)
        self.doc.recompute()
        self.assertEqual(len(profile_wire(a, ["Edge1", "Edge2"]).Edges), 2)

    def test_nested_body_placement(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        body.Placement.Base = App.Vector(50, 0, 0)
        a = self.circle(5, 0, body)
        self.assertAlmostEqual(profile_wire(a, []).BoundBox.Center.x, 50, places=6)
        self.assertAlmostEqual(profile_wire(a, ["Edge1"]).BoundBox.Center.x, 50, places=6)

    def test_invalid_inputs(self):
        a, b = self.circle(5, 0), self.line(10, 10)
        with self.assertRaises(ValueError):
            build_surface([(a, [])])
        with self.assertRaises(ValueError):
            build_surface([(a, []), (b, [])])
        with self.assertRaises(ValueError):
            build_surface([(a, []), (a, [])])
        c = self.doc.addObject("Sketcher::SketchObject", "Disconnected")
        c.addGeometry(Part.LineSegment(App.Vector(0,0,0), App.Vector(5,0,0)), False)
        c.addGeometry(Part.LineSegment(App.Vector(10,0,0), App.Vector(15,0,0)), False)
        self.doc.recompute()
        with self.assertRaises(ValueError):
            profile_wire(c, [])

    def test_save_reload(self):
        a, b = self.circle(5, 0), self.circle(8, 10)
        obj = create_loft(self.doc, [(a, []), (b, [])])
        self.doc.recompute()
        with tempfile.TemporaryDirectory() as directory:
            filename = os.path.join(directory, "Loft.FCStd")
            name = obj.Name
            self.doc.saveAs(filename)
            App.closeDocument(self.doc.Name)
            self.doc = App.openDocument(filename)
            restored = self.doc.getObject(name)
            restored.Profiles[1][0].Placement.Base = App.Vector(0,0,15)
            self.doc.recompute()
            self.assertEqual(restored.StatusMessage, "OK")
            self.assertTrue(restored.Shape.isValid())
            self.assertAlmostEqual(restored.Shape.BoundBox.ZLength, 15, places=5)

if __name__ == "__main__":
    unittest.main(argv=["test_loft"], exit=False)

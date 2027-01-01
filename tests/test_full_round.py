# SPDX-License-Identifier: LGPL-2.1-or-later
import math
import os
import tempfile
import unittest

import FreeCAD as A
import Part

from campsmith_surface.edit import create_fillet, fillet_shape
from campsmith_surface.full_round import full_round_shape

V = A.Vector


def edge_names(shape, predicate):
    return ["Edge%d" % (i+1) for i,e in enumerate(shape.Edges) if predicate(e)]


def box_edges(shape, height=10):
    return edge_names(shape, lambda e: abs(e.Length-20)<1e-7 and
                      abs(e.CenterOfMass.z-height)<1e-7)


class FullRoundTests(unittest.TestCase):
    def assert_valid(self, shape):
        self.assertTrue(shape.isValid())
        shape.check(True)

    def test_box_exact_limit(self):
        source=Part.makeBox(20,4,10)
        names=box_edges(source)
        before=source.Volume
        result,radius=full_round_shape(source,names)
        self.assertEqual(result.ShapeType,"Solid")
        self.assertAlmostEqual(radius,2.,places=8)
        self.assert_valid(result)
        self.assertEqual(len(result.Faces),6)
        self.assertFalse(any(isinstance(f.Surface,Part.Plane) and
                             abs(f.CenterOfMass.z-10)<1e-7 for f in result.Faces))
        self.assertAlmostEqual(result.Volume,20*(4*8+2*math.pi),places=6)
        self.assertEqual(source.Volume,before)

    def test_tube_lip(self):
        source=Part.makeCylinder(10,12).cut(Part.makeCylinder(6,12))
        names=edge_names(source,lambda e:isinstance(e.Curve,Part.Circle) and abs(e.CenterOfMass.z-12)<1e-7)
        result,radius=full_round_shape(source,names)
        self.assertEqual(result.ShapeType,"Solid")
        self.assertAlmostEqual(radius,2.,places=8)
        self.assert_valid(result)
        self.assertFalse(any(isinstance(f.Surface,Part.Plane) and
                             abs(f.CenterOfMass.z-12)<1e-7 for f in result.Faces))
        self.assertAlmostEqual(result.Volume,math.pi*(100-36)*10+math.pi*8*math.pi*4,places=5)
        self.assertEqual(len(source.Faces),4)

    def test_concave_slot(self):
        source=Part.makeBox(20,10,10).cut(Part.makeBox(20,4,5,V(0,3,5)))
        result,radius=full_round_shape(source,box_edges(source,5))
        self.assertEqual(result.ShapeType,"Solid")
        self.assertAlmostEqual(radius,2.)
        self.assertAlmostEqual(result.Volume,source.Volume+20*(8-2*math.pi),places=6)
        self.assert_valid(result)

    def test_open_tube_lip(self):
        tube=Part.makeCylinder(10,12).cut(Part.makeCylinder(6,12))
        shell=Part.makeShell([f for f in tube.Faces if not
                              (isinstance(f.Surface,Part.Plane) and f.CenterOfMass.z<1e-7)])
        names=edge_names(shell,lambda e:isinstance(e.Curve,Part.Circle) and abs(e.CenterOfMass.z-12)<1e-7)
        result,radius=full_round_shape(shell,names)
        self.assertEqual(result.ShapeType,"Shell")
        self.assertFalse(result.isClosed())
        self.assertAlmostEqual(radius,2.)
        self.assert_valid(result)

    def test_open_shell(self):
        box=Part.makeBox(20,4,10)
        shell=Part.makeShell([f for f in box.Faces if
                             abs(f.CenterOfMass.z-10)<1e-7 or
                             abs(f.CenterOfMass.y)<1e-7 or abs(f.CenterOfMass.y-4)<1e-7])
        result,radius=full_round_shape(shell,box_edges(shell))
        self.assertEqual(result.ShapeType,"Shell")
        self.assertFalse(result.isClosed())
        self.assertAlmostEqual(radius,2.,places=8)
        self.assert_valid(result)
        self.assertEqual(len(result.Faces),3)
        self.assertAlmostEqual(result.Area,20*(16+2*math.pi),places=6)

    def test_inclined_sides_and_rotated(self):
        w=Part.makePolygon([V(0,0,0),V(0,8,0),V(0,6,10),V(0,2,10),V(0,0,0)])
        source=Part.Face(w).extrude(V(20,0,0))
        names=box_edges(source)
        source.rotate(V(),V(1,1,1),27)
        source.translate(V(4,-9,31))
        result,radius=full_round_shape(source,names)
        self.assertAlmostEqual(radius,2.439607805437,places=7)
        self.assert_valid(result)

    def test_invalid_selections_and_varying_width(self):
        box=Part.makeBox(20,4,10)
        names=box_edges(box)
        with self.assertRaisesRegex(ValueError,"two opposite edges"):
            full_round_shape(box,names[:1])
        with self.assertRaisesRegex(ValueError,"meeting at a corner"):
            full_round_shape(box,["Edge10","Edge2"])
        with self.assertRaisesRegex(ValueError,"one middle face"):
            full_round_shape(box,["Edge10","Edge11"])
        # top width varies along x; no constant-radius full round fits.
        profile=Part.Face(Part.makePolygon([V(0,0,0),V(20,0,0),V(20,6,0),V(0,4,0),V(0,0,0)]))
        wedge=profile.extrude(V(0,0,10))
        names=edge_names(wedge,lambda e:abs(e.CenterOfMass.z-10)<1e-7 and e.Length>=19.99)
        with self.assertRaisesRegex(ValueError,"varies|twist|does not converge"):
            full_round_shape(wedge,names)

    def test_legacy_feature_restore(self):
        doc=A.newDocument("LegacyFillet")
        try:
            source=doc.addObject("Part::Feature","Source")
            source.Shape=Part.makeBox(20,4,10)
            fillet=create_fillet(doc,(source,["Edge1"]))
            fillet.Radius=.7
            doc.recompute()
            fillet.removeProperty("Mode")
            fillet.removeProperty("ComputedRadius")
            with tempfile.TemporaryDirectory() as tmp:
                path=os.path.join(tmp,"legacy.FCStd")
                doc.saveAs(path)
                A.closeDocument(doc.Name)
                doc=A.openDocument(path)
                fillet=doc.getObject("CampsmithFillet")
                fillet.touch()
                doc.recompute()
                self.assertEqual(str(fillet.Mode),"Constant Radius")
                self.assertEqual(fillet.StatusMessage,"OK")
                self.assertAlmostEqual(fillet.Radius.Value,.7)
        finally:
            A.closeDocument(doc.Name)

    def test_parametric_and_reload(self):
        doc=A.newDocument("FullRound")
        try:
            source=doc.addObject("Part::Feature","Source")
            source.Shape=Part.makeBox(20,4,10)
            names=box_edges(source.Shape)
            fillet=create_fillet(doc,(source,names),"Full Round")
            doc.recompute()
            self.assertEqual(fillet.StatusMessage,"OK")
            self.assertAlmostEqual(fillet.ComputedRadius.Value,2.)
            fillet.Mode="Constant Radius"
            fillet.Radius=.5
            doc.recompute()
            self.assertEqual(fillet.StatusMessage,"OK")
            self.assertEqual(fillet.ComputedRadius.Value,0.)
            self.assertAlmostEqual(fillet.Shape.Volume,fillet_shape(source.Shape,names,.5).Volume)
            fillet.Mode="Full Round"
            doc.recompute()
            self.assertEqual(fillet.StatusMessage,"OK")
            self.assertAlmostEqual(fillet.Radius.Value,.5)
            with tempfile.TemporaryDirectory() as tmp:
                path=os.path.join(tmp,"full-round.FCStd")
                doc.saveAs(path)
                A.closeDocument(doc.Name)
                doc=A.openDocument(path)
                fillet=doc.getObject("CampsmithFillet")
                fillet.touch()
                doc.recompute()
                self.assertEqual(str(fillet.Mode),"Full Round")
                self.assertEqual(fillet.StatusMessage,"OK")
                self.assertAlmostEqual(fillet.ComputedRadius.Value,2.)
                self.assert_valid(fillet.Shape)
                fillet.Mode="Constant Radius"
                doc.recompute()
                self.assertEqual(fillet.StatusMessage,"OK")
                self.assertAlmostEqual(fillet.Radius.Value,.5)
        finally:
            A.closeDocument(doc.Name)


if __name__=="__main__":
    unittest.main()

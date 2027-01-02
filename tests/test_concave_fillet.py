# SPDX-License-Identifier: LGPL-2.1-or-later
"""Orthogonal plane-cylinder fillet and optional private regression model."""
import math
import os
import unittest
import FreeCAD as A
import Part
from campsmith_surface.concave_fillet import concave_cylinder_fillet,_same_boundary,_naked
from campsmith_surface.edit import fillet_shape
from campsmith_surface.loft import _world_shape

V=A.Vector


def circular_junction(shape):
    return next(e for e in shape.Edges if isinstance(e.Curve,Part.Circle)
                and abs(e.Length-25*math.pi)<1e-5
                and abs(e.CenterOfMass.z-65)<1e-5
                and e.CenterOfMass.y<0)


class ConcaveFilletTests(unittest.TestCase):
    def test_exact_torus_and_original_openings(self):
        cylinder=Part.makeCylinder(25,90)
        # Move the periodic seam away from the tangent side faces so the
        # input is a clean manifold rather than a seam-coincident example.
        cylinder.rotate(V(),V(0,0,1),90)
        solid=cylinder.fuse(Part.makeBox(50,60,35,V(-25,-60,30))).removeSplitter()
        solid=solid.Solids[0]
        shell=Part.makeShell([f for f in solid.Faces
                             if not (isinstance(f.Surface,Part.Plane) and
                             (abs(f.CenterOfMass.z-90)<1e-7 or abs(f.CenterOfMass.z)<1e-7
                              or abs(f.CenterOfMass.y+60)<1e-7))])
        for source in (solid,shell):
            edge=circular_junction(source)
            original_area=source.Area
            original_tolerance=source.getTolerance(1)
            for radius in (2.,10.,20.):
                result=concave_cylinder_fillet(source,edge,radius)
                self.assertTrue(result.isValid());result.check(True)
                self.assertEqual(len(result.Solids),len(source.Solids))
                torus=next(f.Surface for f in result.Faces if isinstance(f.Surface,Part.Toroid))
                self.assertAlmostEqual(torus.MinorRadius,radius,places=6)
                self.assertAlmostEqual(torus.MajorRadius,25+radius,places=6)
                if not source.Solids:
                    self.assertFalse(result.isClosed())
                    self.assertTrue(_same_boundary(_naked(source),_naked(result)))
                else:self.assertGreater(result.Volume,source.Volume)
                self.assertEqual(source.getTolerance(1),original_tolerance)
                self.assertAlmostEqual(source.Area,original_area,places=7)
            with self.assertRaises(ValueError):
                concave_cylinder_fillet(source,edge,30.)

    @unittest.skipUnless(os.environ.get("CAMPSMITH_FILLET_TEST2_FILE"),
                         "Optional local user-supplied fillet regression model")
    def test_user_model_single_and_three_edge_fillet(self):
        doc=A.openDocument(os.environ["CAMPSMITH_FILLET_TEST2_FILE"])
        try:
            for obj in (doc.CampsmithStitch,doc.CampsmithStitch001):
                source=_world_shape(obj,"")
                original_area=source.Area
                original_tolerance=source.getTolerance(1)
                for radius,names in ((10.,["Edge14"]),(20.,["Edge14"]),
                                     (10.,["Edge14","Edge18","Edge21"])):
                    result=fillet_shape(source,names,radius)
                    self.assertTrue(result.isValid());result.check(True)
                    self.assertEqual(len(result.Solids),len(source.Solids))
                    if len(names)==1:
                        self.assertTrue(any(isinstance(f.Surface,Part.Toroid) and
                                       abs(f.Surface.MinorRadius-radius)<1e-6 for f in result.Faces))
                    self.assertEqual(source.getTolerance(1),original_tolerance)
                    self.assertAlmostEqual(source.Area,original_area,places=7)
        finally:
            A.closeDocument(doc.Name)


if __name__=="__main__":unittest.main()

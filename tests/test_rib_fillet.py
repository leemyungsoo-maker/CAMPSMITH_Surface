# SPDX-License-Identifier: LGPL-2.1-or-later
"""Optional regression for a private multi-edge rib/foot corner model.

The input model is intentionally not distributed with the workbench.
The standard OCCT result can pass BOP while having a larger local corner
tolerance. These tests check topology and validity, not precision parity.
"""
import os
import unittest
import FreeCAD as A
import Part
from campsmith_surface.edit import fillet_shape
from campsmith_surface.loft import _world_shape


@unittest.skipUnless(os.environ.get("CAMPSMITH_FILLET_TEST3_FILE"),
                     "Optional local user-supplied rib fillet regression model")
class RibFilletTests(unittest.TestCase):
    def setUp(self):
        self.doc=A.openDocument(os.environ["CAMPSMITH_FILLET_TEST3_FILE"])
        self.source=_world_shape(self.doc.Pad001,"")

    def tearDown(self):
        A.closeDocument(self.doc.Name)

    def test_simultaneous_rib_and_front(self):
        volume=self.source.Volume
        tolerance=self.source.getTolerance(1)
        names=["Edge"+str(i) for i in (18,19,20,22,23,24,25,26,27,28)]
        for radius in (1.,2.,3.,4.,6.,8.,9.5):
            result=fillet_shape(self.source,names,radius)
            self.assertTrue(result.isValid());result.check(True)
            self.assertEqual(len(result.Solids),1)
            self.assertEqual(len(result.Shells),1)
            self.assertEqual(self.source.getTolerance(1),tolerance)
            self.assertAlmostEqual(self.source.Volume,volume,places=6)
        # R4.5, R5, and R5.5 fail on the current kernel; do not encode
        # that failure as a requirement for future improved solvers.

    def test_rib_r2_selected_only_two_stage_diagnostic(self):
        # The user's eight-edge selection fails as a single native fillet
        # at R2. Verify the manual staged alternative, without automatically
        # adding Edge22/Edge24 or claiming precision parity.
        original=self.source
        first=fillet_shape(original,["Edge%d"%i for i in (18,19,20,25,26)],2.)
        first.check(True)
        remaining=[original.Edges[i-1] for i in (27,28,23)]
        names=[]
        for orig in remaining:
            matches=["Edge%d"%(i+1) for i,e in enumerate(first.Edges)
                     if all(Part.Vertex(e.valueAt(e.FirstParameter+
                                (e.LastParameter-e.FirstParameter)*t)).distToShape(orig)[0]<1e-6
                            for t in (.05,.25,.5,.75,.95))]
            self.assertEqual(len(matches),1)
            names.extend(matches)
        second=fillet_shape(first,names,2.)
        self.assertTrue(second.isValid())
        second.check(True)
        self.assertEqual(len(second.Solids),1)
        # Actual BRep tolerance is greater than the automatic retry limit;
        # this is a diagnostic/manual workaround, not an engine fallback.

    def test_rib_r5_two_stage_diagnostic(self):
        original=self.source
        first=fillet_shape(original,["Edge27","Edge28"],5.)
        first.check(True)
        remaining=[original.Edges[i-1] for i in (18,19,20,22,23,24,25,26)]
        edges=[]
        for i,e in enumerate(first.Edges):
            pts=[e.valueAt(e.FirstParameter+(e.LastParameter-e.FirstParameter)*f)
                 for f in (.05,.5,.95)]
            still_selected=any(all(Part.Vertex(p).distToShape(g)[0]<1e-6 for p in pts)
                               for g in remaining)
            front=(abs(e.BoundBox.XMin-70)<1e-6 and abs(e.BoundBox.XMax-70)<1e-6
                   and abs(e.BoundBox.ZMin-20)<1e-6 and abs(e.BoundBox.ZMax-20)<1e-6)
            if still_selected or front:edges.append("Edge"+str(i+1))
        self.assertTrue(edges)
        second=fillet_shape(first,edges,5.)
        self.assertTrue(second.isValid());second.check(True)
        self.assertEqual(len(second.Solids),1)
        # The observed result still has roughly 0.015 mm tolerance at
        # mixed corners; it is a diagnostic, not an automatic retry.


if __name__=="__main__":unittest.main()

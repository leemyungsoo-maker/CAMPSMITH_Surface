# SPDX-License-Identifier: LGPL-2.1-or-later
import os
import tempfile
import unittest
import FreeCAD as App
import Part
import Sketcher
from campsmith_surface.patch import (PATCH_MODES,make_patch,create_patch,
                                    boundary_chain,boundary_selection,free_edge_indices)
from campsmith_surface.loft import create_loft
from campsmith_surface.thickness_check import capped_loft,check_thickness
V=App.Vector


class PatchThicknessTests(unittest.TestCase):
    def setUp(self):self.doc=App.newDocument("PatchTest")
    def tearDown(self):App.closeDocument(self.doc.Name)

    def feature(self,shape):
        obj=self.doc.addObject("Part::Feature","Source");obj.Shape=shape;self.doc.recompute()
        return obj

    def slot(self,z):
        obj=self.doc.addObject("Sketcher::SketchObject","Slot")
        for g in (Part.LineSegment(V(-35,-14,0),V(35,-14,0)),
                  Part.Arc(V(35,-14,0),V(49,0,0),V(35,14,0)),
                  Part.LineSegment(V(35,14,0),V(-35,14,0)),
                  Part.Arc(V(-35,14,0),V(-49,0,0),V(-35,-14,0))):
            obj.addGeometry(g,False)
        obj.Placement.Base=V(0,0,z);self.doc.recompute();return obj

    def circle(self,z,r=13):
        obj=self.doc.addObject("Sketcher::SketchObject","Circle")
        obj.addGeometry(Part.Circle(V(),V(0,0,1),r),False)
        obj.Placement.Base=V(0,0,z);self.doc.recompute();return obj

    def test_patch_circle_and_nonplanar(self):
        c=make_patch([Part.makeCircle(5)])
        self.assertAlmostEqual(c.Area,25*3.141592653589793,places=6)
        e=Part.makePolygon([V(0,0,0),V(10,0,1),V(10,10,0),V(0,10,2),V(0,0,0)]).Edges
        self.assertTrue(make_patch(e).isValid())
        with self.assertRaises(ValueError):make_patch(e[:2])
        with self.assertRaises(ValueError):make_patch([Part.makeCircle(5)],PATCH_MODES[1])

    def test_explicit_preselected_open_edges_do_not_expand_to_tails(self):
        a=self.feature(Part.makePolygon([V(-5,0,0),V(0,0,0),V(10,0,0),V(10,10,0)]))
        b=self.feature(Part.makePolygon([V(10,10,0),V(0,10,0),V(0,0,0),V(-5,-5,0)]))
        entries=[(a,"Edge2",None),(a,"Edge3",None),(b,"Edge1",None),(b,"Edge2",None)]
        expanded,chain=boundary_selection(entries,True)
        self.assertTrue(chain);self.assertEqual(len(expanded),6)
        refs,chain=boundary_selection(entries,True,prefer_explicit=True)
        self.assertFalse(chain);self.assertEqual(refs,[(o,n) for o,n,_ in entries])
        patch=create_patch(self.doc,[(a,["Edge2","Edge3"]),(b,["Edge1","Edge2"])])
        self.doc.recompute()
        self.assertEqual(patch.StatusMessage,"OK")
        self.assertAlmostEqual(patch.Shape.Area,100.,places=6)
        patch.Shape.check(True)
        # One pick still uses the connected boundary, and manual off remains off.
        refs,chain=boundary_selection(entries[:1],True,prefer_explicit=True)
        self.assertTrue(chain);self.assertEqual(len(refs),3)
        refs,chain=boundary_selection(entries[:1],False,prefer_explicit=True)
        self.assertFalse(chain);self.assertEqual(refs,[(a,"Edge2")])
        # One whole wire plus one explicit edge also counts as multiple picks.
        refs,chain=boundary_selection([(a,"",None),(b,"Edge1",None)],True,prefer_explicit=True)
        self.assertFalse(chain);self.assertEqual(len(refs),4)

    def test_supported_g1_g2_flat_frame(self):
        outer=Part.makePolygon([V(-10,-10,0),V(10,-10,0),V(10,10,0),V(-10,10,0),V(-10,-10,0)])
        inner=Part.makePolygon([V(-5,-5,0),V(-5,5,0),V(5,5,0),V(5,-5,0),V(-5,-5,0)])
        ring=Part.Face([outer,inner]);obj=self.feature(ring)
        names=["Edge"+str(i+1) for i,e in enumerate(obj.Shape.Edges)
               if max(abs(e.BoundBox.XMin),abs(e.BoundBox.XMax),abs(e.BoundBox.YMin),abs(e.BoundBox.YMax))<6]
        self.assertEqual(len(names),4)
        for mode in PATCH_MODES[1:]:
            patch=create_patch(self.doc,[(obj,names)]);patch.Continuity=mode
            self.doc.recompute()
            self.assertEqual(patch.StatusMessage,"OK")
            self.assertAlmostEqual(patch.Shape.Area,100,places=4)

    def test_patch_feature_join_persistence_and_thickness(self):
        a,b=self.circle(0,5),self.circle(20,5)
        loft=create_loft(self.doc,[(a,[]),(b,[])])
        self.doc.recompute();self.assertEqual(loft.StatusMessage,"OK")
        seed="Edge"+str(free_edge_indices(loft.Shape)[0]+1)
        chain=boundary_chain(loft,seed)
        self.assertEqual(len(chain),1)  # not a seam, nor the other cap loop
        patch=create_patch(self.doc,[(loft,chain)]);patch.JoinSource=True
        self.doc.recompute();self.assertEqual(patch.StatusMessage,"OK")
        self.assertFalse(patch.Shape.isClosed())
        free=free_edge_indices(patch.Shape);self.assertEqual(len(free),1)
        patch2=create_patch(self.doc,[(patch,["Edge"+str(free[0]+1)])]);patch2.JoinSource=True
        self.doc.recompute();self.assertEqual(patch2.StatusMessage,"OK")
        self.assertEqual(len(patch2.Shape.Solids),1);self.assertTrue(patch2.Shape.isValid())
        hollow,warnings=check_thickness(loft.Shape,-1.)
        self.assertFalse(warnings)
        self.assertAlmostEqual(hollow.Volume,180*3.141592653589793,places=3)
        with tempfile.TemporaryDirectory() as folder:
            path=os.path.join(folder,"Patch.FCStd");name=patch2.Name
            self.doc.saveAs(path);App.closeDocument(self.doc.Name);self.doc=App.openDocument(path)
            obj=self.doc.getObject(name);obj.touch();self.doc.recompute()
            self.assertEqual(obj.StatusMessage,"OK");self.assertTrue(obj.Shape.isValid())

    def test_slot_circle_release_gate(self):
        # Reproduces the reported Ruled–Smooth–Ruled slot→circle model.
        refs=[(o,[]) for o in (self.slot(60),self.slot(45),self.circle(15),self.circle(0))]
        loft=create_loft(self.doc,refs);loft.SpanModes=["Ruled","Smooth","Ruled"]
        self.doc.recompute();self.assertEqual(loft.StatusMessage,"OK")
        self.assertIn("Matched skin",loft.GeometryMethod)
        self.assertTrue(loft.Shape.isValid())
        # Check every shared edge's tangent planes (excluding seam endpoints).
        import math
        for edge in loft.Shape.Edges:
            faces=loft.Shape.ancestorsOfType(edge,Part.Face)
            if len(faces)!=2:continue
            for i in range(1,8):
                p=edge.valueAt(edge.FirstParameter+(edge.LastParameter-edge.FirstParameter)*i/8)
                normals=[f.normalAt(*f.Surface.parameter(p)) for f in faces]
                self.assertGreaterEqual(abs(normals[0].dot(normals[1])),math.cos(math.radians(.05)))
        # Exercise the actual parametric Patch feature twice as the user will.
        first=boundary_chain(loft,"Edge"+str(free_edge_indices(loft.Shape)[0]+1))
        self.assertGreater(len(first),1)
        patch=create_patch(self.doc,[(loft,first)]);patch.JoinSource=True
        self.doc.recompute();self.assertEqual(patch.StatusMessage,"OK")
        other=boundary_chain(patch,"Edge"+str(free_edge_indices(patch.Shape)[0]+1))
        patch2=create_patch(self.doc,[(patch,other)]);patch2.JoinSource=True
        self.doc.recompute();self.assertEqual(patch2.StatusMessage,"OK")
        self.assertTrue(patch2.Shape.isValid())
        self.assertEqual(len(patch2.Shape.Solids),1)
        solid,_=capped_loft(loft.Shape)
        self.assertAlmostEqual(patch2.Shape.Volume,solid.Volume,places=3)
        self.assertTrue(solid.isValid());self.assertEqual(len(solid.Solids),1)
        solid.check(True)  # strict source-solid BOP check
        for offset in (-.5,-1.,1.):
            hollow,warn=check_thickness(loft.Shape,offset)
            self.assertTrue(hollow.isValid());self.assertEqual(len(hollow.Solids),1)
            # Native OCCT offset can emit GeomAbs_C0 in the generated offset
            # surfaces. Do not silently accept any new BOP finding.
            if warn:
                self.assertTrue(all("GeomAbs_C0" in line for line in warn.splitlines() if line.startswith("Error in")),warn)
                print("Thickness {} mm: valid solid; OCCT detailed GeomAbs_C0 warning".format(offset),flush=True)
            else:print("Thickness {} mm: strict check passed".format(offset),flush=True)


if __name__=="__main__":unittest.main()

# SPDX-License-Identifier: LGPL-2.1-or-later
import unittest
import tempfile
import os
import FreeCAD as App
import Part
import Sketcher
from campsmith_surface.loft import create_loft,build_surface,profile_wire,connected_edge_names
from campsmith_surface.end_conditions import distance,sample_wire
from campsmith_surface.segments import _check_g1

V=App.Vector


class MixedLoftTests(unittest.TestCase):
    def setUp(self):
        self.doc=App.newDocument("MixedLoftTest")
    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def slot(self,z,length=70,r=14,disconnected=False):
        o=self.doc.addObject("Sketcher::SketchObject","Slot");a=length/2
        for g in [Part.LineSegment(V(-a,-r,0),V(a,-r,0)),
                  Part.Arc(V(a,-r,0),V(a+r,0,0),V(a,r,0)),
                  Part.LineSegment(V(a,r,0),V(-a,r,0)),
                  Part.Arc(V(-a,r,0),V(-a-r,0,0),V(-a,-r,0))]:
            o.addGeometry(g,False)
        if disconnected:
            o.addGeometry(Part.Circle(V(100,100,0),V(0,0,1),5),False)
        o.Placement.Base=V(0,0,z);self.doc.recompute();return o

    def circle(self,z,r=13,x=0):
        o=self.doc.addObject("Sketcher::SketchObject","Circle")
        o.addGeometry(Part.Circle(V(x,0,0),V(0,0,1),r),False)
        o.Placement.Base=V(0,0,z);self.doc.recompute();return o

    def test_chain_select_only_connected_slot(self):
        o=self.slot(0,disconnected=True)
        refs=connected_edge_names(o,"Edge2")
        self.assertEqual(set(refs),{"Edge1","Edge2","Edge3","Edge4"})
        self.assertEqual(refs[0],"Edge2")
        self.assertTrue(profile_wire(o,refs).isClosed())
        self.assertEqual(connected_edge_names(o,"Edge5"),["Edge5"])

    def test_open_chain(self):
        o=self.doc.addObject("Sketcher::SketchObject","Open")
        for a,b in [(V(0,0,0),V(10,0,0)),(V(10,0,0),V(15,5,0)),(V(30,0,0),V(40,0,0))]:
            o.addGeometry(Part.LineSegment(a,b),False)
        self.doc.recompute()
        self.assertEqual(set(connected_edge_names(o,"Edge2")),{"Edge1","Edge2"})
        self.assertFalse(profile_wire(o,connected_edge_names(o,"Edge2")).isClosed())

    def test_slot_slot_circle_circle(self):
        a,b,c,d=self.slot(60),self.slot(45),self.circle(15),self.circle(0)
        refs=[(obj,connected_edge_names(obj,"Edge1")) for obj in (a,b,c,d)]
        s=build_surface(refs,span_modes=["Ruled","Smooth","Ruled"])
        self.assertTrue(s.isValid())
        self.assertEqual(len(s.Shells),1)
        self.assertEqual(len(s.Solids),0)
        # Check that the outer spans contain the exact midpoint translate of
        # the identical cross-section, not a bulging spline.
        for first,second in ((a,b),(c,d)):
            w1,w2=profile_wire(first),profile_wire(second)
            mid=w1.copy();mid.translate((w2.CenterOfMass-w1.CenterOfMass)*.5)
            self.assertLess(max(distance(p,s) for p in sample_wire(mid)),1e-4)
        # Verify actual tangent planes on each side of both interior seams.
        for obj in (b,c):
            w=profile_wire(obj)
            z=w.CenterOfMass.z
            above=Part.makeCompound([face for face in s.Faces if face.CenterOfMass.z>z+1e-4])
            below=Part.makeCompound([face for face in s.Faces if face.CenterOfMass.z<z-1e-4])
            _check_g1(w,above,below,1e-4)

    def test_shifted_translated_profile(self):
        a,b,c=self.circle(0,5,0),self.circle(10,5,4),self.circle(30,9,5)
        s=build_surface([(o,[]) for o in (a,b,c)],span_modes=["Ruled","Smooth"])
        self.assertTrue(s.isValid())

    def test_varying_ruled_section_explicit_limit(self):
        a,b,c=self.circle(0,5),self.circle(10,7),self.circle(30,10)
        refs=[(o,[]) for o in (a,b,c)]
        with self.assertRaises(ValueError):
            build_surface(refs,span_modes=["Ruled","Smooth"])
        self.assertTrue(build_surface(refs,span_modes=["Ruled","Smooth"],g1_transitions=False).isValid())

    def test_mixed_feature_save_restore(self):
        a,b,c,d=self.circle(0,5),self.circle(5,5),self.circle(20,8),self.circle(25,8)
        obj=create_loft(self.doc,[(o,[]) for o in (a,b,c,d)])
        obj.SpanModes=["Ruled","Smooth","Ruled"]
        self.doc.recompute()
        self.assertEqual(obj.StatusMessage,"OK")
        with tempfile.TemporaryDirectory() as folder:
            path=os.path.join(folder,"Mixed.FCStd");name=obj.Name
            self.doc.saveAs(path);App.closeDocument(self.doc.Name)
            self.doc=App.openDocument(path);obj=self.doc.getObject(name)
            self.assertEqual(obj.SpanModes,["Ruled","Smooth","Ruled"])
            obj.Profiles[-1][0].Placement.Base=V(0,0,30)
            self.doc.recompute();self.assertEqual(obj.StatusMessage,"OK")


if __name__=="__main__":
    unittest.main(argv=["test_mixed_loft"],exit=False)

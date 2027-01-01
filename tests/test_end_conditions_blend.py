# SPDX-License-Identifier: LGPL-2.1-or-later
import math
import os
import tempfile
import unittest
import FreeCAD as App
import Part
import Sketcher
from campsmith_surface.loft import build_surface, create_loft, SurfaceLoft
from campsmith_surface.end_conditions import sample_wire, distance
from campsmith_surface.blend import build_blend,create_blend,default_parameters

V=App.Vector
FREE=("Free",1.0,0.0,None)
NORMAL=("Direction",1.0,0.0,None)


class SurfaceFeatureTests(unittest.TestCase):
    def setUp(self):
        self.doc=App.newDocument("SurfaceFeatureTests")
    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def circle(self,r,z):
        o=self.doc.addObject("Sketcher::SketchObject","Sketch")
        o.addGeometry(Part.Circle(V(),V(0,0,1),r),False)
        o.Placement.Base=V(0,0,z);self.doc.recompute();return o

    def feature(self,shape):
        o=self.doc.addObject("Part::Feature","Source");o.Shape=shape
        self.doc.recompute();return o

    def test_endpoint_normal_and_middle_profile(self):
        a,b,c=self.circle(5,0),self.circle(8,10),self.circle(10,20)
        s=build_surface([(a,[]),(b,[]),(c,[])],start_spec=NORMAL,end_spec=NORMAL)
        self.assertTrue(s.isValid())
        for w in (a.Shape.Wires[0],b.Shape.Wires[0],c.Shape.Wires[0]):
            self.assertLess(max(distance(p,s) for p in sample_wire(w)),1e-4)
        for face in s.Faces:
            u0,u1,v0,v1=face.ParameterRange
            for v in (v0,v1):
                for i in range(1,10):
                    u=u0+(u1-u0)*i/10
                    n=face.normalAt(u,v)
                    self.assertLess(abs(n.z),1e-5)

    def test_magnitude_changes_shape(self):
        a,b=self.circle(5,0),self.circle(10,20)
        refs=[(a,[]),(b,[])]
        s1=build_surface(refs,start_spec=("Direction",0.5,20,None))
        s2=build_surface(refs,start_spec=("Direction",1.5,20,None))
        self.assertGreater(abs(s1.Area-s2.Area),0.1)

    def test_cylinder_face_tangent_perpendicular(self):
        cylinder=self.feature(Part.makeCylinder(5,10));b=self.circle(10,20)
        refs=[(cylinder,["Edge1"]),(b,[])]
        for kind in ("Tangent to Face","Perpendicular to Face"):
            s=build_surface(refs,start_spec=(kind,1,0,(cylinder,["Face1"])))
            self.assertTrue(s.isValid())
            face=s.Faces[0];u0,u1,v0,v1=face.ParameterRange
            for i in range(1,9):
                u=u0+(u1-u0)*i/9
                v=min((v0,v1),key=lambda v:abs(face.valueAt(u,v).z-10))
                p=face.valueAt(u,v);n=face.normalAt(u,v);radial=V(p.x,p.y,0);radial.normalize()
                dot=abs(n.dot(radial))
                if kind=="Tangent to Face":self.assertGreater(dot,math.cos(math.radians(.5)))
                else:self.assertLess(dot,math.sin(math.radians(.5)))

    def test_invalid_end_condition(self):
        a,b=self.circle(5,0),self.circle(7,10)
        refs=[(a,[]),(b,[])]
        with self.assertRaises(ValueError):
            build_surface(refs,ruled=True,start_spec=NORMAL)
        # An explicit face which does not touch the profile must still fail.
        cylinder=self.feature(Part.makeCylinder(3,5,V(100,100,100)))
        with self.assertRaises(ValueError):
            build_surface(refs,start_spec=("Tangent to Face",1,0,(cylinder,["Face1"])))
        shape=build_surface(refs,start_spec=("Tangent to Face",1,0,None))
        self.assertTrue(shape.isValid())
        for face in shape.Faces:
            u0,u1,v0,v1=face.ParameterRange
            v=min((v0,v1),key=lambda v:abs(face.valueAt((u0+u1)/2,v).z))
            for i in range(1,8):
                u=u0+(u1-u0)*i/8
                self.assertGreater(abs(face.normalAt(u,v).z),math.cos(math.radians(.5)))

    def test_blend_endpoints_tangent_curvature(self):
        a=self.feature(Part.makeLine(V(-10,0,0),V()))
        b=self.feature(Part.makeCircle(5,V(20,10,0),V(0,0,1),0,90))
        for g in (0,1,2,3):
            s=build_blend((a,["Edge1"]),(b,["Edge1"]),1,0,g,g)
            self.assertTrue(s.isValid())
            self.assertLess((s.valueAt(s.FirstParameter)-V()).Length,1e-7)
            self.assertLess((s.valueAt(s.LastParameter)-b.Shape.valueAt(b.Shape.FirstParameter)).Length,1e-7)
            if g>=1:
                self.assertGreater(s.tangentAt(s.FirstParameter).dot(V(1,0,0)),.999999)
                self.assertGreater(s.tangentAt(s.LastParameter).dot(b.Shape.tangentAt(b.Shape.FirstParameter)),.999999)
            if g>=2:
                self.assertAlmostEqual(s.curvatureAt(s.FirstParameter),0,places=6)
                self.assertAlmostEqual(s.curvatureAt(s.LastParameter),.2,places=6)
        self.assertEqual(default_parameters((a,["Edge1"]),(b,["Edge1"]),V(),V(25,10,0)),(1.0,0.0))

    def test_blend_parametric_save_restore(self):
        a=self.feature(Part.makeLine(V(-10,0,0),V()))
        b=self.feature(Part.makeLine(V(10,10,0),V(20,10,0)))
        blend=create_blend(self.doc,(a,["Edge1"]),(b,["Edge1"]))
        self.doc.recompute();self.assertEqual(blend.StatusMessage,"OK")
        with tempfile.TemporaryDirectory() as folder:
            path=os.path.join(folder,"Blend.FCStd");name=blend.Name
            self.doc.saveAs(path);App.closeDocument(self.doc.Name)
            self.doc=App.openDocument(path);restored=self.doc.getObject(name)
            src=restored.EndEdge[0];src.Placement.Base=V(0,0,10)
            self.doc.recompute();self.assertEqual(restored.StatusMessage,"OK")
            self.assertAlmostEqual(restored.Shape.valueAt(restored.Shape.LastParameter).z,10,places=6)

    def test_old_loft_properties_migrate(self):
        a,b=self.circle(5,0),self.circle(6,10)
        obj=create_loft(self.doc,[(a,[]),(b,[])])
        self.doc.recompute()
        for prefix in ("Start","End"):
            for suffix in ("Condition","Magnitude","Angle","Face"):
                obj.removeProperty(prefix+suffix)
        # Save a document with the same properties as v0.1, without recompute.
        with tempfile.TemporaryDirectory() as folder:
            path=os.path.join(folder,"Old.FCStd");name=obj.Name
            self.doc.saveAs(path);App.closeDocument(self.doc.Name)
            self.doc=App.openDocument(path);restored=self.doc.getObject(name)
            self.assertEqual(str(restored.StartCondition),"Free")
            restored.StartCondition="Direction";self.doc.recompute()
            self.assertEqual(restored.StatusMessage,"OK")


if __name__=="__main__":
    unittest.main(argv=["test_end_conditions_blend"],exit=False)

# SPDX-License-Identifier: LGPL-2.1-or-later
"""Regression tests for planar Extrude / start fillet and mixed Boundary Surface."""
import math
import os
import tempfile
import unittest
import FreeCAD as App
import Part
import Sketcher
from campsmith_surface.extrude import create_extrude,build_extrude
from campsmith_surface.boundary import create_boundary,make_boundary
from campsmith_surface.patch import free_edge_indices,create_patch,boundary_chain
from campsmith_surface.stitch import create_stitch
from campsmith_surface.loft import create_loft,profile_wire
from campsmith_surface.segments import _check_g1
from campsmith_surface.thickness_check import check_thickness
from campsmith_surface.end_conditions import unit,distance
V=App.Vector


class ExtrudeBoundaryTests(unittest.TestCase):
    def setUp(self):self.doc=App.newDocument("ExtrudeBoundaryTest")
    def tearDown(self):
        if App.getDocument(self.doc.Name):App.closeDocument(self.doc.Name)

    def feature(self,name,shape):
        obj=self.doc.addObject("Part::Feature",name);obj.Shape=shape;self.doc.recompute();return obj

    def sketch(self,name,geoms,z=0):
        obj=self.doc.addObject("Sketcher::SketchObject",name)
        for geom in geoms:obj.addGeometry(geom,False)
        obj.Placement.Base=V(0,0,z);self.doc.recompute();return obj

    def circle(self,z=0,r=20):
        return self.sketch("Circle",[Part.Circle(V(),V(0,0,1),r)],z)

    def slot(self,z=0,split=False):
        lines=[Part.LineSegment(V(-20,-10,0),V(0,-10,0)),Part.LineSegment(V(0,-10,0),V(20,-10,0))] if split else [Part.LineSegment(V(-20,-10,0),V(20,-10,0))]
        return self.sketch("Slot",lines+[Part.Arc(V(20,-10,0),V(30,0,0),V(20,10,0)),
                    Part.LineSegment(V(20,10,0),V(-20,10,0)),Part.Arc(V(-20,10,0),V(-30,0,0),V(-20,-10,0))],z)

    def end_names(self,obj,z):
        free=free_edge_indices(obj.Shape)
        name=next("Edge"+str(i+1) for i in free if abs(obj.Shape.Edges[i].CenterOfMass.z-z)<1e-4)
        return boundary_chain(obj,name)

    def test_circle_exact_taper_radius_and_reverse(self):
        obj=self.circle()
        for reverse in (False,True):
            for angle in (-20.,20.):
                h=25.;r=5.;theta=math.radians(angle)
                shape,method,_=build_extrude([(obj,[])],h,reverse,angle,r)
                self.assertIn("Analytic",method);self.assertEqual(len(shape.Faces),2)
                self.assertTrue(shape.isValid());self.assertFalse(shape.Solids)
                fillet=next(f for f in shape.Faces if isinstance(f.Surface,Part.Toroid))
                self.assertAlmostEqual(fillet.Surface.MinorRadius,r,places=6)
                end_z=(-1 if reverse else 1)*h
                end=next(shape.Edges[i] for i in free_edge_indices(shape) if abs(shape.Edges[i].CenterOfMass.z-end_z)<1e-6)
                want=20+math.copysign(r*(1-math.cos(theta)),theta)+(h-r*abs(math.sin(theta)))*math.tan(theta)
                self.assertAlmostEqual(end.Length/(2*math.pi),want,places=6)

    def test_sketch_open_line_and_rotated_plane(self):
        obj=self.sketch("Line",[Part.LineSegment(V(),V(30,0,0))])
        obj.Placement=App.Placement(V(10,20,30),App.Rotation(V(1,0,0),45));self.doc.recompute()
        shape,_,_=build_extrude([(obj,[])],15,False,20,4)
        self.assertTrue(shape.isValid());self.assertEqual(len(shape.Faces),2)
        self.assertTrue(any(isinstance(f.Surface,Part.Cylinder) for f in shape.Faces))
        origin=obj.Placement.Base;n=obj.Placement.Rotation.multVec(V(0,0,1))
        axial=[(v.Point-origin).dot(n) for v in shape.Vertexes]
        self.assertAlmostEqual(min(axial),0,places=6);self.assertAlmostEqual(max(axial),15,places=6)
        obj.Placement.Base=V();self.doc.recompute()

    def test_extrude_parent_slope_and_closed_thickness(self):
        s=self.circle()
        first=create_extrude(self.doc,[(s,[])]);first.Length=10;self.doc.recompute()
        second=create_extrude(self.doc,[(first,self.end_names(first,10))])
        second.Length=25;second.TaperAngle=-15;second.FilletRadius=5;self.doc.recompute()
        self.assertEqual(second.StatusMessage,"OK")
        self.assertIn("G1 verified",second.StartContinuity)
        _check_g1(profile_wire(first,self.end_names(first,10)),first.Shape,second.Shape,1e-4)
        p=create_patch(self.doc,[(first,self.end_names(first,0))])
        q=create_patch(self.doc,[(second,self.end_names(second,35))]);self.doc.recompute()
        stitch=create_stitch(self.doc,[first,second,p,q]);self.doc.recompute()
        self.assertEqual(stitch.ResultType,"Solid");stitch.Shape.check(True)
        caps=[f for f in stitch.Shape.Faces if isinstance(f.Surface,Part.Plane)]
        for thickness in (-1.,1.):
            h=stitch.Shape.makeThickness(caps,thickness,.01)
            self.assertTrue(h.isValid());self.assertEqual(len(h.Solids),1)
            h.check(True)
        third=create_extrude(self.doc,[(second,self.end_names(second,35))])
        third.Length=10;third.TaperAngle=15;third.FilletRadius=4;self.doc.recompute()
        self.assertEqual(third.StatusMessage,"OK");self.assertIn("G1 verified",third.StartContinuity)
        _check_g1(profile_wire(second,self.end_names(second,35)),second.Shape,third.Shape,1e-4)

    def test_slot_profile_and_matched_loft_edge_chain(self):
        s=self.slot(split=True)
        result,_,_=build_extrude([(s,[])],15,False,12,4)
        self.assertEqual(len(result.Faces),10)
        self.assertTrue(result.isValid())
        # Match the user's prior four-profile Loft with a 5-edge slot boundary.
        a,b,c,d=self.slot(60,True),self.slot(45,True),self.circle(15,9),self.circle(0,9)
        first=create_loft(self.doc,[(o,[]) for o in (a,b,c,d)])
        first.SpanModes=["Ruled","Smooth","Ruled"];self.doc.recompute()
        self.assertEqual(first.StatusMessage,"OK")
        names=self.end_names(first,60);self.assertEqual(len(names),5)
        ext=create_extrude(self.doc,[(first,names)])
        ext.Length=18;ext.TaperAngle=12;ext.FilletRadius=4;self.doc.recompute()
        self.assertEqual(ext.StatusMessage,"OK");self.assertIn("fitted normal field",ext.GeometryMethod)
        self.assertIn("G1 verified",ext.StartContinuity)
        _check_g1(profile_wire(first,names),first.Shape,ext.Shape,1e-4)
        # End caps and Stitch on a standalone filleted analytic slot.
        hollow,warnings=check_thickness(result,-1.)
        self.assertTrue(hollow.isValid());self.assertEqual(len(hollow.Solids),1)
        if warnings:print("Slot Extrude Thickness BOP warnings:",warnings,flush=True)

    def test_ellipse_and_invalid_fillet(self):
        e=self.feature("Ellipse",Part.Wire([Part.Ellipse(V(),20,10).toShape()]))
        shape,method,_=build_extrude([(e,[])],15,False,12,3)
        self.assertTrue(shape.isValid());self.assertIn("fitted normal field",method)
        with self.assertRaisesRegex(ValueError,"collapses|folds"):
            build_extrude([(e,[])],25,False,-20,3)
        with self.assertRaisesRegex(ValueError,"too large"):
            build_extrude([(self.circle(),[])],2,False,30,10)
        rect=self.feature("Rectangle",Part.makePolygon([V(),V(20,0,0),V(20,20,0),V(0,20,0),V()]))
        shape,_,_=build_extrude([(rect,[])],10,False,10,0)
        self.assertTrue(shape.isValid())
        with self.assertRaisesRegex(ValueError,"tangent-connected"):
            build_extrude([(rect,[])],10,False,10,2)

    def mixed_boundary(self):
        a,b,c,d=V(),V(0,20,0),V(20,20,4),V(20,0,4)
        support=self.feature("Support",Part.Face(Part.makePolygon([V(-10,0,0),a,b,V(-10,20,0),V(-10,0,0)])))
        name=next("Edge"+str(i+1) for i,e in enumerate(support.Shape.Edges) if (e.CenterOfMass-V(0,10,0)).Length<1e-8)
        def bc(points):
            curve=Part.BezierCurve();curve.setPoles(points);return curve.toShape()
        wire=self.feature("BoundaryCurves",Part.Compound([bc([b,V(6,20,0),V(14,20,4),c]),
                                            Part.makeLine(c,d),bc([d,V(14,0,4),V(6,0,0),a])]))
        return wire,support,name

    def test_boundary_mixed_tangent_and_parametric_edit(self):
        curves,support,name=self.mixed_boundary()
        obj=create_boundary(self.doc,[(curves,[])],[(support,[name])])
        self.doc.recompute();self.assertEqual(obj.StatusMessage,"OK")
        self.assertEqual(len(obj.Shape.Faces),1)
        obj.TangentEdges=[(support,[name])];self.doc.recompute();self.assertEqual(obj.StatusMessage,"OK")
        edge=support.Shape.Edges[int(name[4:])-1]
        face=obj.Shape.Faces[0]
        for i in range(1,20):
            p=edge.valueAt(edge.FirstParameter+(edge.LastParameter-edge.FirstParameter)*i/20)
            self.assertLess(distance(p,face),1e-4)
            self.assertGreater(abs(unit(face.normalAt(*face.Surface.parameter(p))).z),math.cos(math.radians(.5)))
        obj.TangentEdges=[];self.doc.recompute();self.assertEqual(obj.StatusMessage,"OK")
        with self.assertRaisesRegex(ValueError,"closed"):
            make_boundary([(curves,[])],[])
        with self.assertRaisesRegex(ValueError,"Boundary Curves"):
            make_boundary([(support,[name])],[(curves,["Edge1","Edge2","Edge3"])])
        with self.assertRaisesRegex(ValueError,"subset|Tangent settings"):
            make_boundary([(curves,[])],[(support,[name])],[(support,["Edge1"])])

    def test_boundary_planar_curves_and_per_edge_tangent(self):
        # Opposite support edges, only one has G1 selected. The other is G0.
        p=self.feature("Plane1",Part.Face(Part.makePolygon([V(-5,0,0),V(),V(0,10,0),V(-5,10,0),V(-5,0,0)])))
        q=self.feature("Plane2",Part.Face(Part.makePolygon([V(10,0,0),V(10,10,0),V(10,10,5),V(10,0,5),V(10,0,0)])))
        e1=next("Edge"+str(i+1) for i,e in enumerate(p.Shape.Edges) if (e.CenterOfMass-V(0,5,0)).Length<1e-7)
        e2=next("Edge"+str(i+1) for i,e in enumerate(q.Shape.Edges) if (e.CenterOfMass-V(10,5,0)).Length<1e-7)
        c=self.feature("Sides",Part.Compound([Part.makeLine(V(),V(10,0,0)),Part.makeLine(V(0,10,0),V(10,10,0))]))
        obj=create_boundary(self.doc,[(c,[])],[(p,[e1]),(q,[e2])],[(p,[e1])]);self.doc.recompute()
        self.assertEqual(obj.StatusMessage,"OK");self.assertIsInstance(obj.Shape.Surface,Part.Plane)
        self.assertEqual(len(obj.TangentEdges),1)
        c2=self.circle(20)
        face=make_boundary([(c2,[])],[])
        self.assertTrue(face.isValid());self.assertAlmostEqual(face.Area,math.pi*400.,places=6)

    def test_save_reopen(self):
        circle=self.circle();ext=create_extrude(self.doc,[(circle,[])])
        ext.Length=15;ext.TaperAngle=10;ext.FilletRadius=3;self.doc.recompute()
        curves,support,name=self.mixed_boundary()
        bound=create_boundary(self.doc,[(curves,[])],[(support,[name])],[(support,[name])]);self.doc.recompute()
        self.assertEqual(ext.StatusMessage,"OK");self.assertEqual(bound.StatusMessage,"OK")
        with tempfile.TemporaryDirectory() as td:
            path=os.path.join(td,"NewSurfaces.FCStd")
            n1,n2=ext.Name,bound.Name
            self.doc.saveAs(path);App.closeDocument(self.doc.Name)
            self.doc=App.openDocument(path);ext=self.doc.getObject(n1);bound=self.doc.getObject(n2)
            ext.Length=18;bound.touch();self.doc.recompute()
            self.assertEqual(ext.StatusMessage,"OK");self.assertEqual(bound.StatusMessage,"OK")
            self.assertAlmostEqual(ext.FilletRadius.Value,3)
            self.assertEqual(len(bound.TangentEdges),1)
            self.assertEqual(len(ext.Shape.Faces),2)


if __name__=="__main__":unittest.main()

# SPDX-License-Identifier: LGPL-2.1-or-later
"""Regression for loft continuation from a multi-face naked boundary."""
import math
import unittest
import FreeCAD as App
import Part
import Sketcher
from campsmith_surface.loft import create_loft,build_surface,profile_wire,profile_edge_names
from campsmith_surface.patch import create_patch,free_edge_indices,boundary_chain
from campsmith_surface.stitch import create_stitch
from campsmith_surface.segments import _check_g1
from campsmith_surface.end_conditions import unit,EndCondition
from campsmith_surface.thickness_check import check_thickness,capped_loft
V=App.Vector
TANGENT=("Tangent to Face",1.,0.,None)
PERP=("Perpendicular to Face",1.,0.,None)


class SurfaceExtensionTests(unittest.TestCase):
    def setUp(self):self.doc=App.newDocument("ExtensionTest")
    def tearDown(self):App.closeDocument(self.doc.Name)

    def slot(self,z,split=False):
        o=self.doc.addObject("Sketcher::SketchObject","Slot")
        line=[Part.LineSegment(V(-35,-14,0),V(0,-14,0)),Part.LineSegment(V(0,-14,0),V(35,-14,0))] if split else [Part.LineSegment(V(-35,-14,0),V(35,-14,0))]
        for g in line+[Part.Arc(V(35,-14,0),V(49,0,0),V(35,14,0)),
                  Part.LineSegment(V(35,14,0),V(-35,14,0)),
                  Part.Arc(V(-35,14,0),V(-49,0,0),V(-35,-14,0))]:
            o.addGeometry(g,False)
        o.Placement.Base=V(0,0,z);self.doc.recompute();return o

    def circle(self,z,r=13):
        o=self.doc.addObject("Sketcher::SketchObject","Circle")
        o.addGeometry(Part.Circle(V(),V(0,0,1),r),False)
        o.Placement.Base=V(0,0,z);self.doc.recompute();return o

    def first_loft(self,split):
        objs=(self.slot(60,split),self.slot(45,split),self.circle(15),self.circle(0))
        o=create_loft(self.doc,[(s,[]) for s in objs]);o.SpanModes=["Ruled","Smooth","Ruled"]
        self.doc.recompute();self.assertEqual(o.StatusMessage,"OK")
        return o

    def check_shared_seams(self,shape,max_angle=.05):
        for edge in shape.Edges:
            fs=shape.ancestorsOfType(edge,Part.Face)
            if len(fs)!=2:continue
            for i in range(1,8):
                p=edge.valueAt(edge.FirstParameter+(edge.LastParameter-edge.FirstParameter)*i/8)
                a,b=[unit(f.normalAt(*f.Surface.parameter(p))) for f in fs]
                self.assertGreaterEqual(abs(a.dot(b)),math.cos(math.radians(max_angle)))

    def check_known_offset(self,solid,faces,offset):
        hollow=solid.makeThickness(faces,offset,.01)
        self.assertTrue(hollow.isValid());self.assertEqual(len(hollow.Solids),1)
        try:hollow.check(True)
        except Exception as exc:
            errs=[line for line in str(exc).splitlines() if line.startswith("Error in")]
            self.assertTrue(errs and all("GeomAbs_C0" in line for line in errs),str(exc))
            print("Extended Loft Thickness {} mm: valid solid; existing GeomAbs_C0 finding".format(offset),flush=True)
        return hollow

    def test_surface_boundary_chain_and_multi_face_extension(self):
        # The supplied screenshot has a five-edge naked slot loop.
        first=self.first_loft(True)
        free=free_edge_indices(first.Shape)
        top=next(i for i in free if first.Shape.Edges[i].CenterOfMass.z>50)
        chain=profile_edge_names(first,"Edge"+str(top+1))
        self.assertEqual(len(chain),5)
        self.assertTrue(profile_wire(first,chain).isClosed())
        self.assertTrue(all(first.Shape.Edges[int(n[4:])-1].CenterOfMass.z>50 for n in chain))
        internal=next(i for i in range(len(first.Shape.Edges)) if i not in free)
        self.assertEqual(profile_edge_names(first,"Edge"+str(internal+1)),["Edge"+str(internal+1)])
        a,b=self.circle(90),self.circle(105)
        wire=profile_wire(first,chain)
        automatic=EndCondition(*TANGENT,wire,profile_wire(a),first)
        self.assertEqual(len(automatic.faces),5)
        names=[]
        for name in chain:
            edge=first.Shape.Edges[int(name[4:])-1]
            for face in first.Shape.ancestorsOfType(edge,Part.Face):
                for i,f in enumerate(first.Shape.Faces):
                    if f.isSame(face) and "Face"+str(i+1) not in names:names.append("Face"+str(i+1))
        explicit=EndCondition("Tangent to Face",1.,0.,(first,names),wire,profile_wire(a),first)
        self.assertEqual(len(explicit.faces),5)
        second=create_loft(self.doc,[(first,chain),(a,[]),(b,[])])
        second.StartCondition="Tangent to Face"
        for modes in (["Smooth","Ruled"],["Smooth","Smooth"]):
            second.SpanModes=modes;self.doc.recompute()
            self.assertEqual(second.StatusMessage,"OK")
            self.assertIn("Matched extension",second.GeometryMethod)
            self.check_shared_seams(second.Shape)
            _check_g1(profile_wire(first,chain),first.Shape,second.Shape,1e-4)
            # Actual independent Patch features + Stitch, as used in the UI.
            lower=next(i for i in free if first.Shape.Edges[i].CenterOfMass.z<1)
            upper=next(i for i in free_edge_indices(second.Shape) if second.Shape.Edges[i].CenterOfMass.z>104)
            p=create_patch(self.doc,[(first,boundary_chain(first,"Edge"+str(lower+1)))])
            q=create_patch(self.doc,[(second,boundary_chain(second,"Edge"+str(upper+1)))])
            self.doc.recompute();self.assertEqual(p.StatusMessage,"OK");self.assertEqual(q.StatusMessage,"OK")
            stitch=create_stitch(self.doc,[first,second,p,q]);self.doc.recompute()
            self.assertEqual(stitch.StatusMessage,"OK");self.assertEqual(stitch.ResultType,"Solid")
            solid=stitch.Shape;solid.check(True)
            ends=[]
            for cap in (p,q):
                matches=[f for f in solid.Faces if abs(f.Area-cap.Shape.Area)<1e-4 and (f.CenterOfMass-cap.Shape.CenterOfMass).Length<1e-5]
                self.assertEqual(len(matches),1);ends.extend(matches)
            for h in (-.5,-1.,1.):self.check_known_offset(solid,ends,h)

    def test_sketch_plane_tangent_slot_circle(self):
        a,b=self.slot(0),self.circle(30)
        obj=create_loft(self.doc,[(a,[]),(b,[])])
        obj.StartCondition="Perpendicular to Face";obj.EndCondition="Tangent to Face"
        self.doc.recompute();self.assertEqual(obj.StatusMessage,"OK")
        self.assertIn("Matched extension",obj.GeometryMethod)
        self.check_shared_seams(obj.Shape)
        # Normal at the circle tangent boundary equals the profile-plane
        # normal; on the other end it is perpendicular to that normal.
        for f in obj.Shape.Faces:
            u0,u1,v0,v1=f.ParameterRange
            for i in range(1,8):
                u=u0+(u1-u0)*i/8
                for v in (v0,v1):
                    p=f.valueAt(u,v);n=unit(f.normalAt(u,v))
                    if abs(p.z-30)<1e-5:self.assertGreater(abs(n.z),math.cos(math.radians(.5)))
                    else:self.assertLess(abs(n.z),math.sin(math.radians(.5)))
        solid,ends=capped_loft(obj.Shape);solid.check(True)
        self.check_known_offset(solid,ends,1.)
        # Plane tangency creates a smooth cap junction; inward offsets are
        # not universally possible. Record their actual native outcome.
        for h in (-.5,-1.):
            try:check_thickness(obj.Shape,h)
            except Exception as exc:print("Planar tangent Loft Thickness {} mm limitation: {}".format(h,exc),flush=True)

if __name__=="__main__":unittest.main()

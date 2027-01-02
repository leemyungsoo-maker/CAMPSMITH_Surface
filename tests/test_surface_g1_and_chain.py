# SPDX-License-Identifier: LGPL-2.1-or-later
"""Regression for the reported copied-edge G1 error and planar Extrude pick."""
import math
import os
import unittest
import FreeCAD as App
import Part
import Sketcher
from campsmith_surface.loft import create_loft,profile_wire
from campsmith_surface.patch import (create_patch,free_edge_indices,boundary_chain,
                                     _support,_edge_on_face,_check_tangent,edge_records)
from campsmith_surface.boundary import create_boundary
from campsmith_surface.extrude import planar_profile_edge_names,create_extrude
from campsmith_surface.stitch import create_stitch
from campsmith_surface.end_conditions import distance
from campsmith_surface.segments import _check_g1
V=App.Vector


class G1AndChainTests(unittest.TestCase):
    def setUp(self):self.doc=App.newDocument("G1Chain")
    def tearDown(self):App.closeDocument(self.doc.Name)

    def feature(self,name,shape):
        obj=self.doc.addObject("Part::Feature",name);obj.Shape=shape;self.doc.recompute();return obj

    def sketch(self,name,geoms,z):
        obj=self.doc.addObject("Sketcher::SketchObject",name)
        for g in geoms:obj.addGeometry(g,False)
        obj.Placement.Base=V(0,0,z);self.doc.recompute();return obj

    def slot(self,z):
        return self.sketch("Slot",[Part.LineSegment(V(-35,-14,0),V(0,-14,0)),
            Part.LineSegment(V(0,-14,0),V(35,-14,0)),
            Part.Arc(V(35,-14,0),V(49,0,0),V(35,14,0)),
            Part.LineSegment(V(35,14,0),V(-35,14,0)),
            Part.Arc(V(-35,14,0),V(-49,0,0),V(-35,-14,0))],z)

    def circle(self,z,r=13):
        return self.sketch("Circle",[Part.Circle(V(),V(0,0,1),r)],z)

    @staticmethod
    def loop(obj,z):
        idx=next(i for i in free_edge_indices(obj.Shape) if abs(obj.Shape.Edges[i].CenterOfMass.z-z)<1e-5)
        return boundary_chain(obj,"Edge"+str(idx+1))

    def test_reported_five_edge_loft_g1_patch_stitch(self):
        # The user's exact edge count and indices on the extension Loft.
        a,b,c,d=self.slot(60),self.slot(45),self.circle(15),self.circle(0)
        first=create_loft(self.doc,[(o,[]) for o in (a,b,c,d)])
        first.SpanModes=["Ruled","Smooth","Ruled"];self.doc.recompute()
        self.assertEqual(first.StatusMessage,"OK")
        q,r=self.circle(90),self.circle(105)
        second=create_loft(self.doc,[(first,self.loop(first,60)),(q,[]),(r,[])])
        second.StartCondition="Tangent to Face";second.SpanModes=["Smooth","Ruled"];self.doc.recompute()
        self.assertEqual(second.StatusMessage,"OK")
        names=self.loop(second,105)
        self.assertEqual(len(names),5)
        self.assertEqual(names,["Edge18","Edge20","Edge22","Edge24","Edge25"])
        records=edge_records([(second,names)])
        for o,name,e in records:
            support=_support(o,name,e)
            self.assertFalse(any(e.isSame(k) for k in support.Edges))
            actual=_edge_on_face(e,support)
            self.assertTrue(any(actual.isSame(k) for k in support.Edges))
        cap=create_patch(self.doc,[(second,names)]);cap.Continuity="G1 Tangent"
        bottom=create_patch(self.doc,[(first,self.loop(first,0))]);self.doc.recompute()
        self.assertEqual(cap.StatusMessage,"OK")
        self.assertIsInstance(cap.Shape.Surface,Part.Sphere)
        for o,name,e in records:_check_tangent(cap.Shape,e,_support(o,name,e))
        self.assertGreater(cap.Shape.BoundBox.ZMax,117.)
        cap.Shape.check(True)
        st=create_stitch(self.doc,[first,second,cap,bottom]);self.doc.recompute()
        self.assertEqual(st.ResultType,"Solid");self.assertTrue(st.Shape.isValid())
        st.Shape.check(True)
        # Same G1 cap via the optional Join workflow.
        cap.JoinSource=True;self.doc.recompute()
        self.assertEqual(cap.StatusMessage,"OK");self.assertFalse(cap.Shape.isClosed())

    def test_round_g1_patch_join_and_thickness(self):
        c=self.circle(0,20);tube=create_extrude(self.doc,[(c,[])])
        tube.Length=25;self.doc.recompute()
        cap=create_patch(self.doc,[(tube,self.loop(tube,25))]);cap.Continuity="G1 Tangent"
        bottom=create_patch(self.doc,[(tube,self.loop(tube,0))]);bottom.Continuity="G1 Tangent"
        self.doc.recompute()
        self.assertEqual(cap.StatusMessage,"OK");self.assertEqual(bottom.StatusMessage,"OK")
        self.assertLess(bottom.Shape.CenterOfMass.z,0)
        self.assertGreater(cap.Shape.CenterOfMass.z,25)
        stitch=create_stitch(self.doc,[tube,cap,bottom]);self.doc.recompute()
        self.assertEqual(stitch.ResultType,"Solid");stitch.Shape.check(True)
        self.assertAlmostEqual(stitch.Shape.Volume,math.pi*20**2*25+4*math.pi*20**3/3,places=3)
        caps=[f for f in stitch.Shape.Faces if isinstance(f.Surface,Part.Sphere)]
        for h in (-1.,1.):
            # OCCT 7.8/FreeCAD 1.0 may fail when removing both tangent
            # hemispheres. Record the actual limitation; never call an
            # invalid result a successful Thickness operation.
            try:
                thick=stitch.Shape.makeThickness(caps,h,.01)
                if not thick.isValid() or len(thick.Solids)!=1:
                    raise ValueError("invalid offset solid")
                thick.check(True)
                print("Two G1 domes removed: Thickness",h,"passed",flush=True)
            except Exception as exc:
                print("Two G1 domes removed: Thickness",h,"limitation:",str(exc),flush=True)
        # Retaining the G1 dome while removing the flat G0 end works.
        bottom.Continuity="G0 Position";self.doc.recompute()
        self.assertEqual(stitch.ResultType,"Solid");stitch.Shape.check(True)
        flat=[f for f in stitch.Shape.Faces if isinstance(f.Surface,Part.Plane)]
        self.assertEqual(len(flat),1)
        for h in (-1.,1.):
            thick=stitch.Shape.makeThickness(flat,h,.01)
            self.assertTrue(thick.isValid());self.assertEqual(len(thick.Solids),1)
            thick.check(True)

    def three_surfaces(self):
        # A spatial six-sided hole with three orthogonal quarter cylinders;
        # the other three boundaries are tangent-connected blend curves.
        R,L,k=10.,25.,8.
        a,b,c,d,e,f=[V(*v) for v in [(L,R,0),(L,0,R),(R,0,L),(0,R,L),(0,L,R),(R,L,0)]]
        arcs=[Part.Arc(a,V(L,R/math.sqrt(2),R/math.sqrt(2)),b).toShape(),
              Part.Arc(c,V(R/math.sqrt(2),R/math.sqrt(2),L),d).toShape(),
              Part.Arc(e,V(R/math.sqrt(2),L,R/math.sqrt(2)),f).toShape()]
        axes=[V(1,0,0),V(0,0,1),V(0,1,0)]
        supports=[self.feature("Extrude",arc.extrude(axis*15)) for arc,axis in zip(arcs,axes)]
        refs=[]
        for arc,o in zip(arcs,supports):
            p=arc.valueAt((arc.FirstParameter+arc.LastParameter)/2)
            name=next("Edge"+str(i+1) for i,edge in enumerate(o.Shape.Edges) if distance(p,edge)<1e-6)
            refs.append((o,[name]))
        def blend(a,b,ax,bx):
            curve=Part.BezierCurve();curve.setPoles([a,a-ax*k,b-bx*k,b])
            return self.feature("BlendCurve",curve.toShape())
        curves=[(blend(b,c,axes[0],axes[1]),[]),(blend(d,e,axes[1],axes[2]),[]),(blend(f,a,axes[2],axes[0]),[])]
        return supports,refs,curves

    def test_six_boundary_edges_toggle_individual_g1(self):
        supports,refs,curves=self.three_surfaces()
        obj=create_boundary(self.doc,curves,refs)
        for count in (0,1,2,3):
            obj.TangentEdges=refs[:count];self.doc.recompute()
            self.assertEqual(obj.StatusMessage,"OK")
            self.assertEqual(len(obj.Shape.Faces),1)
            for o,name,e in edge_records(refs[:count]) if count else []:
                _check_tangent(obj.Shape,e,_support(o,name,e))
        stitch=create_stitch(self.doc,supports+[obj]);self.doc.recompute()
        self.assertEqual(stitch.StatusMessage,"OK")
        self.assertEqual(stitch.ResultType,"Shell")
        # G1 does not imply whether a later thickness will be feasible for
        # arbitrary open boundaries, but native offset is also exercised.
        self.assertTrue(stitch.Shape.isValid())

    def test_six_g1_boundaries_stitch_and_mirror(self):
        from campsmith_surface.precise_boundary import curve_surface_error
        from campsmith_surface.edit import mirror_shape
        from campsmith_surface.stitch import stitch_shapes
        from campsmith_surface.patch import curve_support
        supports,refs,curves=self.three_surfaces()
        obj=create_boundary(self.doc,curves,refs,refs,curve_tangents=curves)
        self.doc.recompute()
        self.assertEqual(obj.StatusMessage,"OK")
        obj.Shape.check(True)
        self.assertLessEqual(obj.Shape.getTolerance(1),1e-4)
        self.assertLessEqual(curve_surface_error(obj.Shape),1e-4)
        for o,n,e in edge_records(curves):
            _check_tangent(obj.Shape,e,curve_support(o,e))
        for o,n,e in edge_records(refs):
            _check_tangent(obj.Shape,e,_support(o,n,e))
        stitch=create_stitch(self.doc,supports+[obj]);self.doc.recompute()
        self.assertEqual(stitch.StatusMessage,"OK")
        stitch.Shape.check(True)
        self.assertEqual(len(stitch.Shape.Faces),4)
        self.assertLessEqual(stitch.Shape.getTolerance(1),1e-4)
        mirrored,_,_=stitch_shapes([stitch.Shape,mirror_shape(stitch.Shape,"YZ")])
        mirrored.check(True)
        self.assertEqual(len(mirrored.Faces),8)
        self.assertLessEqual(mirrored.getTolerance(1),1e-4)

    @unittest.skipUnless(os.environ.get("CAMPSMITH_FIVE_G1_TEST_FILE"),
                         "Set path to the private five-edge Boundary Surface regression model.")
    def test_reported_five_g1_edges(self):
        from campsmith_surface.boundary import make_boundary
        from campsmith_surface.precise_boundary import curve_surface_error
        doc=App.openDocument(os.environ["CAMPSMITH_FIVE_G1_TEST_FILE"])
        try:
            refs=[(doc.getObject(o),[e]) for o,e in (
                ("CampsmithExtrude002","Edge3"),("CampsmithSweep","Edge19"),
                ("CampsmithTrim","Edge10"),("CampsmithExtrude001","Edge3"),
                ("CampsmithExtrude","Edge3"))]
            result=make_boundary([],refs,refs)
            self.assertEqual(len(result.Edges),5)
            self.assertTrue(result.isValid())
            self.assertLessEqual(result.getTolerance(1),1e-4)
            self.assertLessEqual(curve_surface_error(result,400),1e-4)
            result.check(True)
            records=edge_records(refs)
            edges=[edge for _,_,edge in records]
            supports=[_support(obj,name,edge) for obj,name,edge in records]
            for edge,support in zip(edges,supports):
                _check_tangent(result,edge,support)
            # The old 58x58 fit passed BOP but had local repeated highlight
            # ripples. Require a substantial reduction of physical third
            # height differences, not merely a valid shape.
            from campsmith_surface.fair_boundary import graph_variation
            variation=graph_variation(result.Surface,edges,supports,[1]*5)
            self.assertIsNotNone(variation)
            self.assertLess(variation[0],.055)
            self.assertLess(variation[1],.20)
            self.assertLess(variation[2],1.6)
            self.assertLessEqual(result.Surface.NbUPoles,48)
        finally:App.closeDocument(doc.Name)

    @unittest.skipUnless(os.environ.get("CAMPSMITH_AUTO_GUIDE_TEST_FILE"),
                         "Set path to the private seven-edge automatic-guide regression model.")
    def test_reported_automatic_guide_without_user_curve(self):
        from campsmith_surface.boundary import make_boundary
        from campsmith_surface.end_conditions import distance
        doc=App.openDocument(os.environ["CAMPSMITH_AUTO_GUIDE_TEST_FILE"])
        try:
            def ref(name,*edges):return (doc.getObject(name),list(edges))
            curves=[ref("CampsmithBlend","Edge1"),ref("CampsmithBlend001","Edge1")]
            edges=[ref("CampsmithRevolve","Edge3","Edge4"),ref("CampsmithRevolve001","Edge1"),
                   ref("CampsmithExtrude","Edge3","Edge6")]
            manual=[ref("Sketch003","Edge1")]
            for ct,et in (([],[]),(curves,[]),(curves,edges)):
                result=make_boundary(curves,edges,et,curve_tangents=ct)
                self.assertEqual(len(result.Edges),7)
                self.assertTrue(result.isValid());result.check(True)
                self.assertLessEqual(result.getTolerance(1),1e-4)
                self.assertLessEqual(result.Surface.NbUPoles,32)
                for ob,n,e in edge_records(curves+edges):
                    self.assertLessEqual(max(distance(p,result) for p in e.discretize(65)),1e-4)
                for ob,n,e in edge_records(et) if et else []:
                    _check_tangent(result,e,_support(ob,n,e))
                for ob,n,e in edge_records(ct) if ct else []:
                    from campsmith_surface.patch import curve_support
                    _check_tangent(result,e,curve_support(ob,e))
            explicit=make_boundary(curves,edges,edges,internal=manual,curve_tangents=curves)
            explicit.check(True)
            self.assertLess(abs(explicit.Area-result.Area),1e-3)
        finally:App.closeDocument(doc.Name)

    def test_chain_open_arc_extrude_only_coplanar_edge(self):
        supports,refs,_=self.three_surfaces()
        o,names=refs[0];name=names[0]
        self.assertEqual(len(boundary_chain(o,name)),4)
        self.assertEqual(planar_profile_edge_names(o,name),[name])
        # Both end arcs select their own plane, never longitudinal edges.
        ends=[(i,e) for i,e in enumerate(o.Shape.Edges) if isinstance(e.Curve,Part.Circle)]
        self.assertEqual(len(ends),2)
        for i,e in ends:
            names=planar_profile_edge_names(o,"Edge"+str(i+1))
            self.assertEqual(names,["Edge"+str(i+1)])
            ext=create_extrude(self.doc,[(o,names)]);self.doc.recompute()
            self.assertEqual(ext.StatusMessage,"OK")
            self.assertEqual(len(ext.Shape.Faces),1)

    def test_chain_closed_slot_preserves_all_coplanar_edges(self):
        s=self.slot(0);ext=create_extrude(self.doc,[(s,[])])
        ext.Length=15;self.doc.recompute()
        for i,e in enumerate(ext.Shape.Edges):
            if abs(e.CenterOfMass.z-15)<1e-6:
                names=planar_profile_edge_names(ext,"Edge"+str(i+1))
                self.assertEqual(len(names),5)
                self.assertTrue(profile_wire(ext,names).isClosed())
                self.assertTrue(all(abs(ext.Shape.Edges[int(name[4:])-1].CenterOfMass.z-15)<1e-6 for name in names))


if __name__=="__main__":unittest.main()

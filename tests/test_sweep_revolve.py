# SPDX-License-Identifier: LGPL-2.1-or-later
import math,os,tempfile,unittest
import FreeCAD as A,Part,Sketcher
from campsmith_surface.sweep_revolve import create_sweep,create_revolve,make_sweep,make_revolve
from campsmith_surface.edit import create_mirror
from campsmith_surface.thickness_check import check_thickness
V=A.Vector

class MotionTests(unittest.TestCase):
    def setUp(self):self.doc=A.newDocument("Motion")
    def tearDown(self):A.closeDocument(self.doc.Name)
    def feature(self,name,shape):
        o=self.doc.addObject("Part::Feature",name);o.Shape=shape;return o
    def test_sweep_circular_and_thickness(self):
        profile=self.feature("Circle",Part.makeCircle(5))
        path=self.feature("Path",Part.makeLine(V(),V(0,0,20)))
        o=create_sweep(self.doc,[(profile,[])],[(path,[])]);self.doc.recompute()
        self.assertEqual(o.StatusMessage,"OK");self.assertFalse(o.Shape.Solids)
        self.assertAlmostEqual(o.Shape.Area,2*math.pi*5*20,places=5)
        for t in (-1.,1.):
            h,w=check_thickness(o.Shape,t);self.assertTrue(h.isValid());self.assertFalse(w)
    def test_curved_sweep_and_open_profile(self):
        profile=self.feature("Circle",Part.makeCircle(3))
        path=self.feature("Arc",Part.Arc(V(),V(0,5.857864376,14.142135624),V(0,20,20)).toShape())
        s=make_sweep([(profile,[])],[(path,[])]);self.assertTrue(s.isValid());self.assertFalse(s.Solids)
        line=self.feature("Line",Part.makeLine(V(-2,0,0),V(2,0,0)))
        path2=self.feature("Path",Part.makeLine(V(),V(0,0,20)))
        s=make_sweep([(line,[])],[(path2,[])]);self.assertTrue(s.isValid());self.assertAlmostEqual(s.Area,80,places=5)
    def test_offset_open_profiles(self):
        straight=self.feature("StraightPath",Part.makeLine(V(),V(0,0,20)))
        bend=self.feature("CurvedPath",Part.Arc(V(),V(0,5.857864376,14.142135624),V(0,20,20)).toShape())
        sketch=self.doc.addObject("Sketcher::SketchObject","OffsetSketch")
        sketch.addGeometry(Part.LineSegment(V(2,4,0),V(6,4,0)),False)
        standalone=self.feature("OffsetEdge",Part.makeLine(V(2,4,0),V(6,4,0)))
        arc=self.feature("OpenArc",Part.Arc(V(2,3,0),V(4,5,0),V(6,3,0)).toShape())
        spline=Part.BSplineCurve();spline.interpolate([V(2,3,0),V(3,4,0),V(5,5,0),V(6,4,0)])
        spline_obj=self.feature("OpenSpline",spline.toShape())
        poly=self.feature("OpenU",Part.makePolygon([V(2,4,0),V(2,3,0),V(6,3,0),V(6,4,0)]))
        self.doc.recompute()
        for p in (sketch,standalone,arc,spline_obj,poly):
            for path in (straight,bend):
                for names in ([],["Edge1"]) if len(p.Shape.Edges)==1 else ([],):
                    shape=make_sweep([(p,names)],[(path,[])])
                    self.assertTrue(shape.isValid(),p.Name);self.assertFalse(shape.Solids)
                    for e in p.Shape.Edges:
                        self.assertLess(max(Part.Vertex(pt).distToShape(shape)[0] for pt in e.discretize(21)),1e-4)
                    if path==straight:self.assertAlmostEqual(shape.Area,p.Shape.Length*20,places=4)
        # The new inference must not accept a section at the wrong station.
        bad=self.feature("WrongStart",Part.makeLine(V(2,4,5),V(6,4,5)))
        with self.assertRaisesRegex(ValueError,"path start|start plane"):
            make_sweep([(bad,[])],[(straight,[])])
        sketch.Placement.Base=V(0,0,5);self.doc.recompute()
        with self.assertRaisesRegex(ValueError,"start plane"):
            make_sweep([(sketch,[])],[(straight,[])])

    def test_open_path_auto_direction_at_either_endpoint(self):
        # Multi-edge path, like the reported open sketch with rounded corners.
        arc=Part.Arc(V(0,0,10),V(0,5.857864376,24.142135624),V(0,20,30)).toShape()
        wire=Part.Wire([Part.makeLine(V(),V(0,0,10)),arc,
                        Part.makeLine(V(0,20,30),V(0,35,30))])
        path=self.feature("OpenPath",wire)
        original=path.Shape.copy()
        for endpoint in (V(),V(0,35,30)):
            normal=V(0,0,1) if endpoint.z==0 else V(0,1,0)
            placement=A.Placement(endpoint,A.Rotation(V(0,0,1),normal))
            arc_profile=self.feature("OpenArc",Part.Arc(
                placement.multVec(V(0,0,0)),placement.multVec(V(2,1,0)),
                placement.multVec(V(3,3,0))).toShape())
            offset=self.feature("OffsetLine",Part.makeLine(
                placement.multVec(V(2,4,0)),placement.multVec(V(6,4,0))))
            sketch=self.doc.addObject("Sketcher::SketchObject","OffsetSketch")
            sketch.addGeometry(Part.LineSegment(V(2,4,0),V(6,4,0)),False)
            sketch.Placement=placement
            circle=self.feature("Circle",Part.makeCircle(2,endpoint,normal))
            self.doc.recompute()
            for p in (arc_profile,offset,sketch,circle):
                o=create_sweep(self.doc,[(p,[])],[(path,[])])
                for reverse in (False,True):
                    o.ReversePath=reverse;o.touch();self.doc.recompute()
                    self.assertEqual(o.StatusMessage,"OK",(endpoint,p.Name,reverse))
                    self.assertTrue(o.Shape.isValid());self.assertFalse(o.Shape.Solids)
                    self.assertLess(max(Part.Vertex(pt).distToShape(o.Shape)[0]
                                        for pt in p.Shape.Edges[0].discretize(21)),1e-4)
                    self.assertAlmostEqual(path.Shape.Length,original.Length,places=7)
                    self.assertLess((path.Shape.OrderedVertexes[0].Point-original.OrderedVertexes[0].Point).Length,1e-7)
                self.doc.removeObject(o.Name)

    def test_variable_offset_open_sections(self):
        straight=self.feature("Straight",Part.makeLine(V(),V(0,0,20)))
        curve=Part.Arc(V(),V(0,5.857864376,14.142135624),V(0,20,20)).toShape()
        bend=self.feature("Bend",curve)
        for path in (straight,bend):
            for use_sketch in (False,True):
                refs=[]
                spine=path.Shape.Edges[0];a,b=spine.FirstParameter,spine.LastParameter
                for fraction,width in ((0,2),(.5,4),(1,3)):
                    t=a+(b-a)*fraction
                    plane=A.Placement(spine.valueAt(t),A.Rotation(V(0,0,1),spine.tangentAt(t)))
                    if use_sketch:
                        obj=self.doc.addObject("Sketcher::SketchObject","OpenSection")
                        obj.addGeometry(Part.LineSegment(V(2,0,0),V(2+width,0,0)),False)
                        obj.Placement=plane
                    else:
                        obj=self.feature("OpenSection",Part.makeLine(plane.multVec(V(2,0,0)),plane.multVec(V(2+width,0,0))))
                    refs.append((obj,[]))
                self.doc.recompute()
                o=create_sweep(self.doc,refs,[(path,[])])
                for reverse in (False,True):
                    o.ReversePath=reverse;self.doc.recompute()
                    self.assertEqual(o.StatusMessage,"OK",str((path.Name,use_sketch,reverse)))
                    self.assertTrue(o.Shape.isValid());self.assertFalse(o.Shape.Solids)
                    for obj,_ in refs:
                        for pt in obj.Shape.Edges[0].discretize(21):
                            self.assertLess(Part.Vertex(pt).distToShape(o.Shape)[0],1e-4)
    def test_closed_rounded_path_relocates_to_open_profile(self):
        # Rounded rectangle; sketch starts along the bottom edge while
        # the two-arc profile is placed midway along the right edge.
        k=3/math.sqrt(2)
        pts=[V(-17,-10,0),V(17,-10,0),V(20,-7,0),V(20,7,0),V(17,10,0),V(-17,10,0),V(-20,7,0),V(-20,-7,0)]
        mids=[V(17+k,-7-k,0),V(17+k,7+k,0),V(-17-k,7+k,0),V(-17-k,-7-k,0)]
        path=self.doc.addObject("Sketcher::SketchObject","RoundedPath")
        for i in range(4):
            path.addGeometry(Part.LineSegment(pts[2*i],pts[2*i+1]),False)
            path.addGeometry(Part.Arc(pts[2*i+1],mids[i],pts[(2*i+2)%8]),False)
        profile=self.doc.addObject("Sketcher::SketchObject","OpenProfile")
        profile.addGeometry(Part.Arc(V(0,0,0),V(2,.5,0),V(3,2,0)),False)
        profile.addGeometry(Part.Arc(V(3,2,0),V(4,3.5,0),V(6,4,0)),False)
        profile.Placement=A.Placement(V(20,0,0),A.Rotation(V(1,0,0),90))
        self.doc.recompute()
        original=path.Shape.copy()
        o=create_sweep(self.doc,[(profile,["Edge1","Edge2"])],[(path,["Edge"+str(i) for i in (3,1,2,4,5,6,7,8)])])
        for rev in (False,True):
            o.ReversePath=rev;self.doc.recompute()
            self.assertEqual(o.StatusMessage,"OK")
            self.assertTrue(o.Shape.isValid());self.assertFalse(o.Shape.Solids)
            o.Shape.check(True)
            self.assertEqual(len(path.Shape.Edges),8)
            self.assertAlmostEqual(path.Shape.Length,original.Length,places=7)
            for e in profile.Shape.Edges:
                self.assertLess(max(Part.Vertex(p).distToShape(o.Shape)[0] for p in e.discretize(31)),1e-4)
            from campsmith_surface.patch import free_edge_indices
            groups=Part.sortEdges([o.Shape.Edges[i] for i in free_edge_indices(o.Shape)])
            self.assertEqual(len(groups),2)
            self.assertTrue(all(Part.Wire(g).isClosed() for g in groups))

    def test_closed_circle_seam_relocation(self):
        path=self.feature("CircularPath",Part.makeCircle(20))
        profile=self.feature("OpenArc",Part.Arc(V(0,20,0),V(0,22,1),V(0,23,3)).toShape())
        o=create_sweep(self.doc,[(profile,[])],[(path,[])])
        for rev in (False,True):
            o.ReversePath=rev;self.doc.recompute()
            self.assertEqual(o.StatusMessage,"OK");self.assertTrue(o.Shape.isValid())
            self.assertFalse(o.Shape.Solids);self.assertEqual(len(path.Shape.Edges),1)
            self.assertLess(max(Part.Vertex(p).distToShape(o.Shape)[0] for p in profile.Shape.Edges[0].discretize(31)),1e-4)

    def test_parallel_guide_reverse_and_reload(self):
        p=self.feature("Profile",Part.makeCircle(5))
        l=self.feature("Path",Part.makeLine(V(),V(0,0,20)))
        g=self.feature("Guide",Part.makeLine(V(5,0,0),V(5,0,20)))
        o=create_sweep(self.doc,[(p,[])],[(l,[])],[(g,[])])
        o.GuideMode="Contact on border";self.doc.recompute()
        self.assertEqual(o.StatusMessage,"OK");self.assertAlmostEqual(o.Shape.Area,200*math.pi,places=5)
        p.Placement.Base=V(0,0,20);self.doc.recompute()
        self.assertEqual(o.StatusMessage,"OK");self.assertAlmostEqual(o.Shape.Area,200*math.pi,places=5)
        o.ReversePath=True;self.doc.recompute()
        self.assertEqual(o.StatusMessage,"OK")
        with tempfile.TemporaryDirectory() as tmp:
            path=os.path.join(tmp,"motion.FCStd");self.doc.saveAs(path);name=o.Name
            A.closeDocument(self.doc.Name);self.doc=A.openDocument(path)
            o=self.doc.getObject(name);o.touch();self.doc.recompute()
            self.assertEqual(o.StatusMessage,"OK");self.assertTrue(o.Shape.isValid())
    def test_variable_sections_straight_reverse_and_reload(self):
        profiles=[self.feature("Section",Part.makeCircle(r,V(0,0,z))) for z,r in ((0,5),(10,8),(20,3))]
        path=self.feature("Path",Part.makeLine(V(),V(0,0,20)))
        refs=[(p,[]) for p in reversed(profiles)]  # native station order, not pick order
        o=create_sweep(self.doc,refs,[(path,[])]);self.doc.recompute()
        self.assertEqual(o.StatusMessage,"OK");self.assertTrue(o.Shape.isValid());self.assertFalse(o.Shape.Solids)
        def verify():
            for p in profiles:
                for pt in p.Shape.Edges[0].discretize(31):
                    self.assertLess(Part.Vertex(pt).distToShape(o.Shape)[0],1e-4)
        verify()
        o.ReversePath=True;self.doc.recompute();self.assertEqual(o.StatusMessage,"OK");verify()
        with tempfile.TemporaryDirectory() as tmp:
            file=os.path.join(tmp,"VariableSweep.FCStd");name=o.Name;names=[p.Name for p in profiles]
            self.doc.saveAs(file);A.closeDocument(self.doc.Name);self.doc=A.openDocument(file)
            profiles=[self.doc.getObject(n) for n in names];o=self.doc.getObject(name);o.touch();self.doc.recompute()
            self.assertEqual(o.StatusMessage,"OK");self.assertEqual(len(o.Profile),3);verify()
            profiles[1].Shape=Part.makeCircle(6,V(0,0,10));self.doc.recompute()
            self.assertEqual(o.StatusMessage,"OK");verify()

    def test_variable_sections_curved_path(self):
        curve=Part.Arc(V(),V(0,5.857864376,14.142135624),V(0,20,20)).toShape()
        path=self.feature("ArcPath",curve)
        refs=[]
        for t,r in zip((curve.FirstParameter,(curve.FirstParameter+curve.LastParameter)/2,curve.LastParameter),(2,4,3)):
            refs.append((self.feature("Section",Part.makeCircle(r,curve.valueAt(t),curve.tangentAt(t))),[]))
        shape=make_sweep(refs,[(path,[])])
        self.assertTrue(shape.isValid());self.assertFalse(shape.Solids)
        for obj,_ in refs:
            self.assertLess(max(Part.Vertex(p).distToShape(shape)[0] for p in obj.Shape.Edges[0].discretize(31)),1e-4)

    def test_variable_open_sections_guide_and_invalid_stations(self):
        path=self.feature("Path",Part.makeLine(V(),V(0,0,20)))
        guide=self.feature("Guide",Part.makeLine(V(-2,0,0),V(-2,0,20)))
        refs=[(self.feature("Open",Part.makeLine(V(-2,0,z),V(r,0,z))),[]) for z,r in ((0,2),(10,3),(20,5))]
        shape=make_sweep(refs,[(path,[])],guide=[(guide,[])],guide_mode="Contact on border")
        self.assertTrue(shape.isValid())
        for e in [o.Shape.Edges[0] for o,_ in refs]+guide.Shape.Edges:
            self.assertLess(max(Part.Vertex(p).distToShape(shape)[0] for p in e.discretize(31)),1e-4)
        duplicate=self.feature("SameStation",Part.makeLine(V(-4,0,10),V(4,0,10)))
        with self.assertRaisesRegex(ValueError,"different path stations"):make_sweep(refs+[(duplicate,[])],[(path,[])])
        # The opposite endpoint is valid too; two interior stations are not.
        auto=make_sweep(refs[1:],[(path,[])],guide=[(guide,[])],guide_mode="Contact on border")
        self.assertTrue(auto.isValid())
        interior=self.feature("Interior",Part.makeLine(V(-2,0,15),V(4,0,15)))
        with self.assertRaisesRegex(ValueError,"start of the path"):
            make_sweep([refs[1],(interior,[])],[(path,[])])
        missed=self.feature("OffPath",Part.makeCircle(2,V(0,0,25)))
        with self.assertRaisesRegex(ValueError,"exactly one station"):make_sweep([(self.feature("StartCircle",Part.makeCircle(3)),[]),(missed,[])],[(path,[])])
        with self.assertRaisesRegex(ValueError,"all closed"):make_sweep(refs+[(missed,[])],[(path,[])])

    def test_revolve_angles_axis_and_thickness(self):
        p=self.feature("Profile",Part.makeLine(V(5,0,0),V(5,0,20)))
        o=create_revolve(self.doc,[(p,[])]);self.doc.recompute();self.assertEqual(o.StatusMessage,"OK")
        self.assertAlmostEqual(o.Shape.Area,2*math.pi*5*20,places=5);self.assertFalse(o.Shape.Solids)
        # A single full revolution can be returned as a face; construct the closed-side shell for the diagnostic.
        for t in (-1.,1.):
            h,w=check_thickness(Part.makeShell(o.Shape.Faces),t);self.assertTrue(h.isValid());self.assertFalse(w)
        o.Angle=90.;o.Symmetric=True;self.doc.recompute()
        self.assertEqual(o.StatusMessage,"OK");self.assertAlmostEqual(o.Shape.Area,math.pi*5*20,places=5)
        line=self.feature("Axis",Part.makeLine(V(0,0,0),V(0,0,10)))
        o.Axis="Selected axis";o.AxisReference=(line,["Edge1"]);self.doc.recompute();self.assertEqual(o.StatusMessage,"OK")
    def test_revolve_legacy_angle_migration(self):
        p=self.feature("Profile",Part.makeLine(V(5,0,0),V(5,0,20)))
        o=create_revolve(self.doc,[(p,[])]);self.doc.recompute()
        o.Symmetric=True;o.Angle=135.;self.doc.recompute()
        area=o.Shape.Area
        with tempfile.TemporaryDirectory() as tmp:
            # Simulate a legacy save with a 270 degree total angle.
            o.removeProperty("AngleConvention");o.Angle=270.
            path=os.path.join(tmp,"legacy.FCStd");self.doc.saveAs(path);name=o.Name
            A.closeDocument(self.doc.Name);self.doc=A.openDocument(path)
            o=self.doc.getObject(name);o.touch();self.doc.recompute()
            self.assertEqual(o.StatusMessage,"OK");self.assertAlmostEqual(o.Angle.Value,135.)
            self.assertAlmostEqual(o.Shape.Area,area,places=5)
    def test_datum_mirror(self):
        o=self.feature("Box",Part.makeBox(10,10,10,V(10,0,0)))
        body=self.doc.addObject("PartDesign::Body","Body");dp=body.newObject("PartDesign::Plane","DatumPlane")
        dp.Placement=A.Placement(V(5,0,0),A.Rotation(V(0,1,0),90))
        m=create_mirror(self.doc,o);m.Plane="Selected face";m.PlaneFace=(dp,[""]);self.doc.recompute()
        self.assertEqual(m.StatusMessage,"OK");self.assertAlmostEqual(m.Shape.BoundBox.XMin,-10)
        dp.Placement.Base=V(7,0,0);self.doc.recompute();self.assertAlmostEqual(m.Shape.BoundBox.XMin,-6)

if __name__=="__main__":unittest.main()

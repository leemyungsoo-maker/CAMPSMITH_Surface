# SPDX-License-Identifier: LGPL-2.1-or-later
import math,os,tempfile,unittest
import FreeCAD as A,Part,Sketcher,PartDesign
from campsmith_surface.trim_project import (V,trim_regions,project_runs,create_projection,create_trim,
                                         _nearest_index,_direction,_placement,_sweep_walls,
                                         _split_intersection_runs,_on_cut_face,_projected_trim_walls,
                                         ON_TOL)
from campsmith_surface.end_conditions import distance

class TrimProjectTests(unittest.TestCase):
    def setUp(self):self.doc=A.newDocument("TrimProjectTest")
    def tearDown(self):A.closeDocument(self.doc.Name)
    def feat(self,name,shape):
        o=self.doc.addObject("Part::Feature",name);o.Shape=shape;return o
    def assert_regions(self,parts,areas):
        self.assertEqual(len(parts),len(areas))
        for actual,expected in zip(sorted(p.Area for p in parts),sorted(areas)):
            self.assertAlmostEqual(actual,expected,places=5)
        for p in parts:self.assertTrue(p.isValid());p.check(True)

    def test_origin_planes_and_datum(self):
        f=self.feat("Plate",Part.makePlane(10,10))
        self.assert_regions(trim_regions(f.Shape,"YZ",offset=4),[40,60])
        self.assert_regions(trim_regions(f.Shape,"XZ",offset=3),[30,70])
        zplane=Part.makePlane(10,10,V(),V(0,1,0))
        self.assert_regions(trim_regions(zplane,"XY",offset=4),[40,60])
        body=self.doc.addObject("PartDesign::Body","Body")
        self.doc.recompute()
        dp=next(o for o in body.Origin.OriginFeatures if o.Name.startswith("YZ_Plane"))
        body.Placement.Base=V(6,0,0);self.doc.recompute()
        self.assert_regions(trim_regions(f.Shape,"Surface / Datum",[(dp,[])],0),[40,60])
        datum=body.newObject("PartDesign::Plane","Datum")
        datum.Placement=A.Placement(V(-2,0,0),A.Rotation(V(0,1,0),90));self.doc.recompute()
        self.assert_regions(trim_regions(f.Shape,"Surface / Datum",[(datum,[])]),[40,60])

    def test_surface_tools_and_connected_shell(self):
        a=Part.makePlane(10,10);b=Part.makePlane(10,10,V(10,0,0))
        source=Part.makeShell([a,b])
        g=self.feat("SmallCutter",Part.Face(Part.makePolygon([V(5,3,-1),V(5,7,-1),V(5,7,1),V(5,3,1),V(5,3,-1)])))
        p=trim_regions(source,"Surface / Datum",[(g,[])],extend=True)
        self.assert_regions(p,[50,150]);self.assertIn(2,[len(x.Faces) for x in p])
        with self.assertRaises(ValueError):trim_regions(source,"Surface / Datum",[(g,[])],extend=False)
        cylinder=self.feat("Cylinder",Part.makeCylinder(3,5,V(5,5,-2)).Faces[0])
        self.assert_regions(trim_regions(a,"Surface / Datum",[(cylinder,[])]),[9*math.pi,100-9*math.pi])

    def test_on_surface_curve_and_sketch_extension(self):
        a=Part.makePlane(10,10)
        c=self.feat("ClosedCurve",Part.makeCircle(2,V(5,5,0)))
        self.assert_regions(trim_regions(a,"Curves on surface",[(c,[])],extend=False),[4*math.pi,100-4*math.pi])
        l=self.feat("ShortCurve",Part.makeLine(V(5,3,0),V(5,7,0)))
        self.assert_regions(trim_regions(a,"Curves on surface",[(l,[])],extend=True),[50,50])
        with self.assertRaises(ValueError):trim_regions(a,"Curves on surface",[(l,[])],extend=False)
        sk=self.doc.addObject("Sketcher::SketchObject","Sketch")
        sk.addGeometry(Part.LineSegment(V(4,3,0),V(4,7,0)),False);sk.Placement.Base=V(0,0,5);self.doc.recompute()
        self.assert_regions(trim_regions(a,"Sketch curves",[(sk,[])],extend=True),[40,60])
        with self.assertRaises(ValueError):trim_regions(a,"Curves on surface",[(sk,[])])
        with self.assertRaises(ValueError):trim_regions(Part.makeBox(10,10,10),"YZ",offset=3)

    def test_trim_feature_keep_multiple_and_restore(self):
        a=self.feat("Plate",Part.makePlane(10,10))
        o=create_trim(self.doc,a);o.ToolType="YZ";o.Offset=4;o.KeepPoints=[V(1,5,0)]
        self.doc.recompute();self.assertEqual(o.StatusMessage,"OK");self.assertAlmostEqual(o.Shape.Area,40)
        o.KeepPoints=[V(1,5,0),V(9,5,0)];self.doc.recompute();self.assertAlmostEqual(o.Shape.Area,100)
        o.KeepPoints=[V(1,5,0)];o.Offset=6;self.doc.recompute();self.assertAlmostEqual(o.Shape.Area,60)
        with tempfile.TemporaryDirectory() as tmp:
            path=os.path.join(tmp,"Trim.FCStd");name=o.Name;self.doc.saveAs(path);A.closeDocument(self.doc.Name)
            self.doc=A.openDocument(path);o=self.doc.getObject(name);o.touch();self.doc.recompute()
            self.assertEqual(o.StatusMessage,"OK");self.assertAlmostEqual(o.Shape.Area,60)

    def test_direction_sides_and_keep_run(self):
        f=self.feat("Tube",Part.makeCylinder(5,20).Faces[0])
        l=self.feat("Curve",Part.makeLine(V(0,-3,5),V(0,3,15)))
        refs=[(l,[])];targets=[(f,[])]
        for flip in (False,True):
            runs=project_runs(refs,targets,direction="X",flip=flip)
            self.assertEqual(len(runs),1)
            self.assertGreater((-1 if flip else 1)*runs[0].CenterOfMass.x,0)
        runs=project_runs(refs,targets,direction="X",both=True)
        self.assertEqual(len(runs),2)
        for run in runs:
            self.assertLess(max(distance(p,f.Shape) for e in run.Edges for p in e.discretize(50)),1e-5)
        o=create_projection(self.doc,refs,targets);o.Direction="X";o.BothSides=True;self.doc.recompute()
        self.assertEqual(o.StatusMessage,"OK");self.assertEqual(len(o.Shape.Wires),2)
        o.UseKeepPoint=True;o.KeepPoint=V(-5,0,10);self.doc.recompute()
        self.assertEqual(o.StatusMessage,"OK");self.assertEqual(len(o.Shape.Wires),1);self.assertLess(o.Shape.CenterOfMass.x,0)

    def test_projected_closed_curve_trims_cylinder_both_sides(self):
        f=self.feat("Tube",Part.makeCylinder(5,20).Faces[0])
        c=self.feat("Circle",Part.makeCircle(2,V(0,0,10),V(1,0,0)))
        o=create_projection(self.doc,[(c,[])],[(f,[])]);o.Direction="X"
        # One loop crosses the cylinder's seam, the other does not.
        for flip in (False,True):
            o.Flip=flip;self.doc.recompute();self.assertEqual(o.StatusMessage,"OK")
            self.assertEqual(len(o.Shape.Wires),1)
            self.assertTrue(o.Shape.Wires[0].isClosed())
            self.assertLess(max(distance(p,f.Shape) for e in o.Shape.Edges for p in e.discretize(80)),1e-5)
            parts=trim_regions(f.Shape,"Curves on surface",[(o,[])],extend=False)
            self.assertEqual(len(parts),2)
            self.assertLess(abs(sum(p.Area for p in parts)-f.Shape.Area),f.Shape.Area*1e-5)
            for p in parts:p.check(True)

    def test_directional_projection_recovers_tolerant_stitched_boundary(self):
        # A deterministic sewn seam: the underlying planar domains have a
        # 0.001 mm gap even though the kernel now shares the boundary edge.
        a=Part.makePlane(10,10)
        b=Part.makePlane(10,10,V(10.001,0,0))
        for face in (a,b):face.limitTolerance(.01)
        target=self.feat("Sewn",Part.makeShell([a,b]))
        self.assertTrue(target.Shape.isValid())
        self.assertEqual(len(target.Shape.Edges),7)
        sketch=self.doc.addObject("Sketcher::SketchObject","Sketch")
        sketch.addGeometry(Part.LineSegment(V(-1,5,0),V(21,5,0)),False)
        sketch.Placement.Base=V(0,0,5);self.doc.recompute()
        faces=target.Shape.Faces
        walls=_sweep_walls(sketch.Shape.Edges,faces,V(0,0,-1),False)
        recovered=_split_intersection_runs(faces,walls)
        self.assertEqual(len(recovered),1)
        self.assertEqual(len(recovered[0].Edges),2)
        self.assertTrue(recovered[0].isValid())
        self.assertAlmostEqual(recovered[0].Length,20,places=3)
        # Do not accept a merely nearby point off the underlying surface.
        self.assertFalse(_on_cut_face(V(5,5,.002),faces[0],.01))
        self.assertFalse(_on_cut_face(V(-.5,5,0),faces[0],.01))
        p=create_projection(self.doc,[(sketch,[])],[(target,[])])
        self.doc.recompute()
        self.assertEqual(p.StatusMessage,"OK")
        self.assertEqual(len(p.Shape.Wires),1)
        self.assertEqual(len(p.Shape.Edges),2)
        self.assertTrue(p.Shape.isValid())
        for e in p.Shape.Edges:
            self.assertLess(max(abs(q.z) for q in e.discretize(101)),ON_TOL)
            self.assertLess(max(abs(q.y-5) for q in e.discretize(101)),ON_TOL)
        regions=trim_regions(target.Shape,"Curves on surface",[(p,[])],extend=False,source_obj=target)
        self.assert_regions(regions,[100,100])
        # All edges explicitly selected are equivalent to the whole feature.
        self.assert_regions(trim_regions(target.Shape,"Curves on surface",[(p,["Edge1","Edge2"])],
                           extend=False,source_obj=target),[100,100])
        self.assertFalse(_projected_trim_walls(target.Shape,[(p,["Edge1"])],target))
        other=self.feat("Other",target.Shape.copy())
        self.assertFalse(_projected_trim_walls(other.Shape,[(p,[])],other))
        p.UseKeepPoint=True;p.KeepPoint=V(1,5,0);self.doc.recompute()
        self.assertFalse(_projected_trim_walls(target.Shape,[(p,[])],target))
        p.UseKeepPoint=False;p.Direction="Z";p.Flip=False;self.doc.recompute()
        self.assertTrue(p.Shape.isNull())
        self.assertIn("miss",p.StatusMessage.lower())
        p.Flip=True;self.doc.recompute();self.assertEqual(p.StatusMessage,"OK")

    def test_sketch_normal_direction_reference_and_flip(self):
        f=self.feat("Plate",Part.makePlane(10,10))
        sk=self.doc.addObject("Sketcher::SketchObject","Sketch")
        sk.addGeometry(Part.LineSegment(V(2,2,0),V(8,8,0)),False);sk.Placement.Base=V(0,0,5);self.doc.recompute()
        run=project_runs([(sk,[])],[(f,[])])[0]
        self.assertAlmostEqual(run.Length,math.sqrt(72),places=6)
        self.assertAlmostEqual(run.CenterOfMass.z,0.,places=6)
        self.assertAlmostEqual(project_runs([(sk,[])],[(f,[])],flip=True)[0].Length,run.Length,places=6)
        with self.assertRaisesRegex(ValueError,"(miss|do not meet)"):
            project_runs([(sk,[])],[(f,[])],direction="Z")
        with self.assertRaisesRegex(ValueError,"sketch plane"):project_runs([(sk,[])],[(f,[])],direction="X")
        body=self.doc.addObject("PartDesign::Body","Body");self.doc.recompute()
        axis=next(o for o in body.Origin.OriginFeatures if o.Name.startswith("Z_Axis"))
        self.assertGreater(abs(_direction("Selected",(axis,[""]),[]).z),.999)
        run=project_runs([(sk,[])],[(f,[])],direction="Selected",direction_ref=(axis,[""]),both=True)[0]
        self.assertAlmostEqual(run.Length,math.sqrt(72),places=6)

    def test_multi_sketch_and_independent_curves_auto_directions(self):
        plate=self.feat("Plate",Part.makePlane(20,20))
        a=self.doc.addObject("Sketcher::SketchObject","SketchA")
        for x,y in ((4,4),(10,10)):
            a.addGeometry(Part.Circle(V(x,y,0),V(0,0,1),1.5),False)
        a.Placement.Base=V(0,0,5)
        b=self.doc.addObject("Sketcher::SketchObject","SketchB")
        b.addGeometry(Part.Circle(V(16,16,0),V(0,0,1),1),False)
        b.Placement.Base=V(0,0,-5);self.doc.recompute()
        refs=[(a,[]),(b,[])];targets=[(plate,[])]
        runs=project_runs(refs,targets)
        self.assertEqual(len(runs),3)
        for w in runs:
            self.assertTrue(w.isClosed());self.assertTrue(w.isValid())
            self.assertAlmostEqual(w.CenterOfMass.z,0,places=6)
        with self.assertRaisesRegex(ValueError,"SketchA"):
            project_runs(refs,targets,direction="Z")
        self.assertEqual(len(project_runs(refs,targets,direction="Z",both=True)),3)
        o=create_projection(self.doc,refs,targets);self.doc.recompute()
        self.assertEqual(o.StatusMessage,"OK");self.assertEqual(len(o.Shape.Wires),3)
        o.KeepPoint=V(17,16,0);o.UseKeepPoint=True;self.doc.recompute()
        self.assertEqual(len(o.Shape.Wires),1)
        o.UseKeepPoint=False;self.doc.recompute()
        self.assertEqual(len(o.Shape.Wires),3)
        with tempfile.TemporaryDirectory() as tmp:
            path=os.path.join(tmp,"MultiProjection.FCStd");name=o.Name;self.doc.saveAs(path);A.closeDocument(self.doc.Name)
            self.doc=A.openDocument(path);o=self.doc.getObject(name);o.touch();self.doc.recompute()
            self.assertEqual(o.StatusMessage,"OK");self.assertEqual(len(o.Shape.Wires),3);self.assertEqual(len(o.Curves),2)

    def test_auto_direction_priority_and_different_sketch_planes(self):
        low=self.feat("Low",Part.makePlane(20,20));high=self.feat("High",Part.makePlane(20,20,V(0,0,10)))
        a=self.doc.addObject("Sketcher::SketchObject","SketchA")
        a.addGeometry(Part.LineSegment(V(3,3,0),V(7,7,0)),False)
        a.Placement.Base=V(0,0,5)
        self.doc.recompute()
        refs=[(a,[])];targets=[(low,[]),(high,[])]
        self.assertAlmostEqual(project_runs(refs,targets)[0].CenterOfMass.z,10,places=6)
        self.assertAlmostEqual(project_runs(refs,targets,flip=True)[0].CenterOfMass.z,0,places=6)
        self.assertEqual(len(project_runs(refs,targets,both=True)),2)
        vertical=self.feat("Vertical",Part.makePlane(10,10,V(20,0,20),V(1,0,0),V(0,1,0)))
        b=self.doc.addObject("Sketcher::SketchObject","SketchB")
        b.addGeometry(Part.LineSegment(V(2,2,0),V(5,5,0)),False)
        b.Placement=A.Placement(V(25,0,30),A.Rotation(V(0,1,0),90));self.doc.recompute()
        runs=project_runs([(a,[]),(b,[])],[(low,[]),(vertical,[])])
        self.assertEqual(len(runs),2)
        self.assertAlmostEqual(runs[0].CenterOfMass.z,0,places=6)
        self.assertAlmostEqual(runs[1].CenterOfMass.x,20,places=6)

    def test_multi_independent_normal_to_faces(self):
        plate=self.feat("Plate",Part.makePlane(20,20))
        a=self.feat("A",Part.makeLine(V(2,2,4),V(6,2,5)))
        b=self.feat("B",Part.makeLine(V(10,10,3),V(15,10,1)))
        runs=project_runs([(a,[]),(b,[])],[(plate,[])],mode="Normal to Faces")
        self.assertEqual(len(runs),2)
        self.assertAlmostEqual(sum(w.Length for w in runs),9,places=6)
        self.assertTrue(all(abs(w.CenterOfMass.z)<1e-6 for w in runs))

    def test_normal_projection_across_convex_shared_edge(self):
        a=Part.Face(Part.makePolygon([V(-10,0,0),V(0,0,0),V(0,10,0),V(-10,10,0),V(-10,0,0)]))
        b=Part.Face(Part.makePolygon([V(0,0,0),V(0,0,-10),V(0,10,-10),V(0,10,0),V(0,0,0)]))
        f=self.feat("Corner",Part.makeShell([a,b]))
        c=self.feat("AcrossCorner",Part.makeLine(V(-4,2,6),V(6,8,-4)))
        r=project_runs([(c,[])],[(f,[])],mode="Normal to Faces")[0]
        self.assertEqual(len(r.Edges),3)
        self.assertAlmostEqual(r.Length,2*math.sqrt(16+2.4**2)+1.2,places=6)
        self.assertLess(max(distance(p,f.Shape) for e in r.Edges for p in e.discretize(20)),1e-6)
        # Existing shared seam is also a valid trim separator.
        self.assert_regions(trim_regions(f.Shape,"YZ",offset=0),[100,100])
    def test_normal_projection_and_boundary_refusal(self):
        f=self.feat("Tube",Part.makeCylinder(5,20).Faces[0])
        l=self.feat("Curve",Part.makeLine(V(8,-3,5),V(8,3,15)))
        r=project_runs([(l,[])],[(f,[])],mode="Normal to Faces")[0]
        self.assertLess(max(distance(p,f.Shape) for e in r.Edges for p in e.discretize(100)),1e-6)
        self.assertTrue(r.isValid())
        plate=self.feat("Plate",Part.makePlane(10,10))
        bad=self.feat("Outside",Part.makeLine(V(12,2,5),V(12,8,5)))
        with self.assertRaisesRegex(ValueError,"free edge"):project_runs([(bad,[])],[(plate,[])],mode="Normal to Faces")
        # Persistence with parametrically linked curve and support
        o=create_projection(self.doc,[(l,[])],[(f,[])]);o.Projection="Normal to Faces";self.doc.recompute()
        self.assertEqual(o.StatusMessage,"OK")
        with tempfile.TemporaryDirectory() as tmp:
            path=os.path.join(tmp,"Projected.FCStd");name=o.Name;self.doc.saveAs(path);A.closeDocument(self.doc.Name)
            self.doc=A.openDocument(path);o=self.doc.getObject(name);o.touch();self.doc.recompute()
            self.assertEqual(o.StatusMessage,"OK");self.assertTrue(o.Shape.isValid())
    def test_open_projected_spline_extends_on_curved_face(self):
        surf=Part.BSplineSurface()
        surf.interpolate([[V(x,y,.035*(x-10)**2+.01*(y-10)**2+.02*(x-10)*(y-10))
                           for y in (0,5,10,15,20)] for x in (0,5,10,15,20)])
        face=self.feat("CurvedSurface",surf.toShape())
        c=Part.BSplineCurve();c.interpolate([V(x,y,0) for x,y in [(5,5),(8,8),(11,10),(16,12)]])
        sketch=self.doc.addObject("Sketcher::SketchObject","Sketch")
        sketch.addGeometry(c,False);sketch.Placement.Base=V(0,0,20)
        o=create_projection(self.doc,[(sketch,[])],[(face,[])])
        self.doc.recompute();self.assertEqual(o.StatusMessage,"OK")
        self.assertFalse(o.Shape.Wires[0].isClosed())
        with self.assertRaisesRegex(ValueError,"does not separate"):
            trim_regions(face.Shape,"Curves on surface",[(o,[])],extend=False)
        parts=trim_regions(face.Shape,"Curves on surface",[(o,[])],extend=True)
        self.assertEqual(len(parts),2)
        self.assertLess(abs(sum(p.Area for p in parts)-face.Shape.Area),face.Shape.Area*1e-5)
        for p in parts:p.check(True)
if __name__=="__main__":unittest.main()

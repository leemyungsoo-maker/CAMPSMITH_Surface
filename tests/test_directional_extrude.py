# SPDX-License-Identifier: LGPL-2.1-or-later
"""Spatial curves, trimmed surface holes, cap and persistence regressions."""
import math,os,tempfile,unittest
import FreeCAD as A,Part,PartDesign,Sketcher
from campsmith_surface.extrude import build_extrude,create_extrude,_face_center_normal,planar_profile_edge_names
from campsmith_surface.trim_project import create_projection,create_trim,trim_regions
from campsmith_surface.patch import boundary_chain,free_edge_indices,build_patch
from campsmith_surface.boundary import make_boundary
from campsmith_surface.stitch import stitch_shapes
from campsmith_surface.end_conditions import distance
V=A.Vector

class DirectionalExtrudeTests(unittest.TestCase):
    def setUp(self):self.doc=A.newDocument("DirectionalExtrude")
    def tearDown(self):A.closeDocument(self.doc.Name)
    def feat(self,name,s):
        o=self.doc.addObject("Part::Feature",name);o.Shape=s;return o

    def test_spatial_spline_axis_selected_and_reverse(self):
        curve=Part.BSplineCurve();curve.interpolate([V(0,0,0),V(1,2,3),V(2,-1,5),V(3,4,8)])
        source=self.feat("Spline",curve.toShape())
        direction=self.feat("Direction",Part.makeLine(V(),V(0,0,10)))
        with self.assertRaises(ValueError):build_extrude([(source,[])],4)
        for rev in (False,True):
            shape,method,_=build_extrude([(source,[])],4,rev,direction="Selected",direction_ref=(direction,["Edge1"]))
            self.assertTrue(shape.isValid());self.assertEqual(len(shape.Faces),1)
            for p in source.Shape.discretize(20):
                self.assertLess(distance(p+V(0,0,-4 if rev else 4),shape),1e-4)
        with self.assertRaisesRegex(ValueError,"zero taper"):build_extrude([(source,[])],4,taper=5,direction="Z")
        with self.assertRaisesRegex(ValueError,"parallel"):build_extrude([(direction,[])],4,direction="Z")
        with self.assertRaisesRegex(ValueError,"Select a direction"):build_extrude([(source,[])],4,direction="Selected")
        o=create_extrude(self.doc,[(source,[])]);o.Direction="Selected";o.DirectionReference=(direction,["Edge1"])
        self.doc.recompute();self.assertEqual(o.StatusMessage,"OK")
        with tempfile.TemporaryDirectory() as tmp:
            path=os.path.join(tmp,"Extrude.FCStd");name=o.Name;self.doc.saveAs(path);A.closeDocument(self.doc.Name)
            self.doc=A.openDocument(path);o=self.doc.getObject(name);o.touch();self.doc.recompute()
            self.assertEqual(o.StatusMessage,"OK");self.assertEqual(str(o.Direction),"Selected");self.assertTrue(o.Shape.isValid())

    def test_project_trim_extrude_stitch_and_cap(self):
        tube=self.feat("Tube",Part.makeCylinder(5,20).Faces[0])
        circle=self.feat("Circle",Part.makeCircle(2,V(0,0,10),V(1,0,0)))
        projection=create_projection(self.doc,[(circle,[])],[(tube,[])]);projection.Direction="X"
        for flip in (False,True):
            projection.Flip=flip;self.doc.recompute();self.assertEqual(projection.StatusMessage,"OK")
            parts=trim_regions(tube.Shape,"Curves on surface",[(projection,[])],extend=False)
            trim=self.feat("Trim",max(parts,key=lambda s:s.Area))
            index=next(i for i,e in enumerate(trim.Shape.Edges) if distance(e.valueAt((e.FirstParameter+e.LastParameter)/2),projection.Shape)<1e-4)
            names=boundary_chain(trim,"Edge"+str(index+1))
            self.assertEqual(len(names),len(projection.Shape.Edges))
            shape,_,_=build_extrude([(trim,names)],3,flip,direction="X")
            self.assertTrue(shape.isValid());self.assertEqual(len(shape.Faces),len(names))
            stitched,_,_=stitch_shapes([trim.Shape,shape]);self.assertEqual(stitched.ShapeType,"Shell")
            if flip:
                # G0 cap on nonplanar end, by either filling command.
                ext=self.feat("Extrude",shape)
                i=next(i for i in free_edge_indices(shape) if shape.Edges[i].CenterOfMass.x < -7)
                refs=[(ext,boundary_chain(ext,"Edge"+str(i+1)))]
                for cap in (build_patch(refs),make_boundary([],refs)):
                    self.assertTrue(cap.isValid())
                    self.assertEqual(stitch_shapes([trim.Shape,shape,cap])[0].ShapeType,"Shell")


    def test_projected_bspline_trim_and_face_or_edge_extrude(self):
        # General NURBS source, not merely an analytic plane or cylinder.
        surf=Part.BSplineSurface()
        surf.interpolate([[V(x,y,.035*(x-10)**2+.01*(y-10)**2+.02*(x-10)*(y-10))
                           for y in (0,5,10,15,20)] for x in (0,5,10,15,20)])
        source=self.feat("SplineSurface",surf.toShape())
        points=[(3,5),(6,3),(12,4),(15,9),(12,14),(5,11)]
        c=Part.BSplineCurve();c.interpolate([V(x,y,0) for x,y in points],PeriodicFlag=True)
        sketch=self.doc.addObject("Sketcher::SketchObject","SplineSketch")
        sketch.addGeometry(c,False);sketch.Placement.Base=V(0,0,20)
        project=create_projection(self.doc,[(sketch,[])],[(source,[])])
        self.doc.recompute()
        self.assertEqual(project.StatusMessage,"OK")
        self.assertEqual(len(project.Shape.Wires),1)
        self.assertTrue(project.Shape.Wires[0].isClosed())
        self.assertTrue(all(e.Curve.Degree>1 and str(e.Curve.Continuity)!="C0" for e in project.Shape.Edges))
        parts=trim_regions(source.Shape,"Curves on surface",[(project,["Edge1"])],extend=False)
        self.assertEqual(len(parts),2)
        self.assertLess(abs(sum(p.Area for p in parts)-source.Shape.Area),source.Shape.Area*1e-5)
        for part in parts:part.check(True)
        # Keep both regions in a single actual editable Trim feature.
        trim=create_trim(self.doc,source);trim.ToolType="Curves on surface";trim.Tools=[(project,["Edge1"])]
        u0,u1,v0,v1=source.Shape.ParameterRange
        trim.KeepPoints=[source.Shape.valueAt(u0+(u1-u0)*a,v0+(v1-v0)*b) for a,b in ((.5,.5),(.02,.02))]
        self.doc.recompute();self.assertEqual(trim.StatusMessage,"OK");self.assertEqual(len(trim.Shape.Faces),2)
        j=min(range(len(trim.Shape.Faces)),key=lambda i:trim.Shape.Faces[i].Area)
        face=trim.Shape.Faces[j];face_name="Face"+str(j+1)
        edge_name="Edge"+str(next(i+1 for i,e in enumerate(trim.Shape.Edges) if e.isSame(face.Edges[0])))
        # A freeform trimmed surface uses its own centroid, not the UV
        # center of the full parent surface, as a straight extrusion axis.
        _,pairs,_=Part.Vertex(face.CenterOfMass).distToShape(face)
        uv=face.Surface.parameter(pairs[0][1])
        normal=face.normalAt(*uv)
        self.assertGreater(abs(normal.x),.01)
        for reverse in (False,True):
            s,method,_=build_extrude([(trim,[face_name])],3,reverse)
            self.assertTrue(s.isValid());self.assertFalse(s.Solids)
            self.assertIn("center normal",method)
            s.check(True)
            self.assertEqual(len(s.Faces),1)
            for point in face.Edges[0].discretize(17):
                self.assertLess(distance(point,s),1e-4)
                self.assertLess(distance(point+normal*(-3 if reverse else 3),s),1e-4)
        # Keep only the body: the same button opening is represented by
        # the surrounding curved face's inner wire, not a selectable face.
        body=self.feat("BodyWithHole",max(parts,key=lambda s:s.Area))
        hole=next(w for w in body.Shape.Wires if not w.isSame(body.Shape.OuterWire))
        names=["Edge"+str(i+1) for i,e in enumerate(body.Shape.Edges)
               if any(e.isSame(h) for h in hole.Edges)]
        self.assertTrue(names)
        for reverse in (False,True):
            s,method,_=build_extrude([(body,names)],3,reverse)
            self.assertTrue(s.isValid());self.assertFalse(s.Solids);self.assertIn("center normal",method)
            self.assertEqual(len(s.Faces),len(hole.Edges));s.check(True)
            for e in hole.Edges:
                for point in e.discretize(17):
                    self.assertLess(distance(point,s),1e-4)
                    self.assertLess(distance(point+normal*(-3 if reverse else 3),s),1e-4)
        with self.assertRaisesRegex(ValueError,"zero taper"):
            build_extrude([(body,names)],3,taper=5)
        with self.assertRaisesRegex(ValueError,"nonplanar edge/curve"):
            build_extrude([(project,[])],3)
        for sub in (face_name,edge_name):
            for reverse in (False,True):
                s,method,_=build_extrude([(trim,[sub])],3,reverse,direction="Z")
                self.assertTrue(s.isValid());self.assertFalse(s.Solids)
                self.assertEqual(len(s.Faces),1)
                s.check(True)
                for point in face.Edges[0].discretize(17):
                    self.assertLess(distance(point,s),1e-4)
                    self.assertLess(distance(point+V(0,0,-3 if reverse else 3),s),1e-4)
        e=create_extrude(self.doc,[(trim,[face_name])]);e.Direction="Z"
        self.doc.recompute();self.assertEqual(e.StatusMessage,"OK")

    def test_cylindrical_button_center_normal_and_orientation(self):
        n=V(math.sqrt(.5),math.sqrt(.5),0)
        tube=self.feat("CurvedHousing",Part.makeCylinder(10,20).Faces[0])
        # A circle outside the underlying cylinder at an oblique angle,
        # followed by projection and trim, models a circular button.
        circle=self.feat("ButtonOutline",Part.makeCircle(2,n*15+V(0,0,8),n))
        direction=self.feat("ProjectionDirection",Part.makeLine(V(),-n))
        projection=create_projection(self.doc,[(circle,[])],[(tube,[])])
        projection.Direction="Selected";projection.DirectionReference=(direction,["Edge1"])
        self.doc.recompute();self.assertEqual(projection.StatusMessage,"OK")
        parts=trim_regions(tube.Shape,"Curves on surface",[(projection,[])],extend=False)
        face=min(parts,key=lambda s:s.Area)
        self.assertLess(face.Area,20)
        self.assertGreater(distance(face.CenterOfMass,face),.01)
        for flipped in (False,True):
            f=face.copy()
            if flipped:f.reverse()
            obj=self.feat("ButtonFace",f)
            expected=n*(-1 if flipped else 1)
            self.assertLess((_face_center_normal(f)-expected).Length,1e-5)
            for rev in (False,True):
                result,method,_=build_extrude([(obj,["Face1"])],3,rev)
                self.assertTrue(result.isValid());self.assertFalse(result.Solids)
                self.assertIn("center normal",method)
                self.assertEqual(len(result.Faces),len(f.Edges))
                for e in f.Edges:
                    for point in e.discretize(17):
                        self.assertLess(distance(point,result),1e-4)
                        self.assertLess(distance(point+expected*(-3 if rev else 3),result),1e-4)
                result.check(True)
        with self.assertRaisesRegex(ValueError,"unique center normal"):
            build_extrude([(tube,["Face1"])],3)

    def test_curved_hole_chain_and_reverse(self):
        n=V(math.sqrt(.5),math.sqrt(.5),0)
        t=V(-n.y,n.x,0)
        surf=Part.makeCylinder(10,20).Faces[0].Surface.toShape(.15,1.45,0,20)
        tube=self.feat("CurvedHousing",surf)
        center=n*15+V(0,0,8)
        pts=[center+t*x+V(0,0,z) for x,z in ((-2,-2),(2,-2),(2,2),(-2,2))]
        tool=self.feat("Outline",Part.makePolygon(pts+[pts[0]]))
        direction=self.feat("Direction",Part.makeLine(V(),-n))
        projection=create_projection(self.doc,[(tool,[])],[(tube,[])])
        projection.Direction="Selected";projection.DirectionReference=(direction,["Edge1"])
        self.doc.recompute();self.assertEqual(projection.StatusMessage,"OK")
        parts=trim_regions(tube.Shape,"Curves on surface",[(projection,[])],extend=False)
        self.assertEqual(len(parts),2)
        patch=min(parts,key=lambda s:s.Area)
        expected=_face_center_normal(patch)
        self.assertLess((expected-n).Length,1e-4)
        housing=max(parts,key=lambda s:s.Area)
        for flipped in (False,True):
            f=housing.copy()
            if flipped:f.reverse()
            obj=self.feat("HousingWithHole",f)
            hole=next(w for w in f.Wires if not w.isSame(f.OuterWire))
            names=["Edge"+str(i+1) for i,e in enumerate(f.Edges) if any(e.isSame(h) for h in hole.Edges)]
            self.assertEqual(len(names),4)
            for name in names:self.assertEqual(set(planar_profile_edge_names(obj,name)),set(names))
            from campsmith_surface.loft import profile_wire
            incomplete=names[:-1]
            self.assertIsNone(profile_wire(obj,incomplete).findPlane())
            with self.assertRaisesRegex(ValueError,"nonplanar edge/curve"):
                build_extrude([(obj,incomplete)],3)
            for reverse in (False,True):
                s,method,_=build_extrude([(obj,names)],3,reverse)
                self.assertTrue(s.isValid());self.assertEqual(len(s.Faces),4)
                self.assertIn("center normal",method)
                shift=expected*(-3 if flipped!=reverse else 3)
                for e in hole.Edges:
                    for point in e.discretize(17):
                        self.assertLess(distance(point,s),1e-4)
                        self.assertLess(distance(point+shift,s),1e-4)
                s.check(True)
                stitched,_,_=stitch_shapes([obj.Shape,s])
                self.assertTrue(stitched.isValid())
    def test_planar_face_boundary_with_hole(self):
        plane=Part.makePlane(10,10).cut(Part.Face(Part.Wire([Part.makeCircle(2,V(5,5,0))])))
        obj=self.feat("PlanarHole",plane)
        s,method,_=build_extrude([(obj,["Face1"])],3)
        self.assertTrue(s.isValid());self.assertEqual(len(s.Faces),5)
        self.assertFalse(s.Solids);s.check(True)
        with self.assertRaisesRegex(ValueError,"zero taper"):
            build_extrude([(obj,["Face1"])],3,taper=5)

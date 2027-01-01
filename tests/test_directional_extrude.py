# SPDX-License-Identifier: LGPL-2.1-or-later
"""Spatial curves, trimmed surface holes, cap and persistence regressions."""
import os,tempfile,unittest
import FreeCAD as A,Part,PartDesign
from campsmith_surface.extrude import build_extrude,create_extrude
from campsmith_surface.trim_project import create_projection,trim_regions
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

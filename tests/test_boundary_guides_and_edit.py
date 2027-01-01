# SPDX-License-Identifier: LGPL-2.1-or-later
import unittest, tempfile, os
import FreeCAD as A
import Part
from campsmith_surface.boundary import create_boundary, make_boundary
from campsmith_surface.patch import make_patch, _check_curvature, _check_tangent, _line_ribbon
from campsmith_surface.edit import create_mirror,create_fillet,fillet_shape
from campsmith_surface.stitch import stitch_shapes
from campsmith_surface.end_conditions import distance
V=A.Vector

class BoundaryEditTests(unittest.TestCase):
    def setUp(self):self.doc=A.newDocument("BoundaryEdit")
    def tearDown(self):
        if A.getDocument(self.doc.Name):A.closeDocument(self.doc.Name)
    def feature(self,name,shape):
        o=self.doc.addObject("Part::Feature",name);o.Shape=shape;return o

    def test_spoon_ellipse_and_internal_arc(self):
        rim=self.feature("Rim",Part.Ellipse(V(),20,12).toShape())
        guide=self.feature("Guide",Part.Arc(V(-20,0,0),V(0,0,-8),V(20,0,0)).toShape())
        o=create_boundary(self.doc,[(rim,["Edge1"])],internal=[(guide,["Edge1"])])
        self.doc.recompute();self.assertEqual(o.StatusMessage,"OK")
        self.assertEqual(len(o.Shape.Faces),1);self.assertTrue(o.Shape.isValid())
        f=o.Shape.Faces[0];self.assertLess(f.BoundBox.ZMin,-7.99)
        for e in (rim.Shape,guide.Shape):
            for p in e.discretize(33):
                self.assertLess((p-f.Surface.value(*f.Surface.parameter(p))).Length,1e-4)
        with tempfile.TemporaryDirectory() as td:
            path=os.path.join(td,"test.FCStd");name=o.Name;self.doc.saveAs(path)
            A.closeDocument(self.doc.Name);self.doc=A.openDocument(path);self.doc.recompute()
            self.assertEqual(self.doc.getObject(name).StatusMessage,"OK")

    def test_circular_g2_cap_and_boundary(self):
        tube=Part.makeCylinder(10,20).Faces[0]
        o=self.feature("Tube",tube)
        i,e=next((i+1,e) for i,e in enumerate(o.Shape.Edges) if isinstance(e.Curve,Part.Circle) and e.CenterOfMass.z>10)
        ref=[(o,["Edge"+str(i)])]
        f=make_boundary([],ref,curvatures=ref)
        self.assertTrue(f.isValid());_check_tangent(f,e,tube);_check_curvature(f,e,tube)
        bottom=next(e for e in tube.Edges if isinstance(e.Curve,Part.Circle) and e.CenterOfMass.z<10)
        cap=make_patch([bottom]);solid,free,_=stitch_shapes([tube,f,cap])
        self.assertEqual(free,0);self.assertEqual(len(solid.Solids),1)
        self.assertTrue(solid.isValid())

    def test_virtual_curve_support_and_regularized_line(self):
        from campsmith_surface.patch import curve_support
        arc=self.feature("Arc",Part.Arc(V(-10,0,0),V(0,10,0),V(10,0,0)).toShape())
        support=curve_support(arc,arc.Shape)
        self.assertTrue(support.isValid())
        s=Part.BSplineSurface()
        s.buildFromPolesMultsKnots([[V(0,0,0),V(0,3,0)],[V(5,0,0),V(5,3,1)],[V(10,0,0),V(10,3,0)]],[3,3],[2,2],[0.,1.],[0.,1.],False,False,2,1)
        f=s.toShape()
        edge=Part.makeLine(V(),V(10,0,0))
        ribbon=_line_ribbon(edge,f)
        self.assertTrue(ribbon.isValid());_check_tangent(ribbon,edge,f)

    def test_mirror_solid_shell_and_fillet(self):
        box=self.feature("Box",Part.makeBox(10,10,10,V(2,0,0)))
        m=create_mirror(self.doc,box);m.Plane="YZ";self.doc.recompute()
        self.assertEqual(m.StatusMessage,"OK");self.assertAlmostEqual(m.Shape.BoundBox.XMin,-12)
        self.assertAlmostEqual(m.Shape.Volume,box.Shape.Volume)
        shell=self.feature("Shell",Part.makeShell(box.Shape.Faces[:2]))
        m.Source=shell;self.doc.recompute();self.assertEqual(m.StatusMessage,"OK");self.assertFalse(m.Shape.Solids)
        f=create_fillet(self.doc,(box,["Edge1"]));self.doc.recompute()
        self.assertEqual(f.StatusMessage,"OK");self.assertTrue(f.Shape.isValid());self.assertLess(f.Shape.Volume,box.Shape.Volume)
        # Native fillet can also act on an open shell of adjoining faces.
        adjacent=box.Shape.ancestorsOfType(box.Shape.Edges[0],Part.Face)
        s=Part.makeShell(adjacent)
        i=next(i+1 for i,e in enumerate(s.Edges) if len(s.ancestorsOfType(e,Part.Face))==2)
        filleted=fillet_shape(s,["Edge"+str(i)],1.)
        self.assertTrue(filleted.isValid());self.assertFalse(filleted.Solids)

if __name__=="__main__":unittest.main()

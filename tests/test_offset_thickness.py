# SPDX-License-Identifier: LGPL-2.1-or-later
import unittest,math,tempfile,os
import FreeCAD as A,Part
from campsmith_surface.offset_thickness import make_offset,make_thickness,create_wall
from campsmith_surface.edit import fillet_shape
V=A.Vector

class WallTests(unittest.TestCase):
    def setUp(self):self.doc=A.newDocument("Walls")
    def tearDown(self):A.closeDocument(self.doc.Name)
    def valid(self,s,solid):
        self.assertTrue(s.isValid());self.assertEqual(len(s.Solids),int(solid));s.check(True)
    def test_plane_offset_and_three_wall_directions(self):
        plane=Part.makePlane(20,10,V(0,0,4));off,method=make_offset(plane,amount=2)
        self.valid(off,False);self.assertAlmostEqual(off.BoundBox.ZMin,6);self.assertIn("Exact",method)
        off,_=make_offset(plane,amount=2,reverse=True);self.assertAlmostEqual(off.BoundBox.ZMax,2)
        for direction,bounds in [("Positive normal",(4,6)),("Negative normal",(2,4)),("Symmetric",(3,5))]:
            solid,method=make_thickness(plane,amount=2,direction=direction)
            self.valid(solid,True);self.assertAlmostEqual(solid.Volume,400)
            self.assertAlmostEqual(solid.BoundBox.ZMin,bounds[0]);self.assertAlmostEqual(solid.BoundBox.ZMax,bounds[1])
    def test_cylinder_exact_wall_and_campsmith_fillet(self):
        c=Part.makeCylinder(10,40,V(3,6,2),V(0,1,0))
        side=next(f for f in c.Faces if isinstance(f.Surface,Part.Cylinder))
        for direction,radii in [("Positive normal",(10,12)),("Negative normal",(8,10)),("Symmetric",(9,11))]:
            solid,method=make_thickness(side,amount=2,direction=direction)
            self.valid(solid,True);self.assertIn("Exact cylindrical",method)
            low,high=radii;self.assertAlmostEqual(solid.Volume,math.pi*(high*high-low*low)*40,places=4)
            out=next("Edge"+str(i+1) for i,e in enumerate(solid.Edges) if isinstance(e.Curve,Part.Circle) and abs(e.Curve.Radius-high)<1e-6)
            for r in (.5,1.):
                self.valid(fillet_shape(solid,[out],r),True)
        off,method=make_offset(side,amount=2);self.valid(off,False)
        self.assertAlmostEqual(off.Faces[0].Surface.Radius,12)
        self.assertAlmostEqual(make_offset(side,amount=2,reverse=True)[0].Faces[0].Surface.Radius,8)
    def test_solid_openings_and_generic_surface(self):
        c=Part.makeCylinder(10,20)
        openings=["Face"+str(i+1) for i,f in enumerate(c.Faces) if isinstance(f.Surface,Part.Plane)]
        s,method=make_thickness(c,openings,amount=2);self.valid(s,True);self.assertIn("Exact cylindrical",method)
        with self.assertRaisesRegex(ValueError,"faces of the solid"):make_thickness(c,amount=2)
        arc=Part.Arc(V(5,0,0),V(3.5355339059,3.5355339059,0),V(0,5,0)).toShape()
        partial=arc.extrude(V(0,0,15))
        t,m=make_thickness(partial,amount=1,direction="Positive normal");self.valid(t,True)
        o,m=make_offset(partial,amount=1);self.valid(o,False)
        # Closed shell offsets must not create solid in the Offset command.
        o,m=make_offset(c,amount=1);self.valid(o,False)
    def test_stitched_open_shell_and_reversed_closed_shell(self):
        from campsmith_surface.stitch import stitch_shapes
        k=5/math.sqrt(2)
        arcs=[Part.Arc(V(5,0,0),V(k,k,0),V(0,5,0)).toShape(),
              Part.Arc(V(0,5,0),V(-k,k,0),V(-5,0,0)).toShape()]
        skin,free,_=stitch_shapes([e.extrude(V(0,0,15)) for e in arcs],1e-4)
        self.assertEqual(len(skin.Faces),2);self.assertGreater(free,0)
        volumes=[]
        for direction in ("Positive normal","Negative normal","Symmetric"):
            r,_=make_thickness(skin,amount=1,direction=direction)
            self.valid(r,True);volumes.append(r.Volume)
        self.assertAlmostEqual(sum(volumes[:2])/2,volumes[2],places=4)
        shell=Part.makeBox(10,12,15).Shells[0]
        for rev in (False,True):
            if rev:shell.reverse()
            r,_=make_thickness(shell,amount=1,direction="Positive normal")
            self.valid(r,True);self.assertAlmostEqual(r.Volume,760 if rev else 1056,places=4)
    def test_persistence_and_errors(self):
        src=self.doc.addObject("Part::Feature","Source");src.Shape=Part.makePlane(10,15)
        t=create_wall(self.doc,"Thickness",(src,[""]));o=create_wall(self.doc,"Offset",(src,["Face1"]))
        self.doc.recompute();self.assertEqual(t.StatusMessage,"OK");self.assertEqual(o.StatusMessage,"OK")
        self.assertAlmostEqual(o.Shape.BoundBox.ZMin,1.)
        o.Reversed=True;self.doc.recompute();self.assertAlmostEqual(o.Shape.BoundBox.ZMin,-1.)
        with tempfile.TemporaryDirectory() as tmp:
            path=os.path.join(tmp,"walls.FCStd");self.doc.saveAs(path);names=t.Name,o.Name
            A.closeDocument(self.doc.Name);self.doc=A.openDocument(path)
            for n in names:
                f=self.doc.getObject(n);f.touch()
            self.doc.recompute()
            for n in names:self.assertEqual(self.doc.getObject(n).StatusMessage,"OK")
            self.assertAlmostEqual(self.doc.getObject(names[1]).Shape.BoundBox.ZMin,-1.)
        with self.assertRaises(ValueError):make_thickness(self.doc.Source.Shape,amount=0)
        with self.assertRaisesRegex(ValueError,"radius"):
            make_offset(next(f for f in Part.makeCylinder(1,2).Faces if isinstance(f.Surface,Part.Cylinder)),amount=2,reverse=True)
if __name__=="__main__":unittest.main()

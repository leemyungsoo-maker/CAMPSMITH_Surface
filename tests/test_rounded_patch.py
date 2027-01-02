# SPDX-License-Identifier: LGPL-2.1-or-later
"""G1 rounded-rectangle cap, with the private report as an optional case."""
import math
import os
import unittest
import FreeCAD as App
import Part
from campsmith_surface.patch import (make_patch,build_patch,edge_records,_support,
                                     join_patch,free_edge_indices,TANGENT_TOL)
from campsmith_surface.precise_boundary import curve_surface_error
from campsmith_surface.rounded_patch import rounded_rectangle_cap,_geometry

V=App.Vector

class RoundedPatchTests(unittest.TestCase):
    def frame(self,rotate=False,reverse=False):
        a,b,r=13.,19.,7.;hx,hy=a+r,b+r
        # One side is split at its seam as in a swept rectangular path.
        edges=[Part.makeLine(V(hx,0,0),V(hx,b,0)),
               Part.Arc(V(hx,b,0),V(a+r/math.sqrt(2),b+r/math.sqrt(2),0),V(a,hy,0)).toShape(),
               Part.makeLine(V(a,hy,0),V(-a,hy,0)),
               Part.Arc(V(-a,hy,0),V(-a-r/math.sqrt(2),b+r/math.sqrt(2),0),V(-hx,b,0)).toShape(),
               Part.makeLine(V(-hx,b,0),V(-hx,-b,0)),
               Part.Arc(V(-hx,-b,0),V(-a-r/math.sqrt(2),-b-r/math.sqrt(2),0),V(-a,-hy,0)).toShape(),
               Part.makeLine(V(-a,-hy,0),V(a,-hy,0)),
               Part.Arc(V(a,-hy,0),V(a+r/math.sqrt(2),-b-r/math.sqrt(2),0),V(hx,-b,0)).toShape(),
               Part.makeLine(V(hx,-b,0),V(hx,0,0))]
        faces=[];depth=-.4 if not reverse else .4
        def out(p):
            d=V(math.copysign(max(abs(p.x)-a,0.),p.x),math.copysign(max(abs(p.y)-b,0.),p.y),0)
            return p+d*(3./d.Length)+V(0,0,depth*3.)
        for e in edges:
            p=e.valueAt(e.FirstParameter);q=e.valueAt(e.LastParameter)
            if isinstance(e.Curve,Part.Line):outer=Part.makeLine(out(p),out(q))
            else:outer=Part.Arc(out(p),out(e.valueAt((e.FirstParameter+e.LastParameter)/2)),out(q)).toShape()
            faces.append(Part.makeRuledSurface(e,outer).Faces[0])
        if rotate:
            for s in edges+faces:
                s.rotate(V(),V(1,2,3),37.)
                s.translate(V(61.,-15.,22.))
        return edges,faces

    def verify(self,result,edges,supports,angle=.15):
        self.assertIsNotNone(result)
        self.assertEqual(len(result.Faces),1)
        self.assertEqual(len(result.Edges),len(edges))
        self.assertTrue(result.isValid())
        self.assertLessEqual(result.getTolerance(1),1e-4)
        self.assertLessEqual(curve_surface_error(result,400),1e-4)
        result.check(True)
        for e,s in zip(edges,supports):
            for p in e.discretize(129):
                uv=result.Surface.parameter(p)
                self.assertLessEqual((result.Surface.value(*uv)-p).Length,1e-4)
                n=result.normalAt(*uv);b=s.normalAt(*s.Surface.parameter(p))
                cos=abs(n.dot(b)/(n.Length*b.Length))
                self.assertGreaterEqual(cos,math.cos(math.radians(angle)))

    def test_rounded_cap_without_native_guide_rotated_and_reversed(self):
        # Do not rely on the reported model or on the native filling.
        edges,supports=self.frame(rotate=True,reverse=True)
        wire=Part.Wire(Part.sortEdges(edges)[0])
        self.assertIsNotNone(_geometry(wire,edges,supports,1e-4))
        result=rounded_rectangle_cap(wire,edges,supports,None,1e-4,TANGENT_TOL)
        self.verify(result,edges,supports)
        self.assertGreaterEqual(result.Surface.UDegree,9)
        self.assertTrue(all(m<=result.Surface.UDegree-2 for m in result.Surface.getUMultiplicities()[1:-1]))

    def test_nonuniform_support_rejected_by_special_solver(self):
        edges,supports=self.frame()
        # Tilt one straight support's slope without changing its rim.
        e=edges[0];supports[0]=e.extrude(V(3,0,-2)).Faces[0]
        wire=Part.Wire(Part.sortEdges(edges)[0])
        self.assertIsNone(_geometry(wire,edges,supports,1e-4))

    @unittest.skipUnless(os.environ.get("CAMPSMITH_PATCH_TEST_FILE"),
                         "Set path to the private reported rounded Patch model.")
    def test_reported_patch_recompute_join_and_offset(self):
        from campsmith_surface.offset_thickness import make_offset
        doc=App.openDocument(os.environ["CAMPSMITH_PATCH_TEST_FILE"])
        try:
            obj=doc.getObject("CampsmithPatch");src=doc.getObject("CampsmithSweep")
            rec=edge_records(obj.Boundary);edges=[e for _,_,e in rec]
            supports=[_support(o,n,e) for o,n,e in rec]
            result=build_patch(obj.Boundary,"G1 Tangent")
            self.verify(result,edges,supports,angle=.05)
            self.assertGreaterEqual(result.Surface.UDegree,9)
            self.assertLessEqual(result.Surface.NbUPoles,38)
            joined=join_patch(src.Shape,result);joined.check(True)
            self.assertEqual(len(joined.Faces),len(src.Shape.Faces)+1)
            self.assertEqual(len(free_edge_indices(joined)),9)
            for reverse in (False,True):
                offset,_=make_offset(joined,amount=1.,reverse=reverse,tolerance=1e-4,refine=False)
                self.assertTrue(offset.isValid());offset.check(True)
            # Verify the actual independent CAMPSMITH commands, not only
            # the exposed native offset operation. Keep their defaults.
            from campsmith_surface.wall import build_wall
            for value in (-1.,1.):
                for kind,fill in (("Offset",False),("Offset",True),("Thickness",False)):
                    wall,_=build_wall(joined,kind=kind,value=value,fill=fill)
                    self.assertTrue(wall.isValid());wall.check(True)
                    if fill or kind=="Thickness":self.assertEqual(len(wall.Solids),1)
        finally:App.closeDocument(doc.Name)

if __name__=="__main__":unittest.main()

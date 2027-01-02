# SPDX-License-Identifier: LGPL-2.1-or-later
import os
import tempfile
import unittest
import FreeCAD as App
import Part
from campsmith_surface.edit import create_fillet
from campsmith_surface.fillet_chain import tangent_fillet_names
from campsmith_surface.loft import _world_shape

V=App.Vector


def split_box(fused=True):
    a=Part.makeBox(8,10,10)
    b=Part.makeBox(12,10,10,V(8,0,0))
    return a.fuse(b) if fused else Part.makeCompound([a,b])


def front_edges(shape):
    return ["Edge%d"%(i+1) for i,e in enumerate(shape.Edges)
            if abs(e.CenterOfMass.y)<1e-7 and abs(e.CenterOfMass.z-10)<1e-7]


class TangentChainTests(unittest.TestCase):
    def test_collinear_chain_stops_at_corner_and_smooth_seam(self):
        s=split_box()
        first,second=front_edges(s)
        self.assertEqual(tangent_fillet_names(s,[first]),[first,second])
        self.assertEqual(tangent_fillet_names(s,[second]),[second,first])
        self.assertEqual(tangent_fillet_names(s,[first,second]),[first,second])
        s.rotate(V(),V(1,2,3),37)
        self.assertEqual(tangent_fillet_names(s,[first]),[first,second])

    def test_not_connected_at_coincident_vertices(self):
        s=split_box(False)
        first,second=front_edges(s)
        self.assertEqual(tangent_fillet_names(s,[first]),[first])

    def test_line_arc_continuation(self):
        a,b,c,d=V(0,5,0),V(12,5,0),V(12,-5,0),V(0,-5,0)
        w=Part.Wire([Part.makeLine(a,b),Part.Arc(b,V(17,0,0),c).toShape(),
                     Part.makeLine(c,d),Part.Arc(d,V(-5,0,0),a).toShape()])
        s=Part.Face(w).extrude(V(0,0,10))
        top=["Edge%d"%(i+1) for i,e in enumerate(s.Edges)
             if abs(e.BoundBox.ZMin-10)<1e-7 and abs(e.BoundBox.ZMax-10)<1e-7]
        self.assertEqual(len(top),4)
        self.assertEqual(set(tangent_fillet_names(s,top[:1])),set(top))

    def test_feature_toggle_and_restore(self):
        doc=App.newDocument("ChainTest")
        try:
            source=doc.addObject("Part::Feature","Source");source.Shape=split_box()
            first,second=front_edges(source.Shape)
            f=create_fillet(doc,(source,[first]));f.Radius=1.
            doc.recompute()
            self.assertTrue(f.TangentChain)
            self.assertEqual(list(f.ExpandedEdges),[second])
            self.assertEqual(list(f.Edges[1]),[first])
            self.assertEqual(f.StatusMessage,"OK")
            f.Shape.check(True)
            f.TangentChain=False;doc.recompute()
            self.assertEqual(list(f.ExpandedEdges),[])
            self.assertEqual(list(f.Edges[1]),[first])
            f.TangentChain=True;doc.recompute()
            with tempfile.TemporaryDirectory() as folder:
                path=os.path.join(folder,"chain.FCStd")
                doc.saveAs(path);App.closeDocument(doc.Name)
                doc=App.openDocument(path);f=doc.CampsmithFillet;f.touch();doc.recompute()
                self.assertTrue(f.TangentChain)
                self.assertEqual(list(f.ExpandedEdges),[second])
                f.removeProperty("TangentChain");f.removeProperty("ExpandedEdges")
                doc.save()
                App.closeDocument(doc.Name)
                doc=App.openDocument(path);f=doc.CampsmithFillet
                self.assertFalse(f.TangentChain)
                f.touch();doc.recompute()
                self.assertEqual(list(f.Edges[1]),[first])
                self.assertEqual(list(f.ExpandedEdges),[])
        finally:
            App.closeDocument(doc.Name)

    @unittest.skipUnless(os.environ.get("CAMPSMITH_FILLET_TEST3_FILE"),"Optional private rib model")
    def test_user_rib_automatic_two_edges(self):
        doc=App.openDocument(os.environ["CAMPSMITH_FILLET_TEST3_FILE"])
        try:
            source=doc.Pad001
            names=["Edge%d"%i for i in (26,18,27,19,28,23,25,20)]
            self.assertEqual(tangent_fillet_names(_world_shape(source,""),names),
                             names+["Edge22","Edge24"])
            f=create_fillet(doc,(source,names));f.Radius=2.;doc.recompute()
            self.assertEqual(f.StatusMessage,"OK")
            self.assertEqual(list(f.ExpandedEdges),["Edge22","Edge24"])
            self.assertEqual(list(f.Edges[1]),names)
            self.assertEqual(len(f.Shape.Solids),1)
            f.Shape.check(True)
            f.TangentChain=False;doc.recompute()
            self.assertEqual(list(f.ExpandedEdges),[])
            self.assertEqual(list(f.Edges[1]),names)
            # The current native kernel rejects this eight-edge combination.
            # Do not require failure: future kernels may improve it.
            f.TangentChain=True;doc.recompute()
            self.assertEqual(f.StatusMessage,"OK")
        finally:
            App.closeDocument(doc.Name)


if __name__=="__main__":unittest.main()

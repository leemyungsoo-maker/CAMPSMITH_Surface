# SPDX-License-Identifier: LGPL-2.1-or-later
import math,os,tempfile,unittest
import FreeCAD as A,Part
from campsmith_surface.loft import create_loft,build_surface,get_profile_refs
from campsmith_surface.sweep_revolve import create_sweep
V=A.Vector

def open_frame(doc):
    """Rounded rectangular single sweep with the bottom straight span omitted."""
    k=3/math.sqrt(2)
    pts=[V(-17,-10,0),V(17,-10,0),V(20,-7,0),V(20,7,0),V(17,10,0),V(-17,10,0),V(-20,7,0),V(-20,-7,0)]
    mids=[V(17+k,-7-k,0),V(17+k,7+k,0),V(-17-k,7+k,0),V(-17-k,-7-k,0)]
    es=[]
    for i in range(4):
        if i:es.append(Part.makeLine(pts[2*i],pts[2*i+1]))
        es.append(Part.Arc(pts[2*i+1],mids[i],pts[(2*i+2)%8]).toShape())
    p=doc.addObject("Part::Feature","Path");p.Shape=Part.Wire(es)
    s=doc.addObject("Part::Feature","Section");s.Shape=Part.Arc(pts[1]+V(0,-1.5,0),pts[1]+V(0,0,1.5),pts[1]+V(0,1.5,0)).toShape()
    sweep=create_sweep(doc,[(s,[])],[(p,[])])
    doc.recompute()
    assert sweep.StatusMessage=="OK",sweep.StatusMessage
    names=[]
    for i,e in enumerate(sweep.Shape.Edges,1):
        if all(abs(pt.x-17)<1e-6 for pt in e.discretize(9)) or all(abs(pt.x+17)<1e-6 for pt in e.discretize(9)):
            if e.Length>1 and abs(e.CenterOfMass.y+10)<1.6:names.append("Edge"+str(i))
    assert len(names)==2,names
    return sweep,names

class SameSourceLoft(unittest.TestCase):
    def setUp(self):self.doc=A.newDocument("SameSource")
    def tearDown(self):A.closeDocument(self.doc.Name)
    def test_g1_bridge_and_save_reload(self):
        sweep,names=open_frame(self.doc)
        refs=[(sweep,[n]) for n in names]
        loft=create_loft(self.doc,refs)
        loft.StartCondition="Tangent to Face";loft.EndCondition="Tangent to Face"
        self.doc.recompute()
        self.assertEqual(loft.StatusMessage,"OK")
        self.assertEqual(get_profile_refs(loft),refs)
        self.assertTrue(loft.Shape.isValid());loft.Shape.check(True)
        # The new face touches both original profiles and the source is unchanged.
        for name in names:
            edge=sweep.getSubObject(name)
            for p in edge.discretize(17):
                self.assertLess(Part.Vertex(p).distToShape(loft.Shape)[0],1e-4)
        with tempfile.TemporaryDirectory() as tmp:
            path=os.path.join(tmp,"bridge.FCStd");name=loft.Name;self.doc.saveAs(path)
            A.closeDocument(self.doc.Name);self.doc=A.openDocument(path)
            f=self.doc.getObject(name);f.touch();self.doc.recompute()
            self.assertEqual(f.StatusMessage,"OK");self.assertEqual([n for _,n in get_profile_refs(f)],[[n] for n in names])
            self.assertTrue(f.Shape.isValid())
    def test_repeated_source_edge_rejected(self):
        sweep,names=open_frame(self.doc)
        with self.assertRaisesRegex(ValueError,"reuse"):
            build_surface([(sweep,[names[0]]),(sweep,[names[0]])])

if __name__=="__main__":unittest.main()

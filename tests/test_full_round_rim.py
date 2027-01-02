# SPDX-License-Identifier: LGPL-2.1-or-later
import math
import unittest
import FreeCAD as App
import Part
from campsmith_surface.full_round import _selected_faces, _size
from campsmith_surface.full_round_rim import capsule_rim
from campsmith_surface.stitch import stitch_shapes

V=App.Vector


def capsule_edges(length,r,z=0):
    a,b,c,d=V(0,r,z),V(length,r,z),V(length,-r,z),V(0,-r,z)
    e=V(length+r*math.cos(.15),r*math.sin(.15),z)
    return [Part.makeLine(a,b),
            Part.Arc(b,V(length+r*math.cos((math.pi/2+.15)/2),
                         r*math.sin((math.pi/2+.15)/2),z),e).toShape(),
            Part.Arc(e,V(length+r*math.cos((.15-math.pi/2)/2),
                         r*math.sin((.15-math.pi/2)/2),z),c).toShape(),
            Part.makeLine(c,d),Part.Arc(d,V(-r,0,z),a).toShape()]


def fixture(length,major,radius,depth,rotate=False):
    inner=capsule_edges(length,major-radius)
    outer=capsule_edges(length,major+radius)
    faces=[]
    for e,f in zip(inner,outer):
        band=Part.makeRuledSurface(e,f)
        faces.extend([band, e.extrude(V(0,0,-depth)).Faces[0],
                      f.extrude(V(0,0,-depth)).Faces[0]])
        bottom=band.copy()
        bottom.translate(V(0,0,-depth))
        faces.append(bottom)
    # Preserve separate rim and wall faces, as on the loft/offset input.
    source,free,_=stitch_shapes(faces,1e-5)
    assert free==0 and source.isValid()
    names=["Edge%d"%(i+1) for i,e in enumerate(source.Edges)
           if abs(e.Length-length)<1e-6 and
           abs(e.CenterOfMass.z)<1e-6 and e.CenterOfMass.y>0]
    assert len(names)==2,names
    if rotate:
        source.rotate(V(),V(1,2,3),31)
        source.translate(V(13,-4,22))
    return source,names


class CapsuleRoundTests(unittest.TestCase):
    def test_rim_multiple_scales_and_orientations(self):
        for length,major,radius,depth,rotated in [(70,16,1,20,False),(32,7,1.75,9,True)]:
            with self.subTest(length=length,rotated=rotated):
                source,names=fixture(length,major,radius,depth,rotated)
                edges,middle,sides=_selected_faces(source,names)
                before=source.Volume
                r,convex=_size(edges,middle,sides)
                self.assertTrue(convex)
                self.assertAlmostEqual(r,radius,places=6)
                result=capsule_rim(source,middle,r)
                self.assertEqual(result.ShapeType,"Solid")
                self.assertTrue(result.isValid())
                result.check(True)
                self.assertAlmostEqual(source.Volume,before,places=7)
                loss=(2*length+2*math.pi*major)*radius**2*(2-math.pi/2)
                self.assertAlmostEqual(before-result.Volume,loss,places=4)
                self.assertTrue(result.isClosed())


if __name__=="__main__":
    unittest.main()

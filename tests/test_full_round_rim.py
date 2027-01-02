# SPDX-License-Identifier: LGPL-2.1-or-later
import math
import os
import unittest
import FreeCAD as App
import Part
from campsmith_surface.full_round import _selected_faces, _size, full_round_shape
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


def circular_fixture(major,radius,depth):
    angles=(0.,.65,2.5,3.78,5.61,2*math.pi)
    def edges(r):
        def p(t):return V(r*math.cos(t),r*math.sin(t),0)
        return [Part.Arc(p(a),p((a+b)/2),p(b)).toShape()
                for a,b in zip(angles,angles[1:])]
    faces=[]
    for a,b in zip(edges(major-radius),edges(major+radius)):
        band=Part.makeRuledSurface(a,b)
        bottom=band.copy();bottom.translate(V(0,0,-depth))
        faces.extend([band,bottom,a.extrude(V(0,0,-depth)).Faces[0],
                      b.extrude(V(0,0,-depth)).Faces[0]])
    source,free,_=stitch_shapes(faces,1e-5)
    assert free==0 and source.isValid()
    return source


def circular_pair(source,z):
    for f in source.Faces:
        if not (abs(f.BoundBox.ZMin-z)<1e-6 and abs(f.BoundBox.ZMax-z)<1e-6):
            continue
        selected=[e for e in f.Edges if e.Length>3 and len([v for v in e.Vertexes])==2
                  and e.Length-(e.Vertexes[0].Point-e.Vertexes[1].Point).Length>1e-5]
        if len(selected)==2:
            return ["Edge%d"%(i+1) for i,e in enumerate(source.Edges)
                    if any(e.isSame(g) for g in selected)]
    raise ValueError("No pair of circular rim edges.")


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


    def test_segmented_circle_round_both_ends(self):
        major,radius,depth=16.,1.,20.
        source=circular_fixture(major,radius,depth)
        for z in (0.,-depth):
            before=source.Volume
            names=circular_pair(source,z)
            e,mid,sides=_selected_faces(source,names)
            r,convex=_size(e,mid,sides)
            self.assertTrue(convex);self.assertAlmostEqual(r,radius,places=6)
            result=capsule_rim(source,mid,r)
            result.check(True)
            self.assertTrue(result.isValid() and result.isClosed())
            self.assertEqual(len(result.Solids),1)
            self.assertAlmostEqual(before-result.Volume,2*math.pi*major*radius**2*(2-math.pi/2),places=5)
            source=result
        self.assertEqual(sum(isinstance(f.Surface,Part.Toroid) for f in source.Faces),10)

    @unittest.skipUnless(os.environ.get("CAMPSMITH_OFFSET_TEST_FILE"),"Optional private offset regression model")
    def test_user_offset_both_ends(self):
        from campsmith_surface.loft import _world_shape
        doc=App.openDocument(os.environ["CAMPSMITH_OFFSET_TEST_FILE"])
        try:
            source=_world_shape(doc.Campsmith3DOffset,"")
            first,r1=full_round_shape(source,["Edge61","Edge37"])
            second,r2=full_round_shape(first,circular_pair(first,0.))
            for shape,r in ((first,r1),(second,r2)):
                self.assertAlmostEqual(r,1.,places=6)
                self.assertEqual(len(shape.Solids),1)
                self.assertTrue(shape.isValid() and shape.isClosed())
                shape.check(True)
            self.assertAlmostEqual(first.Volume-second.Volume,2*math.pi*16*(2-math.pi/2),places=2)
            self.assertEqual(sum(isinstance(f.Surface,Part.Toroid) for f in second.Faces),8)
        finally:
            App.closeDocument(doc.Name)


if __name__=="__main__":
    unittest.main()

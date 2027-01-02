# SPDX-License-Identifier: LGPL-2.1-or-later
"""Synthetic crossing profile and straight centerline regression cases."""
import unittest,math
import FreeCAD as A,Part
from campsmith_surface.cross_profile import crossing_profile_filling
from campsmith_surface.multi_profile import multi_profile_filling
from campsmith_surface.guided_region import guided_region_filling,automatic_center_guide
from campsmith_surface.patch import constrained_filling,_check_tangent
from campsmith_surface.end_conditions import distance
V=A.Vector

def arc(a,b,c):return Part.Arc(a,b,c).toShape()


def three_arc_chain(width,depth,axis):
    # Two unknown radii, matching the requested rim half-width and center
    # depth. Arc tangents meet exactly; the initial 95° heading backtracks.
    from math import sin,cos,radians
    a=sin(radians(95))-sin(radians(15));b=sin(radians(15))
    c=cos(radians(15))-cos(radians(95));d=1-cos(radians(15))
    r=(width*d-depth*b)/(a*d-b*c);s=(a*depth-c*width)/(a*d-b*c)
    def step(p,r,a,b):
        a,b=radians(a),radians(b)
        return p+axis*(r*(sin(b)-sin(a)))+V(0,0,r*(cos(a)-cos(b)))
    p=-axis*width;edges=[]
    for r,a,b in ((r,-95,-15),(s,-15,15),(r,15,95)):
        mid=step(p,r,a,(a+b)/2);q=step(p,r,a,b);edges.append(arc(p,mid,q));p=q
    return edges


class CrossAndGuidedTests(unittest.TestCase):
    def verify(self,face,edges):
        self.assertIsNotNone(face);self.assertTrue(face.isValid());face.check(True)
        self.assertLessEqual(face.getTolerance(1),1e-4)
        for e in edges:
            self.assertLessEqual(max(distance(p,face) for p in e.discretize(65)),1e-4)
    def test_two_tangent_arc_chains_on_ellipse(self):
        rim=Part.Ellipse(V(),18,13).toShape()
        a=three_arc_chain(18,10,V(1,0,0));b=three_arc_chain(13,10,V(0,1,0))
        face=constrained_filling(Part.Wire([rim]),[rim],[None],[0],a+b)
        self.verify(face,[rim]+a+b)
    def test_cross_chain_gap_is_rejected(self):
        rim=Part.Ellipse(V(),18,13).toShape()
        a=three_arc_chain(18,10,V(1,0,0));b=three_arc_chain(13,10.02,V(0,1,0))
        with self.assertRaisesRegex(ValueError,"gap 0.02"):
            crossing_profile_filling([rim],a+b)
    def test_three_composite_chords_with_offset_section(self):
        # Synthetic ellipse and three crossing, tangent-connected profiles.
        # The offset profile is independently shaped, not a copy of user data.
        rim=Part.Ellipse(V(),18,13).toShape()
        a=three_arc_chain(18,10,V(1,0,0));b=three_arc_chain(13,10,V(0,1,0))
        offset=8.
        e=next(e for e in a if e.valueAt(e.FirstParameter).x<offset<e.valueAt(e.LastParameter).x)
        lo,hi=e.FirstParameter,e.LastParameter
        for _ in range(54):
            mid=(lo+hi)/2
            if e.valueAt(mid).x<offset:lo=mid
            else:hi=mid
        depth=-e.valueAt((lo+hi)/2).z
        width=13*math.sqrt(1-(offset/18)**2)
        def transverse(depth):
            result=three_arc_chain(width,depth,V(0,1,0))
            for edge in result:edge.translate(V(offset,0,0))
            return result
        c=transverse(depth)
        face=constrained_filling(Part.Wire([rim]),[rim],[None],[0],a+b+c)
        self.verify(face,[rim]+a+b+c)
        with self.assertRaisesRegex(ValueError,"Internal curve chains do not meet at their crossing"):
            multi_profile_filling([rim],a+b+transverse(depth+.02))
    def test_straight_guide_seven_edge_region(self):
        r,R,y=6.,18.,-48.;c=math.sqrt(.5)
        startL=V(-r,y,0);startR=V(r,y,0);startC=V(0,y,r)
        a=arc(startL,V(-r*c,y,r*c),startC)
        b=arc(startC,V(r*c,y,r*c),startR)
        outerL=V(-(R+r)*c,-(R+r)*c,0);outerR=V((R+r)*c,-(R+r)*c,0)
        topL=V(-R*c,-R*c,r);topR=V(R*c,-R*c,r)
        endC=V(0,-R,r)
        eL=arc(outerL,V(-(R+r*c)*c,-(R+r*c)*c,r*c),topL)
        eR=arc(topR,V((R+r*c)*c,-(R+r*c)*c,r*c),outerR)
        mid=arc(topL,endC,topR)
        def rail(p,q,sign):
            b=Part.BezierCurve();b.setPoles([p,p+V(0,10,0),q+V(-sign*4,-7,0),q]);return b.toShape()
        left=rail(startL,outerL,-1);right=rail(startR,outerR,1)
        g=Part.makeLine(startC,endC)
        edges=[right,left,a,b,eL,mid,eR]
        supports=[None,None,a.extrude(V(0,-10,0)).Faces[0],b.extrude(V(0,-10,0)).Faces[0],None,None,None]
        inferred=automatic_center_guide(edges,[right,left],supports,[0]*7)
        self.assertIsNotNone(inferred)
        self.assertLessEqual(max(distance(p,g) for p in inferred.discretize(17)),1e-7)
        # Different actual rails must not receive an artificial symmetry ridge.
        asymmetric=rail(startR,outerR,-1)
        self.assertIsNone(automatic_center_guide([asymmetric]+edges[1:],
                          [asymmetric,left],supports,[0]*7))
        for orders in ([0]*7,[0,0,1,1,0,0,0]):
            f=guided_region_filling(edges,[g],supports,orders)
            self.verify(f,edges+[g])
            for e,s,o in zip(edges,supports,orders):
                if o:_check_tangent(f,e,s)
            for i in range(71):
                u=i/70
                for j in range(71):
                    v=j/70
                    if v<=min(1,.7+u*.3/.16,.7+(1-u)*.3/.16):
                        self.assertLessEqual(f.Surface.value(u,v).z,r+.001)

if __name__=="__main__":unittest.main()

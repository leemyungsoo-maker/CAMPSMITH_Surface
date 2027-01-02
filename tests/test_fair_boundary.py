# SPDX-License-Identifier: LGPL-2.1-or-later
"""The physical-grid oscillation metric detects artificial graph ripples."""
import math
import unittest
import FreeCAD as App
import Part
import numpy as np
from campsmith_surface.fair_boundary import graph_variation

class FairBoundaryTests(unittest.TestCase):
    def test_graph_variation_distinguishes_plane_and_repeated_waves(self):
        plane=Part.makePlane(10,10)
        edges=plane.Edges
        supports=[plane]*4
        def surface(amplitude):
            n=12;p=3;knots=np.linspace(0,1,n-p+1)
            mult=[p+1]+[1]*(len(knots)-2)+[p+1]
            k=np.repeat(knots,mult)
            g=[sum(k[i+1:i+p+1])/p for i in range(n)]
            # Extend the graph beyond the trimmed planar rectangle, as
            # the actual precise-boundary height field does.
            poles=[[App.Vector(12*i-1,12*j-1,
                              amplitude*math.sin(6*math.pi*i)*math.sin(4*math.pi*j))
                    for j in g] for i in g]
            s=Part.BSplineSurface()
            s.buildFromPolesMultsKnots(poles,mult,mult,knots.tolist(),knots.tolist(),False,False,p,p)
            return s
        flat=graph_variation(surface(0.),edges,supports,[1]*4)
        wave=graph_variation(surface(.08),edges,supports,[1]*4)
        self.assertIsNotNone(flat)
        self.assertIsNotNone(wave)
        self.assertLess(flat[0],1e-8)
        self.assertGreater(wave[0],.001)
        self.assertGreater(wave[1],flat[1]*100)

if __name__=="__main__":unittest.main()

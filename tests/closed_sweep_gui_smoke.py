# SPDX-License-Identifier: LGPL-2.1-or-later
"""Closed rounded path and open profile picked through the actual GUI observer."""
import math
import FreeCAD as App,FreeCADGui as Gui,Part,Sketcher
Gui.showMainWindow()
from campsmith_surface.sweep_revolve import create_sweep
from campsmith_surface.sweep_revolve_gui import SurfaceMotionPanel
V=App.Vector
doc=App.newDocument("ClosedSweepGui")
try:
    k=3/math.sqrt(2)
    pts=[V(-17,-10,0),V(17,-10,0),V(20,-7,0),V(20,7,0),V(17,10,0),V(-17,10,0),V(-20,7,0),V(-20,-7,0)]
    mids=[V(17+k,-7-k,0),V(17+k,7+k,0),V(-17-k,7+k,0),V(-17-k,-7-k,0)]
    path=doc.addObject("Sketcher::SketchObject","Sketch")
    for i in range(4):
        path.addGeometry(Part.LineSegment(pts[2*i],pts[2*i+1]),False)
        path.addGeometry(Part.Arc(pts[2*i+1],mids[i],pts[(2*i+2)%8]),False)
    profile=doc.addObject("Sketcher::SketchObject","Sketch")
    profile.addGeometry(Part.Arc(V(0,0,0),V(2,.5,0),V(3,2,0)),False)
    profile.addGeometry(Part.Arc(V(3,2,0),V(4,3.5,0),V(6,4,0)),False)
    profile.Placement=App.Placement(V(20,0,0),App.Rotation(V(1,0,0),90))
    doc.recompute()
    o=create_sweep(doc);p=SurfaceMotionPanel(o,"Sweep");p.chain.setChecked(True)
    Gui.Selection.clearSelection();Gui.Selection.addSelection(profile,"Edge1")
    p.pick_buttons["Profile"].click()
    assert p.inputs.role is None and len(p.refs["Profile"][0][1])==2
    Gui.Selection.clearSelection();p.pick_buttons["Path"].click()
    assert p.inputs.role=="Path"
    Gui.Selection.addSelection(path,"Edge3")
    assert p.inputs.role is None and len(p.refs["Path"][0][1])==8
    assert p.valid and o.StatusMessage=="OK",p.status.text()
    assert not o.Shape.Solids
    p.reverse.setChecked(True)
    assert p.valid and o.StatusMessage=="OK",p.status.text()
    p.cleanup()
    print("Closed rounded rectangle + open two-arc profile GUI smoke passed in both path directions.")
finally:
    App.closeDocument(doc.Name)

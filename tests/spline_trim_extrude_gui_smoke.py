# SPDX-License-Identifier: LGPL-2.1-or-later
"""Native selection observer: projected spline -> trim region list -> face extrude."""
import FreeCAD as App,FreeCADGui as Gui,Part,Sketcher
Gui.showMainWindow()
from campsmith_surface.trim_project import create_projection,create_trim
from campsmith_surface.trim_project_gui import TrimPanel
from campsmith_surface.extrude import create_extrude
from campsmith_surface.extrude_gui import ExtrudePanel
V=App.Vector
doc=App.newDocument("SplineTrimExtrudeGui")
try:
    surf=Part.BSplineSurface()
    surf.interpolate([[V(x,y,.035*(x-10)**2+.01*(y-10)**2+.02*(x-10)*(y-10))
                       for y in (0,5,10,15,20)] for x in (0,5,10,15,20)])
    source=doc.addObject("Part::Feature","CurvedSurface");source.Shape=surf.toShape()
    sketch=doc.addObject("Sketcher::SketchObject","Sketch")
    c=Part.BSplineCurve();c.interpolate([V(x,y,0) for x,y in [(3,5),(6,3),(12,4),(15,9),(12,14),(5,11)]],PeriodicFlag=True)
    sketch.addGeometry(c,False);sketch.Placement.Base=V(0,0,20)
    proj=create_projection(doc,[(sketch,[])],[(source,[])]);doc.recompute()
    assert proj.StatusMessage=="OK"
    trim=create_trim(doc);p=TrimPanel(trim);p.mode.setCurrentText("Curves on surface")
    Gui.Selection.clearSelection();Gui.Selection.addSelection(source,"Face1");p.source_button.click()
    assert trim.Source==source
    Gui.Selection.clearSelection();p.tools_button.click();assert p.inputs.role=="tools"
    Gui.Selection.addSelection(proj,"Edge1")
    assert p.inputs.role is None and len(p.parts)==2 and p.region_list.count()==2,p.status.text()
    p.set_region(min(range(len(p.parts)),key=lambda i:p.parts[i].Area),True)
    assert p.valid
    p.cleanup();trim.touch();doc.recompute();assert trim.StatusMessage=="OK"
    assert len(trim.Shape.Faces)==1
    e=create_extrude(doc);p=ExtrudePanel(e)
    Gui.Selection.clearSelection();Gui.Selection.addSelection(trim,"Face1");p.add_button.click()
    assert p.refs==[(trim,["Face1"])] and p.inputs.role is None and p.valid,p.status.text()
    assert "center normal" in p.status.text() and not p.taper.isEnabled(),p.status.text()
    p.reverse.setChecked(True)
    assert p.valid and e.Reversed,p.status.text()
    p.reverse.setChecked(False)
    assert p.valid and not e.Reversed,p.status.text()
    p.direction.setCurrentText("Z")
    assert p.valid and not p.taper.isEnabled() and len(e.Shape.Faces)==1,p.status.text()
    assert len(p.preview_refs())==1
    p.clear()
    Gui.Selection.clearSelection();p.add_button.click()
    Gui.Selection.addSelection(trim,"Edge1")
    assert p.valid and len(e.Shape.Faces)==1 and p.inputs.role is None,p.status.text()
    p.cleanup()
    # A separate actual Trim feature keeps the outside instead, leaving
    # only the curved opening's edge for the extrusion input.
    outside=create_trim(doc);outside.ToolType="Curves on surface";outside.Source=source;outside.Tools=[(proj,["Edge1"])]
    u0,u1,v0,v1=source.Shape.ParameterRange
    outside.KeepPoints=[source.Shape.valueAt(u0+(u1-u0)*.02,v0+(v1-v0)*.02)]
    doc.recompute();assert outside.StatusMessage=="OK"
    hole=next(w for w in outside.Shape.Wires if not w.isSame(outside.Shape.OuterWire))
    name=next("Edge"+str(i+1) for i,edge in enumerate(outside.Shape.Edges) if edge.isSame(hole.Edges[0]))
    e=create_extrude(doc);p=ExtrudePanel(e)
    Gui.Selection.clearSelection();Gui.Selection.addSelection(outside,name);p.add_button.click()
    assert p.refs==[(outside,[name])] and p.valid and not p.taper.isEnabled(),p.status.text()
    assert "center normal" in p.status.text()
    p.reverse.setChecked(True);assert p.valid and e.Reversed,p.status.text()
    p.cleanup()
    print("Spline Projected Curve -> Trim region picker -> Face/Edge and curved hole Normal Extrude GUI smoke passed.")
finally:
    App.closeDocument(doc.Name)

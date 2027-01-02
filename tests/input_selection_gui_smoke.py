# SPDX-License-Identifier: LGPL-2.1-or-later
"""Native FreeCAD GUI selection observer smoke test (offscreen, no mouse)."""
import FreeCAD as App, FreeCADGui as Gui, Part
Gui.showMainWindow()
from campsmith_surface.trim_project import create_trim
from campsmith_surface.trim_project_gui import TrimPanel
from campsmith_surface.edit import create_fillet
from campsmith_surface.edit_gui import EditPanel
from campsmith_surface.gui import QtWidgets

doc=App.newDocument("InputSelectionGui")
try:
    def feature(name,shape):
        o=doc.addObject("Part::Feature",name);o.Shape=shape;return o
    source=feature("TrimSource",Part.makePlane(10,10))
    tool=feature("TrimTool",Part.makePlane(10,10,App.Vector(4,0,0),App.Vector(1,0,0)))
    box=feature("FilletSource",Part.makeBox(20,4,10))
    doc.recompute()
    t=create_trim(doc);p=TrimPanel(t);p.mode.setCurrentText("Surface / Datum")
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(source,"Face1")
    assert t.Source is None,"idle input must never register"
    p.source_button.click()
    assert t.Source==source and p.inputs.role is None
    Gui.Selection.clearSelection()
    p.tools_button.click()
    assert p.inputs.role=="tools"
    if hasattr(t.ViewObject,"Selectable"):assert not t.ViewObject.Selectable
    Gui.Selection.addSelection(tool,"Face1")
    assert p.inputs.role is None and len(t.Tools)==1 and len(p.parts)==2,p.status.text()
    if hasattr(t.ViewObject,"Selectable"):assert t.ViewObject.Selectable
    p.cleanup()
    Gui.Selection.clearSelection()
    # Ctrl-held multi-edge full round must not hide the source until the
    # last accepted pick; native selection observer triggers the handlers.
    f=create_fillet(doc);p=EditPanel(f,"Fillet")
    p.mode.setCurrentText("Full Round")
    names=["Edge%d"%(i+1) for i,e in enumerate(box.Shape.Edges)
           if abs(e.Length-20)<1e-7 and abs(e.CenterOfMass.z-10)<1e-7]
    p.pick_button.click()
    p.inputs.ctrl_held=lambda:True
    Gui.Selection.addSelection(box,names[0])
    assert p.inputs.role=="source" and box.ViewObject.Visibility and not f.ViewObject.Visibility
    p.inputs.ctrl_held=lambda:False
    Gui.Selection.addSelection(box,names[1])
    assert p.inputs.role is None and p.valid,p.status.text()
    assert len(f.Edges[1])==2 and not box.ViewObject.Visibility and f.ViewObject.Visibility
    p.cleanup()
    print("Native GUI observer: idle, preselected input, armed input and Ctrl Full Round passed.")
finally:
    if App.ActiveDocument:App.closeDocument(doc.Name)

# SPDX-License-Identifier: LGPL-2.1-or-later
"""Exercise independent command registration, input picking and task panels."""
import runpy
from pathlib import Path
import FreeCAD as App, FreeCADGui as Gui, Part
Gui.showMainWindow()
from campsmith_surface import wall_gui
from campsmith_surface.gui import QtWidgets

runpy.run_path(str(Path(__file__).resolve().parents[1]/"InitGui.py"),
               init_globals={"Workbench":Gui.Workbench})
Gui.activateWorkbench("CampsmithSurfaceWorkbench")
assert Gui.activeWorkbench().name()=="CampsmithSurfaceWorkbench"
assert {"CampsmithSurface_Offset","CampsmithSurface_Thickness"} <= set(Gui.listCommands())

doc=App.newDocument("IndependentWallSmoke")
doc.UndoMode=1
plate=doc.addObject("Part::Feature","Plate");plate.Shape=Part.makePlane(10,10)
box=doc.addObject("Part::Feature","Box");box.Shape=Part.makeBox(10,12,15)
doc.recompute()
panels=[]
original_panel=wall_gui.WallTaskPanel
def capture_panel(obj,kind):
    panel=original_panel(obj,kind);panels.append(panel);return panel
wall_gui.WallTaskPanel=capture_panel
try:
    Gui.Selection.clearSelection();Gui.runCommand("CampsmithSurface_Offset",0)
    assert Gui.Control.activeDialog() and len(panels)==1
    p=panels[-1]
    assert p.ref is None and p.inputs.role is None
    Gui.Selection.addSelection(plate)
    assert p.ref is None
    p.pick_button.click()
    assert p.ref==(plate,[]) and p.inputs.role is None and p.dirty
    p.fill.setChecked(True);p.hide.setChecked(False);p.refresh()
    assert p.valid,p.status.text()
    assert abs(p.obj.Shape.Volume-100)<1e-5 and not plate.ViewObject.Visibility
    off=p.obj.Name
    assert p.accept() and plate.ViewObject.Visibility
    assert not Gui.Control.activeDialog()
    assert doc.getObject(off).TypeId=="Part::FeaturePython"

    Gui.Selection.clearSelection();Gui.runCommand("CampsmithSurface_Thickness",0)
    assert Gui.Control.activeDialog() and len(panels)==2
    p=panels[-1]
    p.pick_button.click();assert p.inputs.role=="source"
    p.inputs.ctrl_held=lambda:True;Gui.Selection.addSelection(box,"Face5")
    assert p.inputs.role=="source" and p.ref==(box,["Face5"])
    p.inputs.ctrl_held=lambda:False;Gui.Selection.addSelection(box,"Face6")
    assert p.inputs.role is None and p.ref==(box,["Face5","Face6"]) and p.dirty
    assert box.ViewObject.Visibility and not p.obj.ViewObject.Visibility
    p.amount.setValue(-1);p.refresh()
    assert p.valid,p.status.text()
    th=p.obj.Name
    assert p.accept() and not box.ViewObject.Visibility
    assert doc.getObject(th).TypeId=="Part::FeaturePython"
    assert not Gui.Control.activeDialog()

    f=doc.getObject(th)
    assert f.ViewObject.Proxy.doubleClicked(f.ViewObject)
    p=panels[-1];assert p.obj==f
    p.amount.setValue(-.5);p.refresh();assert p.valid,p.status.text()
    p.reject();assert abs(f.Value.Value+1)<1e-7
    assert not box.ViewObject.Visibility
    assert all(o.TypeId not in ("Part::Thickness","Part::Offset") for o in doc.Objects)
    print("Independent wall GUI smoke passed: commands, selection, fill, multiple openings, source retention and edit rollback.")
finally:
    wall_gui.WallTaskPanel=original_panel
    if Gui.Control.activeDialog():Gui.Control.closeDialog()
    App.closeDocument(doc.Name)

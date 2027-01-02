# SPDX-License-Identifier: LGPL-2.1-or-later
"""Exercise independent command registration, input picking and task panels."""
import runpy
from pathlib import Path
import FreeCAD as App, FreeCADGui as Gui, Part
Gui.showMainWindow()
from campsmith_surface import wall_gui
from campsmith_surface.gui import QtCore,QtWidgets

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

def wait_preview():
    loop=QtCore.QEventLoop()
    QtCore.QTimer.singleShot(350,loop.quit)
    (loop.exec if hasattr(loop,"exec") else loop.exec_)()

try:
    Gui.Selection.clearSelection();Gui.runCommand("CampsmithSurface_Offset",0)
    assert Gui.Control.activeDialog() and len(panels)==1
    p=panels[-1]
    assert p.ref is None and p.inputs.role is None and p.status.is_error
    Gui.Selection.addSelection(plate)
    assert p.ref is None
    p.pick_button.click()
    assert p.ref==(plate,[]) and p.inputs.role is None and p.dirty
    assert p.face_list.count()==1 and p.face_list.item(0).text()=="Face1"
    assert p.auto_preview.isChecked() and p.preview_timer.isActive()
    wait_preview();assert p.valid and not p.dirty and p.obj.ViewObject.Visibility,p.status.text()
    assert not p.status.is_error and not p.status.styleSheet()
    p.amount.setValue(1.5);p.amount.setValue(2)
    wait_preview();assert p.valid and abs(p.obj.Value.Value-2)<1e-7,p.status.text()
    p.auto_preview.setChecked(False);p.amount.setValue(3)
    wait_preview();assert p.dirty and not p.preview_timer.isActive() and abs(p.obj.Value.Value-2)<1e-7
    p.preview_button.click();assert p.valid and abs(p.obj.Value.Value-3)<1e-7
    p.amount.setValue(1)
    p.fill.setChecked(True);p.hide.setChecked(False);p.auto_preview.setChecked(True)
    wait_preview()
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
    assert not p.preview_timer.isActive()
    wait_preview();assert not p.valid and p.dirty
    p.inputs.ctrl_held=lambda:False;Gui.Selection.addSelection(box,"Face6")
    assert p.inputs.role is None and p.ref==(box,["Face5","Face6"]) and p.dirty
    assert box.ViewObject.Visibility and not p.obj.ViewObject.Visibility
    p.amount.setValue(-1);wait_preview()
    assert p.valid,p.status.text()
    th=p.obj.Name
    assert p.accept() and not box.ViewObject.Visibility
    assert doc.getObject(th).TypeId=="Part::FeaturePython"
    assert not Gui.Control.activeDialog()

    f=doc.getObject(th)
    assert f.ViewObject.Proxy.doubleClicked(f.ViewObject)
    p=panels[-1];assert p.obj==f
    p.amount.setValue(-.5);wait_preview();assert p.valid,p.status.text()
    p.reject();assert abs(f.Value.Value+1)<1e-7
    assert not box.ViewObject.Visibility
    assert all(o.TypeId not in ("Part::Thickness","Part::Offset") for o in doc.Objects)
    from campsmith_surface.stitch import create_stitch
    other=doc.addObject("Part::Feature","OtherPlate");other.Shape=Part.makePlane(10,10,App.Vector(10,0,0))
    stitch=create_stitch(doc,[plate,other]);doc.recompute()
    Gui.Selection.clearSelection();Gui.Selection.addSelection(stitch)
    Gui.runCommand("CampsmithSurface_Offset",0)
    p=panels[-1]
    assert p.ref==(stitch,[]) and p.displayed_faces()==["Face1","Face2"]
    assert p.face_list.count()==2
    assert "Whole source" in p.selection_hint.text()
    wait_preview();assert p.valid and len(p.obj.Shape.Faces)==2
    assert p.obj.Source[0]==stitch and not any(p.obj.Source[1])
    p.face_list.item(0).setSelected(True);p.remove_button.click()
    assert p.ref==(stitch,["Face2"]) and p.face_list.count()==1
    p.face_list.item(0).setSelected(True);p.remove_button.click()
    assert p.ref is None and p.face_list.count()==0
    # Reject while a recalculation is queued; closing destroys the Qt timer.
    Gui.Selection.clearSelection();Gui.Selection.addSelection(stitch)
    p.pick_button.click()
    assert p.preview_timer.isActive()
    pending_name=p.obj.Name
    p.reject()
    wait_preview();assert doc.getObject(pending_name) is None and not Gui.Control.activeDialog()
    # A solid selected for Thickness is a source, not an opening list.
    box.ViewObject.Visibility=True
    Gui.Selection.clearSelection();Gui.Selection.addSelection(box)
    Gui.runCommand("CampsmithSurface_Thickness",0)
    p=panels[-1]
    assert p.ref==(box,[]) and p.face_list.count()==0 and not p.valid
    p.refresh();assert not p.valid and "openings" in p.status.text() and p.status.is_error
    p.reject()
    print("Independent wall GUI smoke passed: commands, selection, fill, multiple openings, source retention, edit rollback, automatic debounced preview and manual toggle.")
finally:
    wall_gui.WallTaskPanel=original_panel
    if Gui.Control.activeDialog():Gui.Control.closeDialog()
    App.closeDocument(doc.Name)

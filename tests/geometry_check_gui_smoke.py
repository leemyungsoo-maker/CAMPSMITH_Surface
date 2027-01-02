# SPDX-License-Identifier: LGPL-2.1-or-later
"""Offscreen FreeCAD GUI tests for inspection-only and explicit detached copies."""
import runpy
from pathlib import Path
import FreeCAD as App
import FreeCADGui as Gui
import Part

Gui.showMainWindow()
from campsmith_surface.gui import QtWidgets
from campsmith_surface.geometry_check_gui import GeometryCheckCommand, CheckSourcePanel
from campsmith_surface import geometry_check_gui

runpy.run_path(str(Path(__file__).resolve().parents[1]/"InitGui.py"),
               init_globals={"Workbench":Gui.Workbench})
Gui.activateWorkbench("CampsmithSurfaceWorkbench")
doc=App.newDocument("CheckGui")
doc.UndoMode=1
panels=[]
def capture_panel(doc,command):
    panel=CheckSourcePanel(doc,command)
    panels.append(panel)
    return panel
geometry_check_gui.CheckSourcePanel=capture_panel
try:
    source=doc.addObject("Part::Feature","Box");source.Shape=Part.makeBox(10,20,30)
    surface=doc.addObject("Part::Feature","Plane");surface.Shape=Part.makePlane(10,20)
    doc.recompute()
    cmd=GeometryCheckCommand()
    assert cmd.IsActive()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(source,"Face1")
    cmd.Activated()
    panel=panels[-1]
    assert Gui.Control.activeDialog() and panel.source==source
    assert panel.report.kind=="Solid" and len(doc.Objects)==2 and source.ViewObject.Visibility
    assert panel.copy_button.isEnabled()
    panel.check_button.click()
    assert len(doc.Objects)==2 and source.ViewObject.Visibility
    panel.copy_button.click()
    copy=doc.getObject("CheckedSolid")
    assert copy and copy.Shape.isValid() and copy.OutList==[]
    assert not source.ViewObject.Visibility and copy.ViewObject.Visibility
    assert Gui.Selection.getSelection()==[copy]
    assert "Independent copy created" in panel.status.text()
    assert Gui.Control.activeDialog()
    # Actual Close button closes the panel without making another copy.
    QtWidgets.QApplication.processEvents()
    closed=False
    for buttons in Gui.getMainWindow().findChildren(QtWidgets.QDialogButtonBox):
        close=buttons.button(QtWidgets.QDialogButtonBox.Close)
        if close and close.isVisible():
            close.click();closed=True;break
    QtWidgets.QApplication.processEvents()
    assert closed and not Gui.Control.activeDialog()
    assert len(doc.Objects)==3
    doc.undo();doc.recompute()
    assert doc.getObject("CheckedSolid") is None and source.ViewObject.Visibility

    Gui.Selection.clearSelection()
    cmd.Activated()
    panel=panels[-1]
    assert panel.source is None and panel.inputs.role is None and not panel.copy_button.isEnabled()
    panel.button.click()
    assert panel.inputs.role=="source"
    Gui.Selection.addSelection(surface)
    assert panel.source==surface and panel.inputs.role is None
    assert panel.report.kind=="Surface" and "Free edges: 4" in panel.result.toPlainText()
    assert len(doc.Objects)==2 and surface.ViewObject.Visibility
    assert panel.copy_button.isEnabled()
    panel.hide.setChecked(False);panel.copy_button.click()
    copy=doc.getObject("CheckedSurface")
    assert copy and copy.Shape.isValid() and not copy.OutList
    assert surface.ViewObject.Visibility and copy.ViewObject.Visibility
    assert copy.Shape.ShapeType=="Face" and abs(copy.Shape.Area-200)<1e-7
    # Change the source after a passing report. Copy must recheck and fail.
    V=App.Vector
    p=Part.makePolygon([V(0,0,0),V(10,10,0),V(0,10,0),V(10,0,0),V(0,0,0)])
    surface.Shape=Part.Face(p);doc.recompute()
    panel.copy_button.click()
    assert len(doc.Objects)==3 and not panel.copy_button.isEnabled()
    assert "Geometry check failed" in panel.result.toPlainText()
    assert panel.status.is_error and "failed" in panel.status.text()
    surface.Shape=Part.makePlane(4,5);doc.recompute()
    panel.check_button.click()
    assert panel.copy_button.isEnabled() and len(doc.Objects)==3
    assert not panel.status.is_error and not panel.status.styleSheet()
    panel.copy_button.click()
    assert len(doc.Objects)==4 and abs(copy.Shape.Area-200)<1e-7
    panel.reject()
    assert not Gui.Control.activeDialog()
    print("Geometry Check & Copy GUI smoke passed: inspection-only, explicit solid/surface copies, user-controlled visibility, repeat checks, invalid-source recheck and close.")
finally:
    geometry_check_gui.CheckSourcePanel=CheckSourcePanel
    if Gui.Control.activeDialog():Gui.Control.closeDialog()
    App.closeDocument(doc.Name)

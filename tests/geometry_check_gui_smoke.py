# SPDX-License-Identifier: LGPL-2.1-or-later
"""Offscreen FreeCAD GUI smoke test of check/copy, inspection and errors."""
import FreeCAD as App
import FreeCADGui as Gui
import Part

Gui.showMainWindow()
from campsmith_surface.gui import QtWidgets
from campsmith_surface.geometry_check_gui import GeometryCheckCommand

messages=[]
original_information=QtWidgets.QMessageBox.information
original_warning=QtWidgets.QMessageBox.warning
QtWidgets.QMessageBox.information=lambda parent,title,msg: messages.append(("info",msg))
QtWidgets.QMessageBox.warning=lambda parent,title,msg: messages.append(("warning",msg))
doc=App.newDocument("CheckGui")
doc.UndoMode=1
try:
    source=doc.addObject("Part::Feature","Box");source.Shape=Part.makeBox(10,20,30)
    surface=doc.addObject("Part::Feature","Plane");surface.Shape=Part.makePlane(10,20)
    doc.recompute()
    cmd=GeometryCheckCommand()
    assert cmd.IsActive()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(source,"Face1")
    cmd.Activated()
    copy=doc.getObject("CheckedSolid")
    assert copy and copy.Shape.isValid() and copy.OutList==[]
    assert not source.ViewObject.Visibility and copy.ViewObject.Visibility
    assert Gui.Selection.getSelection()==[copy]
    assert messages[-1][0]=="info" and "Independent solid created" in messages[-1][1]
    doc.undo()
    doc.recompute()
    assert doc.getObject("CheckedSolid") is None
    assert source.ViewObject.Visibility
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(surface)
    cmd.Activated()
    assert doc.getObject("CheckedSolid") is None and surface.ViewObject.Visibility
    assert messages[-1][0]=="info" and "Free edges: 4" in messages[-1][1]
    Gui.Selection.clearSelection()
    cmd.Activated()
    assert messages[-1][0]=="warning"
    print("Geometry Check & Copy GUI smoke passed.")
finally:
    QtWidgets.QMessageBox.information=original_information
    QtWidgets.QMessageBox.warning=original_warning
    App.closeDocument(doc.Name)

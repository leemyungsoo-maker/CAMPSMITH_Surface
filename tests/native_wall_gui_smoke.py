# SPDX-License-Identifier: LGPL-2.1-or-later
"""Run in FreeCAD Python with a GUI (QT_QPA_PLATFORM=offscreen is sufficient)."""
import runpy
from pathlib import Path
import FreeCAD as App
import FreeCADGui as Gui
import Part

Gui.showMainWindow()
import PartGui
from campsmith_surface.gui import QtWidgets

runpy.run_path(str(Path(__file__).resolve().parents[1]/"InitGui.py"),
               init_globals={"Workbench":Gui.Workbench})
Gui.activateWorkbench("CampsmithSurfaceWorkbench")
assert Gui.activeWorkbench().name()=="CampsmithSurfaceWorkbench"
assert {"Part_Offset","Part_Thickness"} <= set(Gui.listCommands())

doc=App.newDocument("NativeWallSmoke")
plate=doc.addObject("Part::Feature","Plate");plate.Shape=Part.makePlane(10,10)
box=doc.addObject("Part::Feature","Box");box.Shape=Part.makeBox(10,12,15)
doc.recompute()

def accept():
    QtWidgets.QApplication.processEvents()
    for buttons in Gui.getMainWindow().findChildren(QtWidgets.QDialogButtonBox):
        ok=buttons.button(QtWidgets.QDialogButtonBox.Ok)
        if ok:
            ok.click()
            break
    QtWidgets.QApplication.processEvents()
    doc.recompute()
    assert not Gui.Control.activeDialog()

Gui.Selection.clearSelection();Gui.Selection.addSelection(plate)
Gui.runCommand("Part_Offset",0)
assert Gui.Control.activeDialog()
fill=Gui.getMainWindow().findChild(QtWidgets.QCheckBox,"fillOffset")
assert fill is not None
fill.setChecked(True)
accept()
assert doc.getObject("Plate") is not None
assert any(o.TypeId=="Part::Offset" and o.Shape.isValid() and len(o.Shape.Solids)==1 for o in doc.Objects)

Gui.Selection.clearSelection();Gui.Selection.addSelection(box,"Face6")
Gui.runCommand("Part_Thickness",0)
assert Gui.Control.activeDialog()
accept()
assert doc.getObject("Box") is not None
assert any(o.TypeId=="Part::Thickness" and o.Shape.isValid() and len(o.Shape.Solids)==1 for o in doc.Objects)
print("Native Offset/Fill offset and Thickness GUI smoke passed; source objects retained.")

# SPDX-License-Identifier: LGPL-2.1-or-later
"""Run in FreeCAD Python with QT_QPA_PLATFORM=offscreen."""
import FreeCAD as App
import FreeCADGui as Gui
import Part

Gui.showMainWindow()
from campsmith_surface.gui import QtWidgets
from campsmith_surface.edit import create_fillet
from campsmith_surface.edit_gui import EditPanel, EditViewProvider

doc=App.newDocument("FullRoundGui")
try:
    source=doc.addObject("Part::Feature","Source")
    source.Shape=Part.makeBox(20,4,10)
    names=["Edge%d"%(i+1) for i,e in enumerate(source.Shape.Edges)
           if abs(e.Length-20)<1e-7 and abs(e.CenterOfMass.z-10)<1e-7]
    doc.recompute()
    doc.openTransaction("Create Fillet")
    fillet=create_fillet(doc,(source,names))
    EditViewProvider(fillet.ViewObject,"Fillet")
    panel=EditPanel(fillet,"Fillet")
    Gui.Control.showDialog(panel)
    assert panel.valid and panel.radius.isEnabled()
    panel.mode.setCurrentIndex(1)
    QtWidgets.QApplication.processEvents()
    assert panel.valid and not panel.radius.isEnabled()
    assert panel.auto_radius.text()=="2 mm"
    assert not source.ViewObject.Visibility and fillet.ViewObject.Visibility
    panel.show_source.click()
    assert source.ViewObject.Visibility and not fillet.ViewObject.Visibility
    Gui.Selection.clearSelection()
    for name in names:Gui.Selection.addSelection(source,name)
    panel.pick()
    assert panel.inputs.role=="source" and source.ViewObject.Visibility
    panel.pick()
    assert panel.valid and not source.ViewObject.Visibility and fillet.ViewObject.Visibility
    panel.mode.setCurrentIndex(0)
    assert panel.valid and panel.radius.isEnabled()
    panel.mode.setCurrentIndex(1)
    assert panel.valid
    assert panel.accept()
    assert doc.getObject("Source") is not None and fillet.Shape.isValid()
    print("Full Round Fillet GUI smoke passed.")
finally:
    App.closeDocument(doc.Name)

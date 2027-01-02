# SPDX-License-Identifier: LGPL-2.1-or-later
"""Exercise the actual command dialogs, source grouping and explicit input roles."""
import FreeCAD as App,FreeCADGui as Gui,Part
import runpy
from pathlib import Path
Gui.showMainWindow()
from campsmith_surface.gui import LoftPanel,QtWidgets
from campsmith_surface.loft import create_loft,get_profile_refs
from campsmith_surface.wrap_gui import WrapPanel
from campsmith_surface.wrap import create_wrap
from test_loft_same_source import open_frame
runpy.run_path(str(Path(__file__).resolve().parents[1]/"InitGui.py"),init_globals={"Workbench":Gui.Workbench})
Gui.activateWorkbench("CampsmithSurfaceWorkbench")
assert "CampsmithSurface_Wrap" in Gui.listCommands()
doc=App.newDocument("WrapAndBridgeGui");doc.UndoMode=1;V=App.Vector
try:
    sweep,names=open_frame(doc)
    doc.openTransaction("Loft")
    obj=create_loft(doc);p=LoftPanel(obj);Gui.Control.showDialog(p)
    p.chain.setChecked(False)
    Gui.Selection.clearSelection();p.add_button.click()
    p.inputs.ctrl_held=lambda:True;Gui.Selection.addSelection(sweep,names[0])
    assert len(p.refs)==1 and p.inputs.role=="profiles"
    p.inputs.ctrl_held=lambda:False;Gui.Selection.addSelection(sweep,names[1])
    assert len(p.refs)==2 and p.inputs.role is None and p.valid,p.status.text()
    assert get_profile_refs(obj)==p.refs
    p.start_controls.condition.setCurrentText("Tangent to Face")
    p.end_controls.condition.setCurrentText("Tangent to Face")
    assert p.valid,p.status.text()
    obj.Shape.check(True)
    assert p.accept()
    Gui.Selection.clearSelection()

    art=doc.addObject("Part::Feature","Artwork");art.Shape=Part.makeCircle(5)
    cylinder=doc.addObject("Part::Feature","Cylinder");cylinder.Shape=Part.makeCylinder(30,80)
    doc.recompute()
    doc.openTransaction("Wrap");obj=create_wrap(doc);p=WrapPanel(obj);Gui.Control.showDialog(p)
    assert p.inputs.role is None and not p.valid
    Gui.Selection.addSelection(art);assert not p.curves
    p.curves_button.click();assert p.curves and p.inputs.role is None
    Gui.Selection.clearSelection();p.target_button.click();assert p.inputs.role=="target"
    Gui.Selection.addSelection(cylinder,"Face1")
    assert p.inputs.role is None and p.valid,p.status.text()
    p.x.setValue(85);assert p.valid,p.status.text()
    assert abs(obj.Shape.Length-art.Shape.Length)<.001
    assert p.accept()
    assert cylinder.ViewObject.Visibility and art.ViewObject.Visibility
    print("Wrap Curve and same-source G1 Loft GUI passed.")
finally:
    if Gui.Control.activeDialog():Gui.Control.closeDialog()
    App.closeDocument(doc.Name)

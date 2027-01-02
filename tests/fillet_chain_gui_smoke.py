# SPDX-License-Identifier: LGPL-2.1-or-later
"""Check Fillet chain controls and non-pickable overlay in a live task panel."""
import FreeCAD as App
import FreeCADGui as Gui
import Part

Gui.showMainWindow()
from campsmith_surface.gui import QtWidgets
from campsmith_surface.edit import create_fillet
from campsmith_surface.edit_gui import EditPanel,EditViewProvider
from test_fillet_chain import split_box,front_edges

doc=App.newDocument("FilletChainGui")
try:
    source=doc.addObject("Part::Feature","Source")
    source.Shape=split_box()
    first,second=front_edges(source.Shape)
    doc.recompute()
    doc.openTransaction("Create Fillet")
    f=create_fillet(doc,(source,[first]))
    f.Radius=1.
    EditViewProvider(f.ViewObject,"Fillet")
    panel=EditPanel(f,"Fillet")
    Gui.Control.showDialog(panel)
    QtWidgets.QApplication.processEvents()
    assert panel.chain.isChecked() and panel.valid
    assert second in panel.chain_info.text()
    assert list(f.Edges[1])==[first]
    assert list(f.ExpandedEdges)==[second]
    if panel.overlay.root is not None:
        assert panel.overlay.h.getNumChildren()==1
    panel.chain.setChecked(False)
    QtWidgets.QApplication.processEvents()
    assert not f.TangentChain and list(f.ExpandedEdges)==[]
    assert list(f.Edges[1])==[first]
    if panel.overlay.root is not None:
        assert panel.overlay.h.getNumChildren()==0
    panel.chain.setChecked(True)
    assert list(f.ExpandedEdges)==[second]
    panel.mode.setCurrentIndex(1)
    assert not panel.chain.isVisible() and not panel.chain.isEnabled()
    assert list(f.ExpandedEdges)==[]
    panel.mode.setCurrentIndex(0)
    assert panel.chain.isEnabled() and list(f.ExpandedEdges)==[second]
    panel.reject()
    assert panel.overlay.root is None
    assert source.ViewObject.Visibility
    print("Fillet Tangent Chain GUI smoke passed.")
finally:
    App.closeDocument(doc.Name)

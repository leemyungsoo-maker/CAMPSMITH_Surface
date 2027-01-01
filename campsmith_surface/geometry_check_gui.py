# SPDX-License-Identifier: LGPL-2.1-or-later
"""One-click solid validation/copy, or surface inspection without copying."""
import FreeCAD as App
import FreeCADGui as Gui

from . import icon_path, SURFACE_COLOR, SURFACE_LINE_COLOR
from .gui import QtCore, QtWidgets, subobject_ref
from .geometry_check import create_checked_copy


def selected_source(doc):
    sources = []
    for sel in Gui.Selection.getSelectionEx():
        if not sel.Object or sel.Object.Document != doc:
            continue
        for name in sel.SubElementNames or [""]:
            source, _ = subobject_ref(sel.Object, name)
            if source is not None and source not in sources:
                sources.append(source)
    if len(sources) != 1:
        raise ValueError("Select one completed solid or surface object, then run Geometry Check & Copy.")
    return sources[0]


class GeometryCheckCommand:
    def GetResources(self):
        return {"Pixmap": icon_path("geometry_check.svg"), "MenuText": "Geometry Check && Copy",
                "ToolTip": "Check surface or solid geometry; create an unlinked copy only of a valid single solid"}

    def IsActive(self):
        return App.ActiveDocument is not None and not Gui.Control.activeDialog()

    def Activated(self):
        doc = App.ActiveDocument
        if not doc or Gui.Control.activeDialog():
            return
        window = Gui.getMainWindow()
        title = "Geometry Check & Copy"
        try:
            source = selected_source(doc)
        except Exception as exc:
            QtWidgets.QMessageBox.warning(window, title, str(exc))
            return
        # A single user action runs the detailed check. No geometry or
        # dependencies are removed; the only source view change is visibility.
        doc.openTransaction(title)
        wait_cursor = getattr(QtCore.Qt, "WaitCursor", None)
        if wait_cursor is None:
            wait_cursor = QtCore.Qt.CursorShape.WaitCursor
        QtWidgets.QApplication.setOverrideCursor(wait_cursor)
        try:
            window.statusBar().showMessage("Checking geometry (BRep + BOPCheck)...")
            exclude_input = getattr(QtCore.QEventLoop, "ExcludeUserInputEvents", None)
            if exclude_input is None:
                exclude_input = QtCore.QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
            QtWidgets.QApplication.processEvents(exclude_input)
            obj, report = create_checked_copy(doc, source)
            if obj is not None:
                view = source.ViewObject
                obj.ViewObject.ShapeColor = getattr(view, "ShapeColor", SURFACE_COLOR)
                obj.ViewObject.LineColor = getattr(view, "LineColor", SURFACE_LINE_COLOR)
                if view and hasattr(view, "Transparency"):
                    obj.ViewObject.Transparency = view.Transparency
                obj.ViewObject.Visibility = True
                if source.ViewObject:
                    source.ViewObject.Visibility = False
            doc.commitTransaction()
        except Exception as exc:
            doc.abortTransaction()
            App.Console.PrintError(title + ": " + str(exc) + "\n")
            window.statusBar().showMessage("Geometry check failed — no copy created.", 8000)
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.warning(window, title, str(exc))
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        message = source.Label + "\n" + report.summary()
        if obj is not None:
            message += "\nIndependent solid created: " + obj.Label + ". Source retained (hidden)."
            Gui.Selection.clearSelection()
            Gui.Selection.addSelection(obj)
            window.statusBar().showMessage("Geometry check passed — independent solid copied.", 10000)
        else:
            window.statusBar().showMessage("Geometry check passed — inspection only.", 10000)
        App.Console.PrintMessage(title + ": " + message + "\n")
        # The user needs to see the check outcome, even when Report View is closed.
        QtWidgets.QMessageBox.information(window, title, message)

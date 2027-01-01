# SPDX-License-Identifier: LGPL-2.1-or-later
"""Manage live environment display while working in a document."""
import FreeCAD as App
import FreeCADGui as Gui

from . import icon_path
from .gui import QtCore
from .reflection_view import MODES, FaceEffects

ICONS = {"Standard View": "standard_view.svg", "Reflection View": "reflection_view.svg", "Zebra View": "zebra_view.svg"}
_controller = None


class ViewModeController:
    def __init__(self):
        self.mode = MODES[0]
        self.document_name = None
        self.effects = None
        self.timer = QtCore.QTimer()
        self.timer.setInterval(250)
        self.timer.timeout.connect(self._tick)

    def _roots(self, doc):
        # Include only visible native shape view providers. Newly created
        # previews and changed visibility are handled by the timer.
        for obj in doc.Objects:
            try:
                if not hasattr(obj, "Shape"):
                    continue
                view = obj.ViewObject
                if view is not None and view.Visibility:
                    yield view.RootNode
            except Exception:
                continue

    def _tick(self):
        if not self.effects:
            return 0
        doc = App.ActiveDocument
        if doc is None or doc.Name != self.document_name:
            self.reset()
            return 0
        try:
            return self.effects.synchronize(self._roots(doc))
        except Exception as exc:
            self.reset()
            App.Console.PrintError("Campsmith View: " + str(exc) + "\n")
            return 0

    def reset(self):
        self.timer.stop()
        if self.effects:
            self.effects.clear()
        self.effects = None
        self.mode = MODES[0]
        self.document_name = None

    def set_mode(self, mode):
        if mode not in MODES:
            raise ValueError("Unknown Campsmith view mode.")
        self.reset()
        if mode == MODES[0]:
            return 0
        doc = App.ActiveDocument
        if doc is None:
            return 0
        self.effects = FaceEffects(mode)
        self.mode = mode
        self.document_name = doc.Name
        count = self._tick()
        if self.effects:
            self.timer.start()
        return count


def controller():
    global _controller
    if _controller is None:
        _controller = ViewModeController()
    return _controller


def reset_view_mode():
    if _controller is not None:
        _controller.reset()


class DisplayModeCommand:
    def __init__(self, mode):
        self.mode = mode

    def GetResources(self):
        tip = {
            "Standard View": "Restore normal FreeCAD shading",
            "Reflection View": "Show a neutral studio environment reflected on visible surface and solid faces",
            "Zebra View": "Show high-contrast reflection stripes for visual surface-continuity inspection",
        }[self.mode]
        return {"Pixmap": icon_path(ICONS[self.mode]), "MenuText": self.mode, "ToolTip": tip}

    def IsActive(self):
        return App.ActiveDocument is not None and Gui.activeDocument() is not None

    def Activated(self):
        try:
            c = controller()
            mode = MODES[0] if c.mode == self.mode else self.mode
            count = c.set_mode(mode)
            message = (mode + " active" if mode == MODES[0] else
                       "{} — {} shaded face group(s)".format(mode, count))
            Gui.getMainWindow().statusBar().showMessage(message, 5000)
            try:
                Gui.activeDocument().activeView().redraw()
            except Exception:
                pass
        except Exception as exc:
            reset_view_mode()
            App.Console.PrintError("Campsmith View: " + str(exc) + "\n")

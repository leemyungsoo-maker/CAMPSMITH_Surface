# SPDX-License-Identifier: LGPL-2.1-or-later
"""Manage live environment display while working in a document."""
import FreeCAD as App
import FreeCADGui as Gui

from . import icon_path
from .gui import QtCore, QtWidgets
from .task_status import StatusLabel
from .reflection_view import MODES, FaceEffects, read_environment_image, texture_path

ICONS = {"Standard View": "standard_view.svg", "Reflection View": "reflection_view.svg", "Zebra View": "zebra_view.svg"}
_controller = None
PREFS = "User parameter:BaseApp/Preferences/Mod/CampsmithSurface/View"
FINE_DEVIATION = .025
FINE_ANGLE = 5.0


def preferences():
    return App.ParamGet(PREFS)


def _number(value):
    return float(value.Value) if hasattr(value,"Value") else float(value)


def _same_value(a, b):
    return abs(a-b) <= 1e-6*max(1., abs(a), abs(b))


class ViewModeController:
    def __init__(self):
        self.mode = MODES[0]
        self.document_name = None
        self.effects = None
        self.quality = {}
        self.fine = False
        self.timer = QtCore.QTimer()
        self.timer.setInterval(250)
        self.timer.timeout.connect(self._tick)

    def _apply_quality(self, obj, view):
        if not self.fine:
            return
        oid = obj.ID
        if obj.Name in self.quality and self.quality[obj.Name][0]==oid:
            return
        if not obj.Shape.Faces:
            return
        saved = {}
        for name, limit in (("Deviation", FINE_DEVIATION), ("AngularDeflection", FINE_ANGLE)):
            if not hasattr(view, name):
                continue
            before = _number(getattr(view, name))
            if before <= limit:
                continue
            try:
                setattr(view, name, limit)
                saved[name] = (before, _number(getattr(view, name)))
            except Exception:
                # The particular view provider may not expose a writable
                # tessellation property; its native display is retained.
                pass
        self.quality[obj.Name] = (oid, saved)

    def _restore_quality(self):
        try:
            doc = App.getDocument(self.document_name) if self.document_name else None
        except Exception:
            doc = None
        if doc is not None:
            for name, (oid, saved) in self.quality.items():
                try:
                    obj = doc.getObject(name)
                    if obj is None or obj.ID != oid:
                        continue
                    view = obj.ViewObject
                    for prop,(before,applied) in saved.items():
                        # A user's subsequent manual property edit takes
                        # precedence over our temporary inspection settings.
                        if _same_value(_number(getattr(view,prop)),applied):
                            setattr(view,prop,before)
                except Exception as exc:
                    App.Console.PrintWarning("Campsmith View: could not restore " + name + ": " + str(exc) + "\n")
        self.quality.clear()

    def _roots(self, doc):
        # Include only visible native shape view providers. Newly created
        # previews and changed visibility are handled by the timer.
        for obj in doc.Objects:
            try:
                if not hasattr(obj, "Shape"):
                    continue
                view = obj.ViewObject
                if view is not None and view.Visibility:
                    self._apply_quality(obj, view)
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
        self._restore_quality()
        self.mode = MODES[0]
        self.document_name = None
        self.fine = False

    def set_mode(self, mode):
        if mode not in MODES:
            raise ValueError("Unknown Campsmith view mode.")
        if mode == MODES[0]:
            self.reset()
            return 0
        doc = App.ActiveDocument
        if doc is None:
            self.reset()
            return 0
        custom = preferences().GetString("ReflectionImagePath", "") if mode == "Reflection View" else ""
        if custom:
            try:
                effects = FaceEffects(mode, custom)
            except Exception as exc:
                App.Console.PrintWarning("Campsmith View: custom image unavailable; using studio map. " + str(exc) + "\n")
                effects = FaceEffects(mode)
        else:
            effects = FaceEffects(mode)
        fine = preferences().GetBool("FineInspectionMesh", True)
        if self.document_name != doc.Name:
            self.reset()
        else:
            # Keep the refined display mesh while switching between maps.
            self.timer.stop()
            if self.effects:
                self.effects.clear()
            if self.fine and not fine:
                self._restore_quality()
        self.effects = effects
        self.mode = mode
        self.document_name = doc.Name
        self.fine = fine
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


class ViewSettingsDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Campsmith View Settings")
        layout = QtWidgets.QVBoxLayout(self)
        group = QtWidgets.QGroupBox("Reflection image")
        box = QtWidgets.QVBoxLayout(group)
        self.path = QtWidgets.QLineEdit(preferences().GetString("ReflectionImagePath", ""))
        self.path.setReadOnly(True)
        self.path.setPlaceholderText("Bundled studio map (2048 × 2048)")
        box.addWidget(self.path)
        buttons = QtWidgets.QHBoxLayout()
        browse = QtWidgets.QPushButton("Browse PNG / JPG…")
        default = QtWidgets.QPushButton("Use default")
        buttons.addWidget(browse)
        buttons.addWidget(default)
        box.addLayout(buttons)
        self.details = StatusLabel()
        self.details.setWordWrap(True)
        box.addWidget(self.details)
        layout.addWidget(group)
        self.fine = QtWidgets.QCheckBox("High-precision inspection mesh")
        self.fine.setChecked(preferences().GetBool("FineInspectionMesh", True))
        self.fine.setToolTip("Temporarily tighten display tessellation in Reflection and Zebra views; restore in Standard View.")
        layout.addWidget(self.fine)
        info = QtWidgets.QLabel("PNG/JPG up to 4096 × 4096 pixels. Square environment maps work best.")
        info.setWordWrap(True)
        layout.addWidget(info)
        b = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        layout.addWidget(b)
        browse.clicked.connect(self.browse)
        default.clicked.connect(self.use_default)
        b.accepted.connect(self.apply_settings)
        b.rejected.connect(self.reject)
        self.resize(460, 0)
        self.refresh_details()

    def refresh_details(self):
        try:
            image = read_environment_image(self.path.text() or texture_path("Reflection View"))
            self.details.setText("{} × {} pixels".format(image.width(), image.height()))
            return True
        except Exception as exc:
            self.details.setText(str(exc),error=True)
            return False

    def browse(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Select reflection environment", self.path.text(),
            "Environment images (*.png *.jpg *.jpeg);;PNG (*.png);;JPEG (*.jpg *.jpeg)")
        if path:
            self.path.setText(path)
            self.refresh_details()

    def use_default(self):
        self.path.clear()
        self.refresh_details()

    def apply_settings(self):
        if not self.refresh_details():
            QtWidgets.QMessageBox.warning(self, "Reflection image", self.details.text())
            return
        pref = preferences()
        old_path = pref.GetString("ReflectionImagePath", "")
        old_fine = pref.GetBool("FineInspectionMesh", True)
        try:
            pref.SetString("ReflectionImagePath", self.path.text())
            pref.SetBool("FineInspectionMesh", self.fine.isChecked())
            c = controller()
            if c.mode != MODES[0]:
                c.set_mode(c.mode)
            self.accept()
        except Exception as exc:
            pref.SetString("ReflectionImagePath", old_path)
            pref.SetBool("FineInspectionMesh", old_fine)
            QtWidgets.QMessageBox.warning(self, "View settings", str(exc))


class ViewSettingsCommand:
    def GetResources(self):
        return {"Pixmap": icon_path("view_settings.svg"), "MenuText": "View Settings",
                "ToolTip": "Choose a custom reflection image and high-precision inspection mesh"}

    def IsActive(self):
        return True

    def Activated(self):
        dialog = ViewSettingsDialog(Gui.getMainWindow())
        if hasattr(dialog, "exec"):
            dialog.exec()
        else:
            dialog.exec_()

# SPDX-License-Identifier: LGPL-2.1-or-later
"""Task panel and workbench command for Surface Loft."""
import FreeCAD as App
import FreeCADGui as Gui
try:
    from PySide import QtCore, QtWidgets
except ImportError:
    try:
        from PySide6 import QtCore, QtWidgets
    except ImportError:
        from PySide2 import QtCore, QtWidgets
from . import icon_path
from .loft import create_loft, profile_wire, normalize_refs


def selected_profiles(doc, exclude=None):
    """Group selected edges into one profile per source object, in selection order."""
    refs = []
    for sel in Gui.Selection.getSelectionEx():
        source = sel.Object
        if not source or source == exclude or source.Document != doc:
            continue
        # getSelectionEx may return the parent of a nested selection. Resolve
        # the object owning each path if it has a usable edge/wire reference.
        names = list(sel.SubElementNames) or [""]
        for name in names:
            obj, sub = source, name
            if "." in name:
                prefix, sub = name.rsplit(".", 1)
                target = source.getSubObject(prefix + ".", 1)
                if target is not None and hasattr(target, "Document"):
                    obj = target
                else:
                    sub = name
            if obj == exclude or obj.Document != doc:
                continue
            if not hasattr(obj, "Shape"):
                continue
            if not sub and obj == source and name:
                sub = name
            if sub and not sub.startswith(("Edge", "Wire")):
                continue
            existing = next((row for row in refs if row[0] == obj), None)
            if existing:
                if sub and existing[1] and sub not in existing[1]:
                    existing[1].append(sub)
                elif not sub:
                    existing[1][:] = []
            else:
                refs.append((obj, [sub] if sub else []))
    return refs


class LoftPanel:
    def __init__(self, obj, is_new=False):
        self.obj, self.doc = obj, obj.Document
        self.is_new = is_new
        self.finished = False
        self.refs = [(source, list(names)) for source, names in obj.Profiles]
        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Surface Loft")
        layout = QtWidgets.QVBoxLayout(self.form)
        layout.addWidget(QtWidgets.QLabel("Profiles (in loft order)"))
        self.list = QtWidgets.QListWidget()
        self.list.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        layout.addWidget(self.list)
        row = QtWidgets.QHBoxLayout()
        for title, action in (("Add selection", self.add_selection),
                              ("Remove", self.remove)):
            button = QtWidgets.QPushButton(title)
            button.clicked.connect(action)
            row.addWidget(button)
        layout.addLayout(row)
        row = QtWidgets.QHBoxLayout()
        for title, action in (("Move up", lambda: self.move(-1)),
                              ("Move down", lambda: self.move(1))):
            button = QtWidgets.QPushButton(title)
            button.clicked.connect(action)
            row.addWidget(button)
        layout.addLayout(row)
        self.ruled = QtWidgets.QCheckBox("Ruled surface")
        self.ruled.setChecked(obj.Ruled)
        self.closed = QtWidgets.QCheckBox("Closed loft (last to first)")
        self.closed.setChecked(obj.ClosedLoft)
        layout.addWidget(self.ruled)
        layout.addWidget(self.closed)
        degree = QtWidgets.QHBoxLayout()
        degree.addWidget(QtWidgets.QLabel("Maximum degree"))
        self.degree = QtWidgets.QSpinBox()
        self.degree.setRange(2, 14)
        self.degree.setValue(obj.MaxDegree)
        degree.addWidget(self.degree)
        layout.addLayout(degree)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        hint = QtWidgets.QLabel("Select a sketch, wire or connected edges, then Add selection.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        for checkbox in (self.ruled, self.closed):
            checkbox.toggled.connect(self.refresh)
        self.degree.valueChanged.connect(self.refresh)
        self.sync_list()
        self.refresh()

    def getStandardButtons(self):
        buttons = QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel
        return int(getattr(buttons, "value", buttons))

    def sync_list(self, index=-1):
        self.list.clear()
        for source, names in self.refs:
            label = source.Label if source else "(missing source)"
            if names and names[0]:
                label += "  [" + ", ".join(names) + "]"
            self.list.addItem(label)
        if 0 <= index < self.list.count():
            self.list.setCurrentRow(index)
    
    def add_selection(self):
        added = []
        for source, names in selected_profiles(self.doc, self.obj):
            if any(row[0] == source for row in self.refs):
                continue
            try:
                profile_wire(source, names)
            except Exception as exc:
                self.status.setText(str(exc))
                return
            added.append((source, names))
        if not added:
            self.status.setText("Select a new profile object or its edges first.")
            return
        self.refs.extend(added)
        self.sync_list(len(self.refs)-1)
        self.refresh()

    def remove(self):
        index = self.list.currentRow()
        if index >= 0:
            self.refs.pop(index)
            self.sync_list(min(index, len(self.refs)-1))
            self.refresh()

    def move(self, offset):
        index = self.list.currentRow()
        target = index + offset
        if index >= 0 and 0 <= target < len(self.refs):
            self.refs[index], self.refs[target] = self.refs[target], self.refs[index]
            self.sync_list(target)
            self.refresh()

    def refresh(self, *_):
        # Properties and the preview are the actual feature, inside one undo
        # transaction; Cancel restores the prior feature or removes a new one.
        self.obj.Profiles = normalize_refs(self.refs)
        self.obj.Ruled = self.ruled.isChecked()
        self.obj.ClosedLoft = self.closed.isChecked()
        self.obj.MaxDegree = self.degree.value()
        self.doc.recompute()
        self.valid = (self.obj.StatusMessage == "OK" and
                      not self.obj.Shape.isNull())
        self.degree.setEnabled(not self.ruled.isChecked())
        if self.valid:
            self.status.setText("Preview ready — {} face(s).".format(len(self.obj.Shape.Faces)))
        else:
            self.status.setText(self.obj.StatusMessage or "Select at least two profiles.")

    def accept(self):
        if self.finished:
            return True
        self.refresh()
        if not self.valid:
            return False
        self.finished = True
        # Keep inputs visible: the user can inspect and hide them as desired.
        self.doc.commitTransaction()
        Gui.Control.closeDialog()
        return True

    def reject(self):
        if not self.finished:
            self.finished = True
            self.doc.abortTransaction()
            self.doc.recompute()
        Gui.Control.closeDialog()
        return True


class LoftViewProvider:
    def __init__(self, vobj):
        vobj.Proxy = self
        vobj.ShapeColor = (0.25, 0.68, 0.77)
        vobj.LineColor = (0.12, 0.25, 0.29)

    def getIcon(self):
        return icon_path("loft.svg")

    def doubleClicked(self, vobj):
        if Gui.Control.activeDialog():
            return False
        obj = vobj.Object
        obj.Document.openTransaction("Edit Surface Loft")
        try:
            Gui.Control.showDialog(LoftPanel(obj))
        except Exception:
            obj.Document.abortTransaction()
            raise
        return True

    def dumps(self):
        return None

    def loads(self, state):
        pass


class LoftCommand:
    def GetResources(self):
        return {"Pixmap": icon_path("loft.svg"), "MenuText": "Loft",
                "ToolTip": "Create a parametric surface through ordered profiles"}

    def IsActive(self):
        return App.ActiveDocument is not None and not Gui.Control.activeDialog()

    def Activated(self):
        doc = App.ActiveDocument
        if not doc or Gui.Control.activeDialog():
            return
        refs = selected_profiles(doc)
        doc.openTransaction("Create Surface Loft")
        try:
            obj = create_loft(doc, refs)
            LoftViewProvider(obj.ViewObject)
            Gui.Control.showDialog(LoftPanel(obj, is_new=True))
        except Exception as exc:
            doc.abortTransaction()
            App.Console.PrintError("Campsmith Surface: {}\n".format(exc))


def register_commands():
    Gui.addCommand("CampsmithSurface_Loft", LoftCommand())

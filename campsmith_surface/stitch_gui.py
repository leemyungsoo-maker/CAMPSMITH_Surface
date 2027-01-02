# SPDX-License-Identifier: LGPL-2.1-or-later
"""Stitch task panel: entire source objects from tree or viewport selection."""
import FreeCAD as App
import FreeCADGui as Gui
from .task_status import StatusLabel
from .gui import QtWidgets,subobject_ref
from .input_selection import InputSelection,selected_entries,recompute_preview
from . import icon_path, SURFACE_COLOR, SURFACE_LINE_COLOR
from .stitch import create_stitch,DEFAULT_TOLERANCE,MIN_TOLERANCE,MAX_TOLERANCE


def _usable(obj,doc,exclude=None):
    if not obj or obj==exclude or obj.Document!=doc or not hasattr(obj,"Shape"):
        return False
    if exclude is not None and exclude in getattr(obj,"OutListRecursive",[]):
        return False # avoid circular dependencies while editing a Stitch
    return bool(obj.Shape.Faces) and not obj.Shape.Solids


def selected_surfaces(doc,exclude=None,entries=None):
    return list(dict.fromkeys(o for o,_,_ in selected_entries(doc,exclude) if _usable(o,doc,exclude))) if entries is None else list(dict.fromkeys(o for o,_,_ in entries if _usable(o,doc,exclude)))


class StitchPanel:
    def __init__(self,obj):
        self.obj,self.doc=obj,obj.Document
        self.refs=list(obj.Sources)
        self.finished=False;self.observing=False;self.inputs=InputSelection(self)
        self.form=QtWidgets.QWidget();self.form.setWindowTitle("Stitch")
        layout=QtWidgets.QVBoxLayout(self.form)
        layout.addWidget(QtWidgets.QLabel("Surfaces"))
        self.list=QtWidgets.QListWidget()
        self.list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.list.setMaximumHeight(150);layout.addWidget(self.list)
        row=QtWidgets.QHBoxLayout()
        for title,fn in (("Add selection",self.add_selection),("Remove",self.remove),("Clear",self.clear)):
            btn=QtWidgets.QPushButton(title);row.addWidget(btn)
            if title=="Add selection":self.inputs.bind("surfaces",btn,self.register,"Select surface objects.");self.add_button=btn
            else:btn.clicked.connect(fn)
        layout.addLayout(row)
        self.tolerance=QtWidgets.QDoubleSpinBox()
        self.tolerance.setDecimals(7);self.tolerance.setRange(MIN_TOLERANCE,MAX_TOLERANCE)
        self.tolerance.setSingleStep(DEFAULT_TOLERANCE);self.tolerance.setSuffix(" mm")
        self.tolerance.setValue(float(obj.Tolerance))
        self.tolerance.setToolTip("Working tolerance for retrying unmatched edges; native sewing is tried first.")
        settings=QtWidgets.QFormLayout();settings.addRow("Sewing tolerance",self.tolerance);layout.addLayout(settings)
        self.hide=QtWidgets.QCheckBox("Hide source surfaces after OK");self.hide.setChecked(True);layout.addWidget(self.hide)
        self.status=StatusLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        hint=QtWidgets.QLabel("Select complete surface objects. Open result: Shell. Closed result: Solid automatically.")
        hint.setWordWrap(True);layout.addWidget(hint)
        self.tolerance.valueChanged.connect(self.refresh)
        self.sync();self.refresh()
        try:Gui.Selection.addObserver(self);self.observing=True
        except Exception:pass

    def getStandardButtons(self):
        buttons=QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel
        return int(getattr(buttons,"value",buttons))

    def sync(self):
        self.list.clear()
        for obj in self.refs:
            self.list.addItem(obj.Label if obj else "(missing surface)")

    def add_refs(self,refs):
        new=[obj for obj in refs if _usable(obj,self.doc,self.obj) and obj not in self.refs]
        if not new:return False
        self.refs.extend(new);self.sync();self.refresh();return True

    def add_selection(self):self.inputs.request("surfaces")

    def register(self,entries):
        refs=selected_surfaces(self.doc,self.obj,entries)
        if entries and not refs:
            self.status.setText("Select surface objects or shells, not solids or curves.",error=True)
            return False
        return self.add_refs(refs)

    def addSelection(self,docname,objname,subname,point):
        self.inputs.handle(docname,objname,subname,point)

    def remove(self):
        for i in sorted([self.list.row(item) for item in self.list.selectedItems()],reverse=True):
            self.refs.pop(i)
        self.sync();self.refresh()

    def clear(self):
        self.inputs.cancel();self.refs=[];self.sync();self.refresh()

    def refresh(self,*_):
        self.obj.Sources=list(self.refs)
        self.obj.Tolerance=self.tolerance.value()
        recompute_preview(self,len(self.refs)>=2,"Select at least two surface objects.")
        self.valid=self.obj.StatusMessage=="OK" and not self.obj.Shape.isNull()
        if self.valid:
            text="{} ready — {} face(s), {} free edge(s).".format(
                self.obj.ResultType,len(self.obj.Shape.Faces),self.obj.FreeEdges)
            if self.obj.UsedToleranceFallback:
                text+="\nTolerance retry used. Maximum BRep tolerance: {:.7g} mm.".format(self.obj.MaximumTolerance)
            self.status.setText(text)
        else:self.status.setText(self.obj.StatusMessage or "Select at least two surface objects.",error=True)

    def cleanup(self):
        self.inputs.cancel()
        if self.observing:
            try:Gui.Selection.removeObserver(self)
            except Exception:pass
            self.observing=False

    def accept(self):
        if self.finished:return True
        self.refresh()
        if not self.valid:return False
        self.finished=True;self.cleanup()
        if self.hide.isChecked():
            for source in self.refs:
                if source and source.ViewObject:source.ViewObject.Visibility=False
        self.doc.commitTransaction();Gui.Control.closeDialog();return True

    def reject(self):
        if not self.finished:
            self.finished=True;self.cleanup();self.doc.abortTransaction();self.doc.recompute()
        Gui.Control.closeDialog();return True


class StitchViewProvider:
    def __init__(self,vobj):
        vobj.Proxy=self;vobj.ShapeColor=SURFACE_COLOR;vobj.LineColor=SURFACE_LINE_COLOR
    def getIcon(self):return icon_path("stitch.svg")
    def doubleClicked(self,vobj):
        if Gui.Control.activeDialog():return False
        obj=vobj.Object;obj.Document.openTransaction("Edit Stitch")
        try:Gui.Control.showDialog(StitchPanel(obj))
        except Exception:obj.Document.abortTransaction();raise
        return True
    def dumps(self):return None
    def loads(self,state):pass


class StitchCommand:
    def GetResources(self):
        return {"Pixmap":icon_path("stitch.svg"),"MenuText":"Stitch","ToolTip":"Sew selected surface objects into one shell; create a solid automatically when closed"}
    def IsActive(self):
        return App.ActiveDocument is not None and not Gui.Control.activeDialog()
    def Activated(self):
        doc=App.ActiveDocument
        if not doc or Gui.Control.activeDialog():return
        initial=selected_entries(doc)
        doc.openTransaction("Create Stitch")
        try:
            obj=create_stitch(doc,[])
            StitchViewProvider(obj.ViewObject);panel=StitchPanel(obj)
            panel.inputs.prefill("surfaces",initial)
            Gui.Control.showDialog(panel)
        except Exception as exc:
            doc.abortTransaction();App.Console.PrintError("Campsmith Surface Stitch: "+str(exc)+"\n")

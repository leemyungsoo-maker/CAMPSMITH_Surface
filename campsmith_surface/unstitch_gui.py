# SPDX-License-Identifier: LGPL-2.1-or-later
"""Create independent linked surface outputs from one source object."""
import FreeCAD as App
import FreeCADGui as Gui
from .gui import QtWidgets,subobject_ref
from . import icon_path,SURFACE_COLOR,SURFACE_LINE_COLOR
from .unstitch import MODES,default_mode,split_source,create_unstitch


def _source_picks(doc):
    out=[]
    for sel in Gui.Selection.getSelectionEx():
        if not sel.Object or sel.Object.Document!=doc:continue
        for name in sel.SubElementNames or [""]:
            obj,_=subobject_ref(sel.Object,name)
            if obj and hasattr(obj,"Shape") and obj.Shape.Faces and obj not in out:out.append(obj)
    return out


class UnstitchPanel:
    def __init__(self,doc,source=None):
        self.doc=doc;self.source=source;self.finished=False;self.observing=False;self.picking=False;self.outputs=[]
        self.form=QtWidgets.QWidget();self.form.setWindowTitle("Unstitch")
        layout=QtWidgets.QVBoxLayout(self.form)
        box=QtWidgets.QGroupBox("Source");sl=QtWidgets.QVBoxLayout(box)
        self.source_label=QtWidgets.QLabel();self.source_label.setWordWrap(True);sl.addWidget(self.source_label)
        self.pick_button=QtWidgets.QPushButton("Use selected object");self.pick_button.setCheckable(True)
        self.pick_button.clicked.connect(self.pick_source);sl.addWidget(self.pick_button);layout.addWidget(box)
        grid=QtWidgets.QFormLayout();self.mode=QtWidgets.QComboBox();self.mode.addItems(MODES)
        self.mode.setCurrentText(default_mode(source));grid.addRow("Separation",self.mode);layout.addLayout(grid)
        self.parts_list=QtWidgets.QListWidget();self.parts_list.setMaximumHeight(160);layout.addWidget(self.parts_list)
        self.hide=QtWidgets.QCheckBox("Hide source after OK");self.hide.setChecked(True);layout.addWidget(self.hide)
        self.status=QtWidgets.QLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        self.mode.currentTextChanged.connect(self.refresh);self.refresh()
        try:Gui.Selection.addObserver(self);self.observing=True
        except Exception:pass

    def getStandardButtons(self):
        b=QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel
        return int(getattr(b,"value",b))

    def _picking(self,enabled):
        self.picking=enabled;self.pick_button.setChecked(enabled)
        self.pick_button.setText("Selecting..." if enabled else "Use selected object")

    def _set_source(self,source):
        self.source=source;self._picking(False)
        self.mode.blockSignals(True);self.mode.setCurrentText(default_mode(source));self.mode.blockSignals(False)
        self.refresh()

    def pick_source(self):
        if self.picking:self._picking(False);self.refresh();return
        picks=_source_picks(self.doc)
        if len(picks)==1:self._set_source(picks[0]);return
        self._picking(True);self.status.setText("Select one surface, shell, solid or compound.")

    def addSelection(self,docname,objname,subname,point):
        if self.finished or not self.picking or docname!=self.doc.Name:return
        source=self.doc.getObject(objname)
        if not source:return
        obj,_=subobject_ref(source,subname)
        if obj and hasattr(obj,"Shape") and obj.Shape.Faces:self._set_source(obj)

    def refresh(self,*_):
        self.source_label.setText(self.source.Label if self.source else "None")
        self.parts_list.clear();self.valid=False
        try:
            parts=split_source(self.source,self.mode.currentText())
            kind="Region" if self.mode.currentText()=="By Region" else "Face"
            for i,part in enumerate(parts,1):
                self.parts_list.addItem("{} {}  —  {} face(s), {:.3f} mm²".format(kind,i,len(part.Faces),part.Area))
            self.valid=True;self.status.setText("{} independent linked surface objects will be created.".format(len(parts)))
        except Exception as exc:self.status.setText(str(exc))

    def cleanup(self):
        if self.observing:
            try:Gui.Selection.removeObserver(self)
            except Exception:pass
            self.observing=False

    def accept(self):
        if self.finished:return True
        self.refresh()
        if not self.valid:return False
        try:
            self.outputs=create_unstitch(self.doc,self.source,self.mode.currentText())
            for obj in self.outputs:
                if obj.ViewObject:UnstitchViewProvider(obj.ViewObject)
            self.doc.recompute()
            if any(o.StatusMessage!="OK" for o in self.outputs):raise ValueError("Could not create every output surface.")
            if self.hide.isChecked() and self.source.ViewObject:self.source.ViewObject.Visibility=False
        except Exception as exc:
            # Never keep a partially generated decomposition.
            for obj in reversed(self.outputs):
                if self.doc.getObject(obj.Name):self.doc.removeObject(obj.Name)
            self.outputs=[];self.status.setText(str(exc));return False
        self.finished=True;self.cleanup();self.doc.commitTransaction();Gui.Control.closeDialog();return True

    def reject(self):
        if not self.finished:
            self.finished=True;self.cleanup();self.doc.abortTransaction();self.doc.recompute()
        Gui.Control.closeDialog();return True


class UnstitchViewProvider:
    def __init__(self,vobj):
        vobj.Proxy=self;vobj.ShapeColor=SURFACE_COLOR;vobj.LineColor=SURFACE_LINE_COLOR
    def getIcon(self):return icon_path("unstitch.svg")
    def dumps(self):return None
    def loads(self,state):pass


class UnstitchCommand:
    def GetResources(self):
        return {"Pixmap":icon_path("unstitch.svg"),"MenuText":"Unstitch",
                "ToolTip":"Separate a compound into linked regions or extract individual surface faces"}
    def IsActive(self):return App.ActiveDocument is not None and not Gui.Control.activeDialog()
    def Activated(self):
        doc=App.ActiveDocument
        if not doc or Gui.Control.activeDialog():return
        doc.openTransaction("Create Unstitch")
        try:
            picks=_source_picks(doc)
            Gui.Control.showDialog(UnstitchPanel(doc,picks[0] if len(picks)==1 else None))
        except Exception as exc:
            doc.abortTransaction();App.Console.PrintError("Campsmith Unstitch: "+str(exc)+"\n")

# SPDX-License-Identifier: LGPL-2.1-or-later
"""Create independent linked surface outputs from one source object."""
import FreeCAD as App
import FreeCADGui as Gui
from .task_status import StatusLabel
from .gui import QtWidgets
from .input_selection import selected_entries,InputSelection
from . import icon_path,SURFACE_COLOR,SURFACE_LINE_COLOR
from .unstitch import MODES,SELECTED_MODE,face_indices,split_source,create_unstitch


class UnstitchPanel:
    def __init__(self,doc,source=None):
        self.doc=doc;self.source=source;self.selected_faces=[];self.finished=False;self.observing=False;self.outputs=[];self.inputs=InputSelection(self)
        self.form=QtWidgets.QWidget();self.form.setWindowTitle("Unstitch")
        layout=QtWidgets.QVBoxLayout(self.form)
        box=QtWidgets.QGroupBox("Source");sl=QtWidgets.QVBoxLayout(box)
        self.source_label=QtWidgets.QLabel();self.source_label.setWordWrap(True);sl.addWidget(self.source_label)
        self.pick_button=QtWidgets.QPushButton("Use selected object / faces")
        self.inputs.bind("source",self.pick_button,self.register_source,
                         "Select faces of one surface object to detach.")
        sl.addWidget(self.pick_button);layout.addWidget(box)
        grid=QtWidgets.QFormLayout();self.mode=QtWidgets.QComboBox();self.mode.addItems(MODES)
        self.mode.setCurrentText(SELECTED_MODE);grid.addRow("Separation",self.mode);layout.addLayout(grid)
        self.face_group=QtWidgets.QGroupBox("Faces to detach");fl=QtWidgets.QVBoxLayout(self.face_group)
        self.face_list=QtWidgets.QListWidget();self.face_list.setMaximumHeight(110)
        self.face_list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection);fl.addWidget(self.face_list)
        row=QtWidgets.QHBoxLayout();self.remove_button=QtWidgets.QPushButton("Remove");row.addWidget(self.remove_button)
        self.clear_button=QtWidgets.QPushButton("Clear");row.addWidget(self.clear_button);fl.addLayout(row)
        self.remove_button.clicked.connect(self.remove_faces);self.clear_button.clicked.connect(self.clear_faces)
        layout.addWidget(self.face_group)
        result_box=QtWidgets.QGroupBox("Result");rl=QtWidgets.QVBoxLayout(result_box)
        self.parts_list=QtWidgets.QListWidget();self.parts_list.setMaximumHeight(160);rl.addWidget(self.parts_list)
        layout.addWidget(result_box)
        self.hide=QtWidgets.QCheckBox("Hide source after OK");self.hide.setChecked(True);layout.addWidget(self.hide)
        self.status=StatusLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        self.mode.currentTextChanged.connect(self.refresh);self.refresh()
        try:Gui.Selection.addObserver(self);self.observing=True
        except Exception:pass

    def getStandardButtons(self):
        b=QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel
        return int(getattr(b,"value",b))

    @property
    def picking(self):return self.inputs.role=="source"

    def _set_mode(self,mode):
        self.mode.blockSignals(True);self.mode.setCurrentText(mode);self.mode.blockSignals(False)

    def pick_source(self):self.inputs.request("source")

    def register_source(self,entries):
        rows=[(o,n) for o,n,_ in entries if hasattr(o,"Shape") and o.Shape.Faces
              and (not n or n.startswith("Face"))]
        picks=list(dict.fromkeys(o for o,_ in rows))
        if len(picks)!=1:
            if picks:self.status.setText("Select faces from one surface object at a time.",error=True)
            return False
        source=picks[0]
        names=[n for o,n in rows if n]
        indices=face_indices(source.Shape,names)
        names=["Face"+str(i+1) for i in indices]
        old=(self.source,list(self.selected_faces),self.mode.currentText())
        if self.source!=source:
            self.source=source;self.selected_faces=[];self._set_mode(SELECTED_MODE)
        if names:
            self.selected_faces=list(dict.fromkeys(self.selected_faces+names))
            self._set_mode(SELECTED_MODE)
        changed=old!=(self.source,self.selected_faces,self.mode.currentText())
        if changed:self.refresh()
        return changed

    def remove_faces(self):
        self.inputs.cancel("source")
        rows={self.face_list.row(item) for item in self.face_list.selectedItems()}
        self.selected_faces=[n for i,n in enumerate(self.selected_faces) if i not in rows]
        self.refresh()

    def clear_faces(self):
        self.inputs.cancel("source");self.selected_faces=[];self.refresh()

    def addSelection(self,docname,objname,subname,point):
        self.inputs.handle(docname,objname,subname,point)

    def refresh(self,*_):
        self.source_label.setText(self.source.Label if self.source else "None")
        mode=self.mode.currentText()
        self.face_group.setVisible(mode==SELECTED_MODE)
        self.face_list.clear();self.face_list.addItems(self.selected_faces)
        self.remove_button.setEnabled(bool(self.selected_faces));self.clear_button.setEnabled(bool(self.selected_faces))
        self.parts_list.clear();self.valid=False
        try:
            parts=split_source(self.source,mode,self.selected_faces)
            kind="Region" if mode=="By Region" else "Face"
            for i,part in enumerate(parts,1):
                label=("Remaining","Separated")[i-1] if mode==SELECTED_MODE else "{} {}".format(kind,i)
                topology=" (disconnected compound)" if part.ShapeType=="Compound" else ""
                self.parts_list.addItem("{}  —  {} face(s), {:.3f} mm²{}".format(
                    label,len(part.Faces),part.Area,topology))
            self.valid=True
            if mode==SELECTED_MODE:
                self.status.setText("Detach {} face(s); keep {} face(s). Two linked surface objects will be created.".format(
                    len(parts[1].Faces),len(parts[0].Faces)))
            else:self.status.setText("{} independent linked surface objects will be created.".format(len(parts)))
        except Exception as exc:self.status.setText(str(exc),error=True)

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
        try:
            self.outputs=create_unstitch(self.doc,self.source,self.mode.currentText(),self.selected_faces)
            for obj in self.outputs:
                if obj.ViewObject:UnstitchViewProvider(obj.ViewObject)
            self.doc.recompute()
            if any(o.StatusMessage!="OK" for o in self.outputs):raise ValueError("Could not create every output surface.")
            if self.hide.isChecked() and self.source.ViewObject:self.source.ViewObject.Visibility=False
        except Exception as exc:
            # Never keep a partially generated decomposition.
            for obj in reversed(self.outputs):
                if self.doc.getObject(obj.Name):self.doc.removeObject(obj.Name)
            self.outputs=[];self.status.setText(str(exc),error=True);return False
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
                "ToolTip":"Detach selected faces as one surface group, keeping the other faces together; optionally split all regions or faces"}
    def IsActive(self):return App.ActiveDocument is not None and not Gui.Control.activeDialog()
    def Activated(self):
        doc=App.ActiveDocument
        if not doc or Gui.Control.activeDialog():return
        initial=selected_entries(doc)
        doc.openTransaction("Create Unstitch")
        try:
            panel=UnstitchPanel(doc)
            panel.inputs.prefill("source",initial)
            Gui.Control.showDialog(panel)
        except Exception as exc:
            doc.abortTransaction();App.Console.PrintError("Campsmith Unstitch: "+str(exc)+"\n")

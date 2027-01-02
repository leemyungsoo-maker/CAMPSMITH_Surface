# SPDX-License-Identifier: LGPL-2.1-or-later
"""Live editable Mirror and Fillet panels."""
import FreeCAD as App
import FreeCADGui as Gui
from .task_status import StatusLabel
from .gui import QtWidgets,subobject_ref
from .input_selection import InputSelection,selected_entries,recompute_preview
from .edit import PLANES,FILLET_MODES,create_mirror,create_fillet,plane_from_ref,is_datum_plane
from . import icon_path,SURFACE_COLOR,SURFACE_LINE_COLOR


def selection(doc,exclude=None,entries=None):
    return [(o,n) for o,n,_ in (selected_entries(doc,exclude) if entries is None else entries) if hasattr(o,"Shape") and o.Shape.Faces]


class EditPanel:
    def __init__(self,obj,kind):
        self.obj,self.doc,self.kind=obj,obj.Document,kind
        self.finished=False;self.hidden={};self.observing=False
        self.inputs=InputSelection(self,self.pick_role_changed)
        self.form=QtWidgets.QWidget();self.form.setWindowTitle(kind)
        layout=QtWidgets.QVBoxLayout(self.form)
        self.source=QtWidgets.QLabel();self.source.setWordWrap(True);layout.addWidget(self.source)
        btn=QtWidgets.QPushButton("Use selected "+("object" if kind=="Mirror" else "edges"));layout.addWidget(btn);self.pick_button=btn
        self.inputs.bind("source",btn,self.register_source,"Select geometry from one source object.",multi=kind=="Fillet",batch=kind=="Fillet")
        if kind=="Fillet":
            clear=QtWidgets.QPushButton("Clear edges");clear.clicked.connect(self.clear_edges);layout.addWidget(clear)
        form=QtWidgets.QFormLayout();layout.addLayout(form)
        if kind=="Mirror":
            self.mode=QtWidgets.QComboBox();self.mode.addItems(PLANES);self.mode.setCurrentIndex(PLANES.index(str(obj.Plane)))
            form.addRow("Plane",self.mode)
            self.offset=QtWidgets.QDoubleSpinBox();self.offset.setRange(-1e6,1e6);self.offset.setDecimals(3);self.offset.setSuffix(" mm");self.offset.setValue(obj.Offset.Value)
            form.addRow("Offset",self.offset)
            self.face=QtWidgets.QLabel();self.face.setWordWrap(True);form.addRow("Support",self.face)
            btn=QtWidgets.QPushButton("Use selected plane / face");layout.addWidget(btn)
            self.inputs.bind("plane",btn,self.register_face,"Select one datum plane or planar face.",multi=False)
            self.mode.currentIndexChanged.connect(self.refresh);self.offset.valueChanged.connect(self.refresh)
        else:
            self.mode=QtWidgets.QComboBox();self.mode.addItems(FILLET_MODES);self.mode.setCurrentIndex(FILLET_MODES.index(str(obj.Mode)))
            form.addRow("Mode",self.mode)
            self.radius=QtWidgets.QDoubleSpinBox();self.radius.setRange(.001,1e5);self.radius.setDecimals(3);self.radius.setSuffix(" mm");self.radius.setValue(obj.Radius.Value);form.addRow("Radius",self.radius)
            self.radius_label=form.labelForField(self.radius)
            self.auto_radius=QtWidgets.QLabel();form.addRow("Computed radius",self.auto_radius)
            self.auto_radius_label=form.labelForField(self.auto_radius)
            self.instructions=QtWidgets.QLabel("Select the two opposite edges of the face to round away (Ctrl for multi-selection).");self.instructions.setWordWrap(True);layout.addWidget(self.instructions)
            self.show_source=QtWidgets.QPushButton("Show source for selection");layout.addWidget(self.show_source)
            self.show_source.clicked.connect(self.show_source_for_selection)
            self.hide=QtWidgets.QCheckBox("Hide source on OK");self.hide.setChecked(True);layout.addWidget(self.hide)
            self.mode.currentIndexChanged.connect(self.refresh)
            self.radius.valueChanged.connect(self.refresh)
        self.status=StatusLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        self.refresh()
        try:Gui.Selection.addObserver(self);self.observing=True
        except Exception:pass

    def getStandardButtons(self):
        buttons=QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel
        return int(getattr(buttons,"value",buttons))

    def pick(self):self.inputs.request("source")

    def pick_face(self):self.inputs.request("plane")

    def clear_edges(self):
        self.inputs.cancel("source");self.restore_sources();self.obj.Edges=None;self.refresh()

    def pick_role_changed(self,role):
        if self.kind=="Fillet":
            if role=="source":self.show_source_for_selection()
            elif not self.finished:self.refresh()

    def register_source(self,entries):
        refs=selection(self.doc,self.obj,entries)
        if not refs or len({o.Name for o,_ in refs})!=1:return False
        if self.kind=="Mirror":
            if self.obj.Source==refs[0][0]:return False
            self.obj.Source=refs[0][0]
        else:
            names=list(dict.fromkeys(n for _,n in refs if n.startswith("Edge")))
            if not names:return False
            old=self.obj.Edges
            if old and old[0]==refs[0][0]:names=list(dict.fromkeys(list(old[1])+names))
            if self.mode.currentText()=="Full Round" and len(names)>2:
                raise ValueError("Full Round needs two edges; clear the previous edges to choose a new pair.")
            ref=(refs[0][0],names)
            if old==ref:return False
            self.restore_sources();self.obj.Edges=ref
        self.refresh();return True

    def register_face(self,entries):
        refs=[]
        for o,n,_ in entries:
            if is_datum_plane(o):n=""
            try:
                if plane_from_ref((o,[n])) is not None:refs.append((o,n))
            except Exception:pass
        if len(refs)!=1:return False
        ref=(refs[0][0],[refs[0][1]])
        if self.obj.PlaneFace==ref and self.mode.currentIndex()==3:return False
        self.obj.PlaneFace=ref;self.mode.setCurrentIndex(3);self.refresh();return True

    def addSelection(self,docname,objname,subname,point):
        self.inputs.handle(docname,objname,subname,point)

    def cleanup(self):
        self.inputs.cancel()
        if self.observing:
            try:Gui.Selection.removeObserver(self)
            except Exception:pass
            self.observing=False

    def refresh(self,*_):
        if self.kind=="Mirror":
            self.obj.Plane=self.mode.currentText();self.obj.Offset=self.offset.value()
            self.source.setText(self.obj.Source.Label if self.obj.Source else "No source")
            ref=self.obj.PlaneFace
            self.face.setText(ref[0].Label+(" / "+", ".join(n for n in ref[1] if n) if any(ref[1]) else "") if ref and ref[0] else "None")
        else:
            if self.mode.currentText()!="Full Round":self.obj.Radius=self.radius.value()
            ref=self.obj.Edges
            self.source.setText(ref[0].Label+" / "+", ".join(ref[1]) if ref and ref[0] else "No edges")
            self.obj.Mode=self.mode.currentText()
            full=str(self.obj.Mode)=="Full Round"
            self.radius.setEnabled(not full)
            self.radius.setVisible(not full)
            self.radius_label.setVisible(not full)
            self.instructions.setVisible(full)
            self.auto_radius.setVisible(full)
            self.auto_radius_label.setVisible(full)
        if self.kind=="Mirror":
            ready=bool(self.obj.Source) and (self.mode.currentIndex()!=3 or bool(self.obj.PlaneFace))
            message="Select the mirror source and, if needed, its reference plane."
        else:
            needed=2 if full else 1
            ready=bool(ref and ref[0] and len(ref[1])>=needed)
            message="Select two opposite edges for Full Round." if full else "Select fillet edges on one object."
        recompute_preview(self,ready,message)
        self.valid=self.obj.StatusMessage=="OK" and not self.obj.Shape.isNull()
        if self.kind=="Fillet":
            ref=self.obj.Edges
            selecting=self.inputs.role=="source"
            self.obj.ViewObject.Visibility=self.valid and not selecting
            self.auto_radius.setText("%.6g mm"%self.obj.ComputedRadius.Value if self.valid and full else "—")
            self.show_source.setEnabled(bool(ref and ref[0]))
            if self.valid and ref and ref[0] and not selecting:
                o=ref[0]
                if o.Name not in self.hidden:self.hidden[o.Name]=o.ViewObject.Visibility
                o.ViewObject.Visibility=False
            elif selecting:self.show_source_for_selection()
            else:self.restore_sources()
        self.status.setText(self.kind+" preview ready" if self.valid else self.obj.StatusMessage,error=not self.valid)

    def show_source_for_selection(self):
        if self.kind!="Fillet":return
        ref=self.obj.Edges
        if ref and ref[0]:
            o=ref[0]
            if o.Name not in self.hidden:self.hidden[o.Name]=o.ViewObject.Visibility
            o.ViewObject.Visibility=True
            self.obj.ViewObject.Visibility=False

    def restore_sources(self):
        for name,visible in self.hidden.items():
            obj=self.doc.getObject(name)
            if obj and obj.ViewObject:obj.ViewObject.Visibility=visible
        self.hidden.clear()

    def accept(self):
        self.refresh()
        if not self.valid:return False
        if self.kind=="Fillet" and self.hide.isChecked() and self.obj.Edges:
            self.obj.Edges[0].ViewObject.Visibility=False
        if self.kind=="Fillet" and not self.hide.isChecked():self.restore_sources()
        self.finished=True;self.cleanup();self.doc.commitTransaction();Gui.Control.closeDialog();return True

    def reject(self):
        if not self.finished:self.finished=True;self.cleanup();self.restore_sources();self.doc.abortTransaction();self.doc.recompute()
        Gui.Control.closeDialog();return True


class EditViewProvider:
    def __init__(self,vobj,kind):
        self.kind=kind;vobj.Proxy=self;vobj.ShapeColor=SURFACE_COLOR;vobj.LineColor=SURFACE_LINE_COLOR
    def getIcon(self):return icon_path(self.kind.lower()+".svg")
    def claimChildren(self):return []
    def doubleClicked(self,vobj):
        if Gui.Control.activeDialog():return False
        obj=vobj.Object;obj.Document.openTransaction("Edit "+self.kind)
        try:Gui.Control.showDialog(EditPanel(obj,self.kind))
        except Exception:obj.Document.abortTransaction();raise
        return True
    def dumps(self):return self.kind
    def loads(self,state):self.kind=state or "Mirror"


class EditCommand:
    def __init__(self,kind):self.kind=kind
    def GetResources(self):
        return {"Pixmap":icon_path(self.kind.lower()+".svg"),"MenuText":self.kind,
                "ToolTip":"Mirror a surface or solid with live preview" if self.kind=="Mirror" else "Round shared edges or replace a middle face with a Full Round"}
    def IsActive(self):return App.ActiveDocument is not None and not Gui.Control.activeDialog()
    def Activated(self):
        doc=App.ActiveDocument
        if not doc or Gui.Control.activeDialog():return
        initial=selected_entries(doc)
        doc.openTransaction("Create "+self.kind)
        try:
            if self.kind=="Mirror":obj=create_mirror(doc)
            else:obj=create_fillet(doc)
            EditViewProvider(obj.ViewObject,self.kind);panel=EditPanel(obj,self.kind)
            if self.kind=="Mirror":
                panel.inputs.prefill("source",[e for e in initial if not is_datum_plane(e[0])])
                if obj.Source:
                    panel.inputs.prefill("plane",[e for e in initial if is_datum_plane(e[0])])
            else:panel.inputs.prefill("source",initial)
            Gui.Control.showDialog(panel)
        except Exception as exc:
            doc.abortTransaction();App.Console.PrintError("Campsmith "+self.kind+": "+str(exc)+"\n")

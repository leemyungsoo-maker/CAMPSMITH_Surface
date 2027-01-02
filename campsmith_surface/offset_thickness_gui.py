# SPDX-License-Identifier: LGPL-2.1-or-later
"""Manual-preview editors for independent Offset Surface and Thickness."""
import FreeCAD as App
import FreeCADGui as Gui
from .task_status import StatusLabel
from .gui import QtWidgets,subobject_ref
from .offset_thickness import JOINS,DIRECTIONS,create_wall
from . import icon_path,SURFACE_COLOR,SURFACE_LINE_COLOR


def selected_source(doc,exclude=None):
    refs=[]
    for sel in Gui.Selection.getSelectionEx():
        if not sel.Object or sel.Object.Document!=doc:continue
        for name in sel.SubElementNames or [""]:
            obj,sub=subobject_ref(sel.Object,name)
            if obj==exclude or not hasattr(obj,"Shape") or not obj.Shape.Faces:continue
            if sub and not sub.startswith("Face"):continue
            refs.append((obj,sub))
    if not refs:return None
    obj=refs[0][0]
    if any(o!=obj for o,_ in refs):raise ValueError("Select a single source object. Stitch loose surfaces first.")
    names=[] if any(not n for _,n in refs) else list(dict.fromkeys(n for _,n in refs))
    return (obj,names)


class WallPanel:
    def __init__(self,obj,kind):
        self.obj,self.doc,self.kind=obj,obj.Document,kind
        self.finished=False;self.valid=False;self.dirty=True;self.hidden={}
        self.ref=obj.Source
        self.original_visibility=obj.ViewObject.Visibility if obj.ViewObject else None
        self.form=QtWidgets.QWidget();self.form.setWindowTitle("Thickness" if kind=="Thickness" else "Offset Surface")
        layout=QtWidgets.QVBoxLayout(self.form)
        self.source=QtWidgets.QLabel();self.source.setWordWrap(True);layout.addWidget(self.source)
        row=QtWidgets.QHBoxLayout()
        use=QtWidgets.QPushButton("Use selected object / faces");use.clicked.connect(self.pick);row.addWidget(use)
        clear=QtWidgets.QPushButton("Clear");clear.clicked.connect(self.clear);row.addWidget(clear);layout.addLayout(row)
        self.selection_hint=QtWidgets.QLabel();self.selection_hint.setWordWrap(True);layout.addWidget(self.selection_hint)
        grid=QtWidgets.QFormLayout();layout.addLayout(grid)
        self.amount=QtWidgets.QDoubleSpinBox();self.amount.setDecimals(4);self.amount.setRange(.0001,1e5);self.amount.setValue(obj.Distance.Value);self.amount.setSuffix(" mm");grid.addRow("Thickness" if kind=="Thickness" else "Distance",self.amount)
        if kind=="Thickness":
            self.direction=QtWidgets.QComboBox();self.direction.addItems(DIRECTIONS);self.direction.setCurrentText(str(obj.Direction));grid.addRow("Direction",self.direction);self.direction.currentIndexChanged.connect(self.changed)
        else:
            self.reverse=QtWidgets.QCheckBox("Reverse normal direction");self.reverse.setChecked(obj.Reversed);grid.addRow(self.reverse);self.reverse.toggled.connect(self.changed)
        self.corners=QtWidgets.QComboBox();self.corners.addItems(JOINS);self.corners.setCurrentText(str(obj.Corners));grid.addRow("Corners",self.corners);self.corners.setToolTip("Direct offset only; native solid hollowing uses kernel corner settings.")
        self.tolerance=QtWidgets.QDoubleSpinBox();self.tolerance.setDecimals(7);self.tolerance.setRange(.0000001,.01);self.tolerance.setSingleStep(.0001);self.tolerance.setValue(obj.Tolerance.Value);self.tolerance.setSuffix(" mm");grid.addRow("Tolerance",self.tolerance)
        self.refine=QtWidgets.QCheckBox("Refine result");self.refine.setChecked(obj.Refine);grid.addRow(self.refine)
        self.hide=QtWidgets.QCheckBox("Hide source on OK");self.hide.setChecked(True);layout.addWidget(self.hide)
        self.preview=QtWidgets.QPushButton("Update preview");self.preview.clicked.connect(self.refresh);layout.addWidget(self.preview)
        self.status=StatusLabel("Set the parameters, then update the preview.");self.status.setWordWrap(True);layout.addWidget(self.status)
        for w in (self.amount,self.tolerance):w.valueChanged.connect(self.changed)
        self.corners.currentIndexChanged.connect(self.changed);self.refine.toggled.connect(self.changed)
        self.sync()
        # Explicit preview is used for expensive offsets rather than recomputing
        # on every key press. This does not imply the native solver is interruptible.

    def sync(self):
        ref=self.ref
        if ref and ref[0]:
            names=[n for n in ref[1] if n]
            self.source.setText(ref[0].Label+(" / "+", ".join(names) if names else ""))
            solid=bool(ref[0].Shape.Solids)
            self.corners.setEnabled(not (self.kind=="Thickness" and solid))
            self.selection_hint.setText("On a solid, selected faces become openings." if self.kind=="Thickness" and solid else "Whole connected surface, or selected connected faces.")
            if self.kind=="Thickness":
                model=self.direction.model();item=model.item(2) if hasattr(model,"item") else None
                if item:item.setEnabled(not solid)
                if solid and self.direction.currentIndex()==2:self.direction.setCurrentIndex(1)
        else:self.source.setText("No source");self.selection_hint.setText("Select a connected surface or one solid.")

    def pick(self):
        try:
            ref=selected_source(self.doc,self.obj)
            if not ref:raise ValueError("Select one object or its faces.")
            self.ref=ref;self.sync();self.changed()
        except Exception as ex:self.status.setText(str(ex),error=True)

    def clear(self):
        self.ref=None;self.sync();self.changed()

    def restore(self):
        for name,vis in self.hidden.items():
            o=self.doc.getObject(name)
            if o and o.ViewObject:o.ViewObject.Visibility=vis
        self.hidden.clear()

    def changed(self,*_):
        self.dirty=True;self.valid=False;self.restore()
        if self.obj.ViewObject:self.obj.ViewObject.Visibility=False
        self.status.setText("Parameters changed — update preview.")

    def refresh(self,*_):
        self.restore()
        self.obj.Source=self.ref if self.ref else None
        self.obj.Distance=self.amount.value();self.obj.Tolerance=self.tolerance.value()
        self.obj.Corners=self.corners.currentText();self.obj.Refine=self.refine.isChecked()
        if self.kind=="Thickness":self.obj.Direction=self.direction.currentText()
        else:self.obj.Reversed=self.reverse.isChecked()
        self.doc.recompute()
        self.valid=self.obj.StatusMessage=="OK" and not self.obj.Shape.isNull()
        self.dirty=False
        if self.obj.ViewObject:self.obj.ViewObject.Visibility=self.valid
        if self.valid:
            if self.ref and self.ref[0].ViewObject:
                o=self.ref[0];self.hidden[o.Name]=o.ViewObject.Visibility;o.ViewObject.Visibility=False
            t=self.obj.MaximumTolerance.Value
            status="Preview ready — "+self.obj.Method+"\nDetailed geometry check passed.\nBRep tolerance: {:.6g} mm".format(t)
            if t>self.obj.Tolerance.Value*(1+1e-8):status+=" (above requested tolerance)"
            self.status.setText(status)
        else:self.status.setText(self.obj.StatusMessage or "No valid result.",error=True)

    def getStandardButtons(self):
        b=QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel;return int(getattr(b,"value",b))

    def accept(self):
        if self.finished:return True
        if self.dirty:self.refresh()
        if not self.valid:return False
        if not self.hide.isChecked():self.restore()
        self.finished=True;self.doc.commitTransaction();Gui.Control.closeDialog();return True

    def reject(self):
        if not self.finished:
            self.finished=True;self.restore();name=self.obj.Name;self.doc.abortTransaction();self.doc.recompute()
            obj=self.doc.getObject(name)
            if obj and obj.ViewObject and self.original_visibility is not None:obj.ViewObject.Visibility=self.original_visibility
        Gui.Control.closeDialog();return True


class WallViewProvider:
    def __init__(self,vobj,kind):
        self.kind=kind;vobj.Proxy=self;vobj.ShapeColor=SURFACE_COLOR;vobj.LineColor=SURFACE_LINE_COLOR
    def getIcon(self):return icon_path(self.kind.lower()+".svg")
    def claimChildren(self):return []
    def doubleClicked(self,vobj):
        if Gui.Control.activeDialog():return False
        obj=vobj.Object;obj.Document.openTransaction("Edit "+obj.Label)
        try:Gui.Control.showDialog(WallPanel(obj,self.kind))
        except Exception:obj.Document.abortTransaction();raise
        return True
    def dumps(self):return self.kind
    def loads(self,state):self.kind=state or "Thickness"


class WallCommand:
    def __init__(self,kind):self.kind=kind
    def GetResources(self):
        title="Thickness" if self.kind=="Thickness" else "Offset Surface"
        return {"Pixmap":icon_path(self.kind.lower()+".svg"),"MenuText":title,
                "ToolTip":"Thicken surfaces into a solid or hollow a solid" if self.kind=="Thickness" else "Offset connected surfaces along their normals"}
    def IsActive(self):return App.ActiveDocument is not None and not Gui.Control.activeDialog()
    def Activated(self):
        doc=App.ActiveDocument
        if not doc or Gui.Control.activeDialog():return
        doc.openTransaction("Create "+self.kind)
        try:
            ref=selected_source(doc)
            obj=create_wall(doc,self.kind,ref);WallViewProvider(obj.ViewObject,self.kind)
            Gui.Control.showDialog(WallPanel(obj,self.kind))
        except Exception as exc:
            doc.abortTransaction();App.Console.PrintError("Campsmith "+self.kind+": "+str(exc)+"\n")

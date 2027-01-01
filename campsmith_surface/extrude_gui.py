# SPDX-License-Identifier: LGPL-2.1-or-later
"""Task panel for normal and tapered surface extrusion."""
import FreeCAD as App
import FreeCADGui as Gui
from .gui import QtWidgets, selected_profiles, subobject_ref, chain_preference
from .loft import normalize_refs
from .extrude import create_extrude, planar_profile_edge_names
from .selection_preview import ChainOverlay,flatten_refs
from . import icon_path, SURFACE_COLOR, SURFACE_LINE_COLOR


class ExtrudePanel:
    def __init__(self,obj):
        self.obj,self.doc=obj,obj.Document
        self.refs=[(o,[n for n in ns if n]) for o,ns in obj.Profile]
        self.finished=False;self.observing=False;self.overlay=ChainOverlay()
        self.form=QtWidgets.QWidget();self.form.setWindowTitle("Surface Extrude")
        layout=QtWidgets.QVBoxLayout(self.form)
        layout.addWidget(QtWidgets.QLabel("Profile (one planar wire)"))
        self.list=QtWidgets.QListWidget();self.list.setMaximumHeight(100);layout.addWidget(self.list)
        self.chain=QtWidgets.QCheckBox("Chain Selection");self.chain.setChecked(chain_preference())
        self.chain.setToolTip("Select connected edges on the picked profile plane only.")
        self.chain.toggled.connect(self.removePreselection);layout.addWidget(self.chain)
        row=QtWidgets.QHBoxLayout()
        for title,fn in (("Add selection",self.add_selection),("Remove",self.remove),("Clear",self.clear)):
            button=QtWidgets.QPushButton(title);button.clicked.connect(fn);row.addWidget(button)
        layout.addLayout(row)
        grid=QtWidgets.QFormLayout()
        self.length=QtWidgets.QDoubleSpinBox();self.length.setRange(.001,1000000.)
        self.length.setDecimals(3);self.length.setSuffix(" mm");self.length.setValue(obj.Length.Value)
        grid.addRow("Length",self.length)
        self.reverse=QtWidgets.QCheckBox("Reverse direction");self.reverse.setChecked(obj.Reversed)
        grid.addRow(self.reverse)
        self.taper=QtWidgets.QDoubleSpinBox();self.taper.setRange(-88.9,88.9);self.taper.setDecimals(2)
        self.taper.setSuffix("°");self.taper.setValue(obj.TaperAngle);grid.addRow("Taper angle",self.taper)
        self.fillet=QtWidgets.QCheckBox("Start fillet");self.fillet.setChecked(obj.FilletRadius.Value>0)
        grid.addRow(self.fillet)
        self.radius=QtWidgets.QDoubleSpinBox();self.radius.setRange(.001,100000.)
        self.radius.setDecimals(3);self.radius.setSuffix(" mm");self.radius.setValue(obj.FilletRadius.Value or 1.)
        grid.addRow("Radius",self.radius)
        layout.addLayout(grid)
        hint=QtWidgets.QLabel("Positive taper expands a closed profile. Start fillet blends from the sketch normal or adjacent surface slope into the taper. Open surfaces only.")
        hint.setWordWrap(True);layout.addWidget(hint)
        self.status=QtWidgets.QLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        for control in (self.length,self.taper,self.radius):control.valueChanged.connect(self.refresh)
        for control in (self.reverse,self.fillet):control.toggled.connect(self.refresh)
        self.sync();self.refresh()
        try:Gui.Selection.addObserver(self);self.observing=True
        except Exception:pass

    def getStandardButtons(self):
        buttons=QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel
        return int(getattr(buttons,"value",buttons))

    def sync(self):
        self.list.clear()
        for obj,names in self.refs:self.list.addItem(obj.Label+(" ["+", ".join(names)+"]" if names else ""))

    def add_refs(self,refs):
        changed=False
        for obj,names in refs:
            if obj==self.obj:continue
            existing=next((r for r in self.refs if r[0]==obj),None)
            if existing is None:
                self.refs.append((obj,list(names)));changed=True
            elif not names and existing[1]:
                existing[1][:]=[];changed=True
            elif existing[1]:
                new=[n for n in names if n not in existing[1]]
                existing[1].extend(new);changed|=bool(new)
        if changed:self.sync();self.refresh()

    def setPreselection(self,docname,objname,subname,*_):
        self.overlay.hover_from(self,docname,objname,subname,planar_profile_edge_names)
    def removePreselection(self,*_):self.overlay.hover([])

    def addSelection(self,docname,objname,subname,point):
        if self.finished or not self.chain.isChecked() or docname!=self.doc.Name:return
        source=self.doc.getObject(objname)
        if source is None:return
        obj,sub=subobject_ref(source,subname)
        if obj==self.obj or not hasattr(obj,"Shape") or not sub.startswith("Edge"):return
        try:self.add_refs([(obj,planar_profile_edge_names(obj,sub))])
        except Exception as exc:self.status.setText(str(exc))

    def add_selection(self):
        try:self.add_refs(selected_profiles(self.doc,self.obj,self.chain.isChecked(),planar_profile_edge_names))
        except Exception as exc:self.status.setText(str(exc))

    def remove(self):
        if self.list.currentRow()>=0:
            self.refs.pop(self.list.currentRow());self.sync();self.refresh()

    def clear(self):
        self.refs=[];self.sync();self.refresh()

    def refresh(self,*_):
        self.overlay.selected(flatten_refs(self.refs))
        enabled=abs(self.taper.value())>1e-8
        self.fillet.setEnabled(enabled);self.radius.setEnabled(enabled and self.fillet.isChecked())
        self.obj.Profile=normalize_refs(self.refs)
        self.obj.Length=self.length.value();self.obj.Reversed=self.reverse.isChecked();self.obj.TaperAngle=self.taper.value()
        self.obj.FilletRadius=self.radius.value() if enabled and self.fillet.isChecked() else 0.
        self.doc.recompute()
        self.valid=self.obj.StatusMessage=="OK" and not self.obj.Shape.isNull()
        self.status.setText(("Preview ready — "+str(len(self.obj.Shape.Faces))+" face(s).\n"+
                             self.obj.GeometryMethod+"\n"+self.obj.StartContinuity)
                            if self.valid else self.obj.StatusMessage or "Select a planar profile.")

    def cleanup(self):
        self.overlay.close()
        if self.observing:
            try:Gui.Selection.removeObserver(self)
            except Exception:pass
            self.observing=False

    def accept(self):
        if self.finished:return True
        self.refresh()
        if not self.valid:return False
        self.finished=True;self.cleanup();self.doc.commitTransaction();Gui.Control.closeDialog();return True

    def reject(self):
        if not self.finished:
            self.finished=True;self.cleanup();self.doc.abortTransaction();self.doc.recompute()
        Gui.Control.closeDialog();return True


class ExtrudeViewProvider:
    def __init__(self,vobj):
        vobj.Proxy=self;vobj.ShapeColor=SURFACE_COLOR;vobj.LineColor=SURFACE_LINE_COLOR
    def getIcon(self):return icon_path("extrude.svg")
    def doubleClicked(self,vobj):
        if Gui.Control.activeDialog():return False
        obj=vobj.Object;obj.Document.openTransaction("Edit Surface Extrude")
        try:Gui.Control.showDialog(ExtrudePanel(obj))
        except Exception:obj.Document.abortTransaction();raise
        return True
    def dumps(self):return None
    def loads(self,state):pass


class ExtrudeCommand:
    def GetResources(self):
        return {"Pixmap":icon_path("extrude.svg"),"MenuText":"Extrude",
                "ToolTip":"Extrude a planar sketch or surface boundary, with optional taper and start fillet"}
    def IsActive(self):return App.ActiveDocument is not None and not Gui.Control.activeDialog()
    def Activated(self):
        doc=App.ActiveDocument
        if not doc or Gui.Control.activeDialog():return
        doc.openTransaction("Create Surface Extrude")
        try:
            obj=create_extrude(doc,selected_profiles(doc,chain=chain_preference(),chain_resolver=planar_profile_edge_names))
            ExtrudeViewProvider(obj.ViewObject);Gui.Control.showDialog(ExtrudePanel(obj))
        except Exception as exc:
            doc.abortTransaction();App.Console.PrintError("Campsmith Surface Extrude: "+str(exc)+"\n")

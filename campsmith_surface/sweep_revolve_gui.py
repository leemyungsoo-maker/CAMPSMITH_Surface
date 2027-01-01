# SPDX-License-Identifier: LGPL-2.1-or-later
"""Distinct CAMPSMITH task panels for Sweep and Revolve."""
import FreeCAD as App
import FreeCADGui as Gui
from .gui import QtWidgets, selected_profiles, subobject_ref, chain_preference
from .loft import normalize_refs, profile_edge_names, connected_edge_names
from .sweep_revolve import (ORIENTATIONS,TRANSITIONS,GUIDE_MODES,AXES,create_sweep,create_revolve,axis_from_ref,sweep_sections)
from . import SURFACE_COLOR,SURFACE_LINE_COLOR,icon_path
from .selection_preview import ChainOverlay, flatten_refs


class SurfaceMotionPanel:
    def __init__(self,obj,kind):
        self.obj,self.doc,self.kind=obj,obj.Document,kind
        self.finished=False;self.observing=False
        self.form=QtWidgets.QWidget();self.form.setWindowTitle("Surface "+kind)
        layout=QtWidgets.QVBoxLayout(self.form)
        self.refs={name:[(o,[n for n in names if n]) for o,names in getattr(obj,name)] for name in (("Profile","Path","Guide") if kind=="Sweep" else ("Profile",))}
        self.lists={};self.target="Profile"
        self.overlay=ChainOverlay()
        self.chain=QtWidgets.QCheckBox("Chain Selection");self.chain.setChecked(chain_preference());layout.addWidget(self.chain)
        for name in self.refs:
            box=QtWidgets.QGroupBox("Profiles" if kind=="Sweep" and name=="Profile" else name+(" (optional)" if name=="Guide" else ""))
            group=QtWidgets.QVBoxLayout(box);listing=QtWidgets.QListWidget();listing.setMaximumHeight(80)
            listing.itemSelectionChanged.connect(lambda n=name:self.set_target(n))
            group.addWidget(listing);self.lists[name]=listing
            row=QtWidgets.QHBoxLayout()
            add=QtWidgets.QPushButton("Use selected "+name.lower());add.clicked.connect(lambda _,n=name:self.pick(n));row.addWidget(add)
            if kind=="Sweep" and name=="Profile":
                remove=QtWidgets.QPushButton("Remove");remove.clicked.connect(self.remove_profiles);row.addWidget(remove)
                listing.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
            clear=QtWidgets.QPushButton("Clear");clear.clicked.connect(lambda _,n=name:self.clear(n));row.addWidget(clear)
            group.addLayout(row);layout.addWidget(box)
        grid=QtWidgets.QFormLayout();layout.addLayout(grid)
        if kind=="Sweep":
            self.orientation=self.combo(grid,"Orientation",ORIENTATIONS,str(obj.Orientation))
            self.transition=self.combo(grid,"Corners",TRANSITIONS,str(obj.Transition))
            self.guide_mode=self.combo(grid,"Guide mode",GUIDE_MODES,str(obj.GuideMode))
            self.correct=QtWidgets.QCheckBox("Align section normal to path");self.correct.setChecked(obj.CorrectSection);grid.addRow(self.correct)
            self.reverse=QtWidgets.QCheckBox("Reverse path");self.reverse.setChecked(obj.ReversePath);grid.addRow(self.reverse)
            self.correct.toggled.connect(self.refresh);self.reverse.toggled.connect(self.refresh)
        else:
            self.axis=self.combo(grid,"Axis",AXES,str(obj.Axis))
            self.axis_label=QtWidgets.QLabel();self.axis_label.setWordWrap(True);grid.addRow("Reference",self.axis_label)
            pick=QtWidgets.QPushButton("Use selected straight edge or datum axis");pick.clicked.connect(self.pick_axis);layout.addWidget(pick)
            self.angle=QtWidgets.QDoubleSpinBox();self.angle.setDecimals(3);self.angle.setRange(.001,360.);self.angle.setSuffix("°");self.angle.setValue(obj.Angle.Value);grid.addRow("Angle",self.angle)
            self.reverse=QtWidgets.QCheckBox("Reverse direction");self.reverse.setChecked(obj.Reversed);grid.addRow(self.reverse)
            self.symmetric=QtWidgets.QCheckBox("Symmetric angle");self.symmetric.setChecked(obj.Symmetric);grid.addRow(self.symmetric)
            self.angle.valueChanged.connect(self.refresh);self.reverse.toggled.connect(self.refresh);self.symmetric.toggled.connect(self.angle_mode_changed)
            self.angle.blockSignals(True);self.angle.setMaximum(180. if obj.Symmetric else 360.);self.angle.blockSignals(False)
            self.angle.setToolTip("When symmetric, this is the angle on each side.")
        hint=QtWidgets.QLabel("Select one or more profile sections, then one connected path and optional guide. One section must be at the path start." if kind=="Sweep" else "Rotate the profile about a standard axis, line edge, or datum axis. Creates surfaces, not caps.")
        hint.setWordWrap(True);layout.addWidget(hint)
        self.status=QtWidgets.QLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        self.chain.toggled.connect(self.clear_hover)
        self.sync();self.refresh()
        try:Gui.Selection.addObserver(self);self.observing=True
        except Exception:pass

    def angle_mode_changed(self,*_):
        self.angle.blockSignals(True)
        self.angle.setMaximum(180. if self.symmetric.isChecked() else 360.)
        self.angle.blockSignals(False);self.refresh()

    def combo(self,grid,label,items,value):
        w=QtWidgets.QComboBox();w.addItems(items);w.setCurrentText(value);grid.addRow(label,w);w.currentIndexChanged.connect(self.refresh);return w

    def set_target(self,name):self.target=name

    def resolver(self,obj,sub):
        return profile_edge_names(obj,sub) if self.target=="Profile" else connected_edge_names(obj,sub)

    def pick(self,name):
        self.target=name
        refs=selected_profiles(self.doc,self.obj,self.chain.isChecked(),self.resolver)
        if not refs:self.status.setText("Select a connected "+name.lower()+".");return
        if self.kind=="Sweep" and name=="Profile":
            self.append_profiles(refs)
        else:self.refs[name]=refs;self.sync();self.refresh()

    def append_profiles(self,refs):
        for obj,names in refs:
            existing=next((row for row in self.refs["Profile"] if row[0]==obj),None)
            if existing is None:self.refs["Profile"].append((obj,list(names)))
            elif not names:existing[1][:]=[]
            elif existing[1]:existing[1].extend(n for n in names if n not in existing[1])
        self.sync();self.refresh()

    def remove_profiles(self):
        self.target="Profile"
        rows=sorted({self.lists["Profile"].row(item) for item in self.lists["Profile"].selectedItems()},reverse=True)
        for row in rows:self.refs["Profile"].pop(row)
        self.sync();self.refresh()

    def clear(self,name):
        self.target=name;self.refs[name]=[];self.sync();self.refresh()

    def pick_axis(self):
        refs=[]
        for sel in Gui.Selection.getSelectionEx():
            if not sel.Object or sel.Object.Document!=self.doc:continue
            for sub in sel.SubElementNames or [""]:
                o,n=subobject_ref(sel.Object,sub)
                if o==self.obj:continue
                try:axis_from_ref((o,[n]));refs.append((o,[n]))
                except Exception:pass
        if len(refs)!=1:self.status.setText("Select one straight edge or datum axis.");return
        self.obj.AxisReference=refs[0];self.axis.setCurrentText("Selected axis");self.refresh()

    def sync(self):
        for name,refs in self.refs.items():
            self.lists[name].clear()
            for obj,names in refs:self.lists[name].addItem(obj.Label+(" / "+", ".join(names) if names else ""))

    def refresh(self,*_):
        for name,refs in self.refs.items():setattr(self.obj,name,normalize_refs(refs))
        if self.kind=="Sweep":
            self.obj.Orientation=self.orientation.currentText();self.obj.Transition=self.transition.currentText()
            self.obj.GuideMode=self.guide_mode.currentText();self.obj.CorrectSection=self.correct.isChecked();self.obj.ReversePath=self.reverse.isChecked()
            self.guide_mode.setEnabled(bool(self.refs["Guide"]))
        else:
            self.obj.Axis=self.axis.currentText();self.obj.Angle=self.angle.value()
            self.obj.Reversed=self.reverse.isChecked();self.obj.Symmetric=self.symmetric.isChecked()
            ref=self.obj.AxisReference
            self.axis_label.setText(ref[0].Label+(" / "+", ".join(n for n in ref[1] if n) if any(ref[1]) else "") if ref and ref[0] else "None")
        self.overlay.selected(flatten_refs([r for group in self.refs.values() for r in group]))
        self.doc.recompute()
        self.valid=self.obj.StatusMessage=="OK" and not self.obj.Shape.isNull()
        if self.valid:
            prefix="{} profile(s) — ".format(len(sweep_sections(self.refs["Profile"]))) if self.kind=="Sweep" else ""
            self.status.setText("Preview ready — "+prefix+str(len(self.obj.Shape.Faces))+" face(s).")
        else:self.status.setText(self.obj.StatusMessage)

    def setPreselection(self,docname,objname,subname,*_):
        self.overlay.hover_from(self,docname,objname,subname,self.resolver)
    def removePreselection(self,*_):self.clear_hover()
    def clear_hover(self,*_):self.overlay.hover([])

    def addSelection(self,*_):self.pending_selection()
    def removeSelection(self,*_):self.pending_selection()
    def clearSelection(self,*_):self.pending_selection()
    def pending_selection(self):
        if self.finished:return
        accepted=flatten_refs([r for group in self.refs.values() for r in group])
        pending=flatten_refs(selected_profiles(self.doc,self.obj,True,self.resolver)) if self.chain.isChecked() else []
        self.overlay.selected(accepted+[r for r in pending if r not in accepted])

    def getStandardButtons(self):
        b=QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel;return int(getattr(b,"value",b))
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
        if not self.finished:self.finished=True;self.cleanup();self.doc.abortTransaction();self.doc.recompute()
        Gui.Control.closeDialog();return True


class MotionViewProvider:
    def __init__(self,vobj,kind):
        self.kind=kind;vobj.Proxy=self;vobj.ShapeColor=SURFACE_COLOR;vobj.LineColor=SURFACE_LINE_COLOR
    def getIcon(self):return icon_path(self.kind.lower()+".svg")
    def doubleClicked(self,vobj):
        if Gui.Control.activeDialog():return False
        obj=vobj.Object;obj.Document.openTransaction("Edit Surface "+self.kind)
        try:Gui.Control.showDialog(SurfaceMotionPanel(obj,self.kind))
        except Exception:obj.Document.abortTransaction();raise
        return True
    def dumps(self):return self.kind
    def loads(self,state):self.kind=state or "Sweep"


class MotionCommand:
    def __init__(self,kind):self.kind=kind
    def GetResources(self):
        return {"Pixmap":icon_path(self.kind.lower()+".svg"),"MenuText":self.kind,
                "ToolTip":"Sweep one or more profile sections along one path" if self.kind=="Sweep" else "Revolve a profile around an axis"}
    def IsActive(self):return App.ActiveDocument is not None and not Gui.Control.activeDialog()
    def Activated(self):
        doc=App.ActiveDocument
        if not doc or Gui.Control.activeDialog():return
        doc.openTransaction("Create Surface "+self.kind)
        try:
            refs=selected_profiles(doc,chain=chain_preference())
            # Multiple preselected sections belong to Profiles. Path and
            # Guide are assigned explicitly in the task panel, so they
            # cannot be mistaken for additional section sketches.
            obj=create_sweep(doc,refs) if self.kind=="Sweep" else create_revolve(doc,refs)
            MotionViewProvider(obj.ViewObject,self.kind);Gui.Control.showDialog(SurfaceMotionPanel(obj,self.kind))
        except Exception as exc:
            doc.abortTransaction();App.Console.PrintError("Campsmith "+self.kind+": "+str(exc)+"\n")

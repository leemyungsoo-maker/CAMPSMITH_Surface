# SPDX-License-Identifier: LGPL-2.1-or-later
"""Distinct CAMPSMITH task panels for Sweep and Revolve."""
import FreeCAD as App
import FreeCADGui as Gui
from .task_status import StatusLabel
from .gui import QtWidgets, selected_profiles, subobject_ref, chain_preference
from .loft import normalize_refs, profile_edge_names, connected_edge_names
from .sweep_revolve import (ORIENTATIONS,TRANSITIONS,GUIDE_MODES,AXES,create_sweep,create_revolve,axis_from_ref,sweep_sections)
from . import SURFACE_COLOR,SURFACE_LINE_COLOR,icon_path
from .selection_preview import ChainOverlay, flatten_refs
from .input_selection import selected_entries,InputSelection,recompute_preview


class SurfaceMotionPanel:
    def __init__(self,obj,kind):
        self.obj,self.doc,self.kind=obj,obj.Document,kind
        self.finished=False;self.observing=False
        self.form=QtWidgets.QWidget();self.form.setWindowTitle("Surface "+kind)
        layout=QtWidgets.QVBoxLayout(self.form)
        self.refs={name:[(o,[n for n in names if n]) for o,names in getattr(obj,name)] for name in (("Profile","Path","Guide") if kind=="Sweep" else ("Profile",))}
        self.lists={};self.target="Profile"
        self.overlay=ChainOverlay();self.inputs=InputSelection(self,lambda _:self.clear_hover())
        self.pick_buttons={}
        self.chain=QtWidgets.QCheckBox("Chain Selection");self.chain.setChecked(chain_preference());layout.addWidget(self.chain)
        for name in self.refs:
            box=QtWidgets.QGroupBox("Profiles" if kind=="Sweep" and name=="Profile" else name+(" (optional)" if name=="Guide" else ""))
            group=QtWidgets.QVBoxLayout(box);listing=QtWidgets.QListWidget();listing.setMaximumHeight(80)
            listing.itemSelectionChanged.connect(lambda n=name:self.set_target(n))
            group.addWidget(listing);self.lists[name]=listing
            row=QtWidgets.QHBoxLayout()
            add=QtWidgets.QPushButton("Use selected "+name.lower());row.addWidget(add);self.pick_buttons[name]=add
            self.inputs.bind(name,add,lambda e,n=name:self.register(n,e),"Select "+name.lower()+" curves.",batch=not (kind=="Sweep" and name=="Profile"))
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
            self.reverse.setToolTip("Prefer the reverse direction when both directions are possible. A profile at either end of an open path is detected automatically.")
            self.correct.toggled.connect(self.refresh);self.reverse.toggled.connect(self.refresh)
        else:
            self.axis=self.combo(grid,"Axis",AXES,str(obj.Axis))
            self.axis_label=QtWidgets.QLabel();self.axis_label.setWordWrap(True);grid.addRow("Reference",self.axis_label)
            pick=QtWidgets.QPushButton("Use selected straight edge or datum axis");layout.addWidget(pick)
            self.inputs.bind("axis",pick,self.register_axis,"Select one straight edge or datum axis.",multi=False)
            self.angle=QtWidgets.QDoubleSpinBox();self.angle.setDecimals(3);self.angle.setRange(.001,360.);self.angle.setSuffix("°");self.angle.setValue(obj.Angle.Value);grid.addRow("Angle",self.angle)
            self.reverse=QtWidgets.QCheckBox("Reverse direction");self.reverse.setChecked(obj.Reversed);grid.addRow(self.reverse)
            self.symmetric=QtWidgets.QCheckBox("Symmetric angle");self.symmetric.setChecked(obj.Symmetric);grid.addRow(self.symmetric)
            self.angle.valueChanged.connect(self.refresh);self.reverse.toggled.connect(self.refresh);self.symmetric.toggled.connect(self.angle_mode_changed)
            self.angle.blockSignals(True);self.angle.setMaximum(180. if obj.Symmetric else 360.);self.angle.blockSignals(False)
            self.angle.setToolTip("When symmetric, this is the angle on each side.")
        hint=QtWidgets.QLabel("Select open or closed profile(s), one connected path, and optional guide. For an open path, one profile must be at either endpoint; direction is detected automatically. A single profile on a closed path defines its start automatically." if kind=="Sweep" else "Rotate the profile about a standard axis, line edge, or datum axis. Creates surfaces, not caps.")
        hint.setWordWrap(True);layout.addWidget(hint)
        self.status=StatusLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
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

    def pick(self,name):self.inputs.request(name)

    def register(self,name,entries):
        self.target=name
        refs=selected_profiles(self.doc,self.obj,self.chain.isChecked(),self.resolver,entries=entries)
        if not refs:return False
        # Sections, path and guide cannot accidentally reuse the same edges.
        other=[r for key,group in self.refs.items() if key!=name for r in group]
        if any(r in flatten_refs(other) for r in flatten_refs(refs)):return False
        if self.kind=="Sweep" and name=="Profile":return self.append_profiles(refs)
        if refs==self.refs[name]:return False
        self.refs[name]=refs;self.sync();self.refresh();return True

    def append_profiles(self,refs):
        old=normalize_refs(self.refs["Profile"])
        for obj,names in refs:
            existing=next((row for row in self.refs["Profile"] if row[0]==obj),None)
            if existing is None:self.refs["Profile"].append((obj,list(names)))
            elif not names:existing[1][:]=[]
            elif existing[1]:existing[1].extend(n for n in names if n not in existing[1])
        if normalize_refs(self.refs["Profile"])==old:return False
        self.sync();self.refresh();return True

    def remove_profiles(self):
        self.target="Profile"
        rows=sorted({self.lists["Profile"].row(item) for item in self.lists["Profile"].selectedItems()},reverse=True)
        for row in rows:self.refs["Profile"].pop(row)
        self.sync();self.refresh()

    def clear(self,name):
        self.inputs.cancel(name);self.target=name;self.refs[name]=[];self.sync();self.refresh()

    def pick_axis(self):self.inputs.request("axis")

    def register_axis(self,entries):
        refs=[]
        for o,n,_ in entries:
            try:axis_from_ref((o,[n]));refs.append((o,[n]))
            except Exception:pass
        if len(refs)!=1 or (refs[0]==self.obj.AxisReference and self.axis.currentText()=="Selected axis"):return False
        self.obj.AxisReference=refs[0];self.axis.setCurrentText("Selected axis");self.refresh();return True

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
        if self.kind=="Sweep":ready=bool(self.refs["Profile"] and self.refs["Path"]);message="Select profiles and a path."
        else:ready=bool(self.refs["Profile"]) and (self.axis.currentText()!="Selected axis" or bool(self.obj.AxisReference));message="Select profile and, if needed, an axis."
        recompute_preview(self,ready,message)
        self.valid=self.obj.StatusMessage=="OK" and not self.obj.Shape.isNull()
        if self.valid:
            prefix="{} profile(s) — ".format(len(sweep_sections(self.refs["Profile"]))) if self.kind=="Sweep" else ""
            self.status.setText("Preview ready — "+prefix+str(len(self.obj.Shape.Faces))+" face(s).")
        else:self.status.setText(self.obj.StatusMessage,error=True)

    def setPreselection(self,docname,objname,subname,*_):
        if self.inputs.role in self.refs:
            self.target=self.inputs.role
            self.overlay.hover_from(self,docname,objname,subname,self.resolver)
        else:self.clear_hover()
    def removePreselection(self,*_):self.clear_hover()
    def clear_hover(self,*_):self.overlay.hover([])

    def addSelection(self,docname,objname,subname,point):
        self.inputs.handle(docname,objname,subname,point)

    def getStandardButtons(self):
        b=QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel;return int(getattr(b,"value",b))
    def cleanup(self):
        self.inputs.cancel();self.overlay.close()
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
        initial=selected_entries(doc)
        doc.openTransaction("Create Surface "+self.kind)
        try:
            obj=create_sweep(doc) if self.kind=="Sweep" else create_revolve(doc)
            MotionViewProvider(obj.ViewObject,self.kind);panel=SurfaceMotionPanel(obj,self.kind)
            panel.inputs.prefill("Profile",initial)
            Gui.Control.showDialog(panel)
        except Exception as exc:
            doc.abortTransaction();App.Console.PrintError("Campsmith "+self.kind+": "+str(exc)+"\n")

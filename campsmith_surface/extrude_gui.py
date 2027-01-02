# SPDX-License-Identifier: LGPL-2.1-or-later
"""Task panel for normal and directional surface extrusion."""
import FreeCAD as App
import FreeCADGui as Gui
from .gui import QtWidgets, selected_profiles, subobject_ref, chain_preference
from .loft import normalize_refs, _world_shape, profile_wire
from .extrude import create_extrude, planar_profile_edge_names, DIRECTIONS, _axis
from .patch import boundary_chain, free_edge_indices
from .trim_project import _direction, _planar
from .selection_preview import ChainOverlay,flatten_refs
from .input_selection import InputSelection,recompute_preview
from . import icon_path, SURFACE_COLOR, SURFACE_LINE_COLOR


class ExtrudePanel:
    def __init__(self,obj):
        self.obj,self.doc=obj,obj.Document
        self.refs=[(o,[n for n in ns if n]) for o,ns in obj.Profile]
        self.finished=False;self.observing=False;self.overlay=ChainOverlay()
        self.inputs=InputSelection(self,lambda _:self.removePreselection())
        self.direction_ref=obj.DirectionReference
        self.seed_refs=[(o,list(ns)) for o,ns in self.refs]
        self.form=QtWidgets.QWidget();self.form.setWindowTitle("Surface Extrude")
        layout=QtWidgets.QVBoxLayout(self.form)
        layout.addWidget(QtWidgets.QLabel("Profile (one face or connected wire)"))
        self.list=QtWidgets.QListWidget();self.list.setMaximumHeight(100);layout.addWidget(self.list)
        self.chain=QtWidgets.QCheckBox("Chain Selection");self.chain.setChecked(chain_preference())
        self.chain.setToolTip("Normal: connected coplanar edges. Other directions: connected free boundary edges.")
        self.chain.toggled.connect(self.removePreselection);layout.addWidget(self.chain)
        row=QtWidgets.QHBoxLayout()
        for title,fn in (("Add selection",self.add_selection),("Remove",self.remove),("Clear",self.clear)):
            button=QtWidgets.QPushButton(title);row.addWidget(button)
            if title=="Add selection":self.inputs.bind("profile",button,self.register_profile,"Select one face, or profile curves/edges.");self.add_button=button
            else:button.clicked.connect(fn)
        layout.addLayout(row)
        grid=QtWidgets.QFormLayout()
        self.direction=QtWidgets.QComboBox();self.direction.addItems(DIRECTIONS);self.direction.setCurrentText(str(obj.Direction))
        grid.addRow("Direction",self.direction)
        self.direction_label=QtWidgets.QLabel();self.direction_label.setWordWrap(True);grid.addRow("Support",self.direction_label);self.direction_caption=grid.labelForField(self.direction_label)
        self.pick_direction=QtWidgets.QPushButton("Pick direction");self.pick_direction.setCheckable(True)
        self.pick_direction.setToolTip("Click, then pick a straight edge, axis, planar face or datum plane.")
        self.inputs.bind("direction",self.pick_direction,self.register_direction,"Select a straight edge, axis or planar face.",multi=False);grid.addRow(self.pick_direction)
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
        hint=QtWidgets.QLabel("Select a face for boundary walls (no caps). Planar curve profiles support Normal, taper and start fillet. For 3D curves or curved faces choose X/Y/Z or Selected.")
        hint.setWordWrap(True);layout.addWidget(hint)
        self.status=QtWidgets.QLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        for control in (self.length,self.taper,self.radius):control.valueChanged.connect(self.refresh)
        for control in (self.reverse,self.fillet):control.toggled.connect(self.refresh)
        self.direction.currentTextChanged.connect(self.direction_changed)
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
        return changed

    def resolver(self,obj,seed):
        if self.direction.currentText()=="Normal":return planar_profile_edge_names(obj,seed)
        names=boundary_chain(obj,seed)
        return [seed]+[n for n in names if n!=seed]

    def direction_changed(self,*_):
        self.removePreselection()
        self.inputs.cancel("direction")
        if self.chain.isChecked():
            # Re-expand the originally picked chains; do not overwrite manually
            # selected edges when chain selection is disabled.
            self.refs=[]
            for obj,names in self.seed_refs:
                expanded=[]
                for seed in names:
                    for n in self.resolver(obj,seed) if seed.startswith("Edge") else [seed]:
                        if n not in expanded:expanded.append(n)
                self.refs.append((obj,expanded))
        self.sync();self.refresh()

    def record_seeds(self,refs):
        for obj,names in refs:
            existing=next((r for r in self.seed_refs if r[0]==obj),None)
            if existing is None:self.seed_refs.append((obj,list(names)))
            elif not names:existing[1][:]=[]
            elif existing[1]:existing[1].extend(n for n in names if n not in existing[1])

    def setPreselection(self,docname,objname,subname,*_):
        if self.inputs.role!="profile":self.removePreselection();return
        self.overlay.hover_from(self,docname,objname,subname,self.resolver)
    def removePreselection(self,*_):self.overlay.hover([])

    def addSelection(self,docname,objname,subname,point):
        self.inputs.handle(docname,objname,subname,point)

    def register_direction(self,entries):
        refs=[]
        for obj,sub,_ in entries:
            ref=(obj,[sub])
            try:_direction("Selected",ref,[])
            except Exception:continue
            if ref not in refs:refs.append(ref)
        if len(refs)!=1 or refs[0]==self.direction_ref:return False
        self.direction_ref=refs[0];self.refresh();return True

    def add_selection(self):self.inputs.request("profile")

    def register_profile(self,entries):
        faces=[]
        for obj,name,_ in entries:
            if not hasattr(obj,"Shape") or obj.Shape.isNull():continue
            if name.startswith("Face"):faces.append((obj,[name]))
            elif not name and len(obj.Shape.Faces)==1 and not obj.Shape.Solids:
                faces.append((obj,["Face1"]))
        raw=selected_profiles(self.doc,self.obj,False,entries=entries)
        if faces:
            faces=list(dict.fromkeys((o,ns[0]) for o,ns in faces))
            if len(faces)!=1 or any(ns for _,ns in raw):
                self.status.setText("Select one face or a connected curve/edge profile.");return False
            obj,name=faces[0];refs=[(obj,[name])]
            if refs==self.refs:return False
            self.refs=refs;self.seed_refs=[(obj,[name])];self.sync();self.refresh();return True
        refs=selected_profiles(self.doc,self.obj,self.chain.isChecked(),self.resolver,entries=entries)
        if refs and self.face_profile():
            self.refs=[];self.seed_refs=[]
        self.record_seeds(raw)
        return self.add_refs(refs)

    def face_profile(self):
        return any(any(n.startswith("Face") for n in names) or
                   (not names and len(obj.Shape.Faces)==1 and not obj.Shape.Solids)
                   for obj,names in self.refs)

    def remove(self):
        if self.list.currentRow()>=0:
            obj,_=self.refs.pop(self.list.currentRow());self.seed_refs=[r for r in self.seed_refs if r[0]!=obj];self.sync();self.refresh()

    def clear(self):
        self.inputs.cancel("profile");self.refs=[];self.seed_refs=[];self.sync();self.refresh()

    def preview_refs(self):
        result=[]
        for obj,names in self.refs:
            if self.face_profile() and (not names or all(n.startswith("Face") for n in names)):
                for name in names or ["Face1"]:
                    try:
                        face=obj.Shape.Faces[int(name[4:])-1]
                        for i in free_edge_indices(face):
                            e=face.Edges[i]
                            for j,other in enumerate(obj.Shape.Edges,1):
                                if e.isSame(other) and (obj,"Edge"+str(j)) not in result:
                                    result.append((obj,"Edge"+str(j)))
                    except Exception:continue
            else:result.extend(flatten_refs([(obj,names)]))
        return result

    def refresh(self,*_):
        self.overlay.selected(self.preview_refs())
        mode=self.direction.currentText();normal=mode=="Normal"
        self.direction_label.setVisible(mode=="Selected");self.direction_caption.setVisible(mode=="Selected");self.pick_direction.setVisible(mode=="Selected")
        self.direction_label.setText((self.direction_ref[0].Label+" / "+", ".join(n for n in self.direction_ref[1] if n)).rstrip(" /") if self.direction_ref and self.direction_ref[0] else "None")
        taper_allowed=normal and not self.face_profile()
        self.taper.setEnabled(taper_allowed)
        enabled=taper_allowed and abs(self.taper.value())>1e-8
        self.fillet.setEnabled(enabled);self.radius.setEnabled(enabled and self.fillet.isChecked())
        self.obj.Profile=normalize_refs(self.refs)
        self.obj.Length=self.length.value();self.obj.Reversed=self.reverse.isChecked();self.obj.TaperAngle=self.taper.value() if taper_allowed else 0.
        self.obj.Direction=mode;self.obj.DirectionReference=self.direction_ref if mode=="Selected" else None
        self.obj.FilletRadius=self.radius.value() if enabled and self.fillet.isChecked() else 0.
        ready=bool(self.refs) and (mode!="Selected" or bool(self.direction_ref))
        message="Select a profile and, if needed, an extrusion direction."
        if ready and normal and len(self.refs)==1:
            source,names=self.refs[0]
            try:
                if self.face_profile():
                    face=_world_shape(source,names[0] if names else "Face1")
                    if _planar(face) is None:
                        ready=False;message="A curved face has no single normal. Choose X, Y, Z or Selected direction."
                else:
                    try:wire=profile_wire(source,names)
                    except ValueError:wire=None # let the solver report profile topology errors
                    if wire is not None:
                        try:_axis(wire,source,names)
                        except ValueError:
                            ready=False;message="Normal needs a planar profile or support. Choose X, Y, Z or Selected direction."
            except Exception:pass
        recompute_preview(self,ready,message)
        self.valid=self.obj.StatusMessage=="OK" and not self.obj.Shape.isNull()
        self.status.setText(("Preview ready — "+str(len(self.obj.Shape.Faces))+" face(s).\n"+
                             self.obj.GeometryMethod+"\n"+self.obj.StartContinuity)
                            if self.valid else self.obj.StatusMessage or "Select a connected profile.")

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
                "ToolTip":"Extrude planar or spatial curves and selected face boundaries; planar curve profiles support taper and start fillet"}
    def IsActive(self):return App.ActiveDocument is not None and not Gui.Control.activeDialog()
    def Activated(self):
        doc=App.ActiveDocument
        if not doc or Gui.Control.activeDialog():return
        doc.openTransaction("Create Surface Extrude")
        try:
            obj=create_extrude(doc)
            ExtrudeViewProvider(obj.ViewObject);panel=ExtrudePanel(obj)
            Gui.Control.showDialog(panel)
        except Exception as exc:
            doc.abortTransaction();App.Console.PrintError("Campsmith Surface Extrude: "+str(exc)+"\n")

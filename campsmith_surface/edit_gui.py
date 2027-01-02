# SPDX-License-Identifier: LGPL-2.1-or-later
"""Live editable Mirror and Fillet panels."""
import FreeCAD as App
import FreeCADGui as Gui
from .task_status import StatusLabel
from .gui import QtWidgets,subobject_ref
from .input_selection import InputSelection,selected_entries,recompute_preview
from .selection_preview import ChainOverlay
from .edit import PLANES,FILLET_MODES,create_mirror,create_fillet,plane_from_ref,is_datum_plane
from . import icon_path,SURFACE_COLOR,SURFACE_LINE_COLOR


def selection(doc,exclude=None,entries=None):
    return [(o,n) for o,n,_ in (selected_entries(doc,exclude) if entries is None else entries) if hasattr(o,"Shape") and o.Shape.Faces]


class EditPanel:
    def __init__(self,obj,kind,batch_mirror=False):
        self.obj,self.doc,self.kind=obj,obj.Document,kind
        self.batch_mirror=bool(batch_mirror and kind=="Mirror")
        self.mirror_features=[obj] if kind=="Mirror" else []
        self.finished=False;self.hidden={};self.observing=False
        self.overlay=ChainOverlay() if kind=="Fillet" else None
        self.inputs=InputSelection(self,self.pick_role_changed)
        self.form=QtWidgets.QWidget();self.form.setWindowTitle(kind)
        layout=QtWidgets.QVBoxLayout(self.form)
        self.source=QtWidgets.QLabel();self.source.setWordWrap(True);layout.addWidget(self.source)
        if self.batch_mirror:
            self.source_list=QtWidgets.QListWidget();layout.addWidget(self.source_list)
            self.source_list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        btn=QtWidgets.QPushButton("Use selected "+("objects" if self.batch_mirror else "object" if kind=="Mirror" else "edges"));layout.addWidget(btn);self.pick_button=btn
        self.inputs.bind("source",btn,self.register_source,
                         "Select surfaces or solids to mirror." if self.batch_mirror else "Select geometry from one source object.",
                         multi=kind=="Fillet" or self.batch_mirror,batch=kind=="Fillet")
        if self.batch_mirror:
            actions=QtWidgets.QHBoxLayout();layout.addLayout(actions)
            remove=QtWidgets.QPushButton("Remove");remove.clicked.connect(self.remove_mirror);actions.addWidget(remove)
            clear=QtWidgets.QPushButton("Clear");clear.clicked.connect(self.clear_mirrors);actions.addWidget(clear)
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
            self.chain=QtWidgets.QCheckBox("Tangent Chain");self.chain.setChecked(bool(obj.TangentChain))
            self.chain.setToolTip("Include connected fillet edges with an unambiguous tangent continuation.")
            layout.addWidget(self.chain)
            self.chain_info=QtWidgets.QLabel();self.chain_info.setWordWrap(True)
            layout.addWidget(self.chain_info)
            self.chain.toggled.connect(self.refresh)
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

    def set_mirror_sources(self,sources):
        # Reuse the first feature (and its plane settings) throughout the
        # task. Each additional feature is independent and shares only the
        # chosen plane parameters, not links to the other mirror results.
        while len(self.mirror_features)>max(1,len(sources)):
            feature=self.mirror_features.pop();self.doc.removeObject(feature.Name)
        while len(self.mirror_features)<len(sources):
            feature=create_mirror(self.doc)
            EditViewProvider(feature.ViewObject,"Mirror");self.mirror_features.append(feature)
        for i,feature in enumerate(self.mirror_features):
            feature.Source=sources[i] if i<len(sources) else None
        self.refresh()

    def clear_mirrors(self):
        self.inputs.cancel();self.set_mirror_sources([])

    def remove_mirror(self):
        selected={self.source_list.row(item) for item in self.source_list.selectedItems()}
        self.inputs.cancel()
        self.set_mirror_sources([f.Source for i,f in enumerate(self.mirror_features) if f.Source and i not in selected])

    def pick_role_changed(self,role):
        if self.kind=="Mirror":
            for feature in self.mirror_features[1:]:
                feature.ViewObject.Selectable=role is None
        if self.kind=="Fillet":
            if role=="source":self.show_source_for_selection()
            elif not self.finished:self.refresh()

    def register_source(self,entries):
        refs=selection(self.doc,self.obj,entries)
        if self.batch_mirror:
            sources=[f.Source for f in self.mirror_features if f.Source]
            old=list(sources)
            for o,n in refs:
                if (o in self.mirror_features or is_datum_plane(o) or
                        any(f in o.OutListRecursive for f in self.mirror_features)):continue
                if o not in sources:sources.append(o)
            if sources==old:return False
            self.set_mirror_sources(sources);return True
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
            if o in self.mirror_features or any(f in o.OutListRecursive for f in self.mirror_features):continue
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
        if self.overlay:self.overlay.close()
        if self.observing:
            try:Gui.Selection.removeObserver(self)
            except Exception:pass
            self.observing=False

    def refresh(self,*_):
        if self.kind=="Mirror":
            self.obj.Plane=self.mode.currentText();self.obj.Offset=self.offset.value()
            sources=[f.Source for f in self.mirror_features if f.Source]
            self.source.setText(("%d source object(s)"%len(sources)) if self.batch_mirror else
                                self.obj.Source.Label if self.obj.Source else "No source")
            if self.batch_mirror:
                self.source_list.clear();self.source_list.addItems([o.Label for o in sources])
            ref=self.obj.PlaneFace
            for feature in self.mirror_features[1:]:
                feature.Plane=self.obj.Plane;feature.Offset=self.obj.Offset
                feature.PlaneFace=ref
                feature.ViewObject.Selectable=self.inputs.role is None
            self.face.setText(ref[0].Label+(" / "+", ".join(n for n in ref[1] if n) if any(ref[1]) else "") if ref and ref[0] else "None")
        else:
            if self.mode.currentText()!="Full Round":self.obj.Radius=self.radius.value()
            ref=self.obj.Edges
            self.source.setText(ref[0].Label+" / "+", ".join(ref[1]) if ref and ref[0] else "No edges")
            self.obj.Mode=self.mode.currentText()
            self.obj.TangentChain=self.chain.isChecked()
            full=str(self.obj.Mode)=="Full Round"
            self.chain.setEnabled(not full)
            self.chain.setVisible(not full)
            self.chain_info.setVisible(not full and self.chain.isChecked())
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
        if self.kind=="Fillet" and not ready:self.obj.ExpandedEdges=[]
        recompute_preview(self,ready,message)
        self.valid=self.obj.StatusMessage=="OK" and not self.obj.Shape.isNull()
        if self.kind=="Mirror":
            if not ready:
                import Part
                for f in self.mirror_features[1:]:f.Shape=Part.Shape();f.StatusMessage=message
            self.valid=bool(ready and all(f.StatusMessage=="OK" and not f.Shape.isNull() for f in self.mirror_features))
            for f in self.mirror_features:f.ViewObject.Visibility=ready and f.StatusMessage=="OK" and not f.Shape.isNull()
            failure=next((f for f in self.mirror_features if f.StatusMessage!="OK"),None)
            message=(failure.Source.Label+": " if failure and failure.Source else "")+failure.StatusMessage if failure else message
            self.status.setText("Mirror preview ready (%d object(s))"%len(self.mirror_features) if self.valid else message,error=not self.valid)
            return
        if self.kind=="Fillet":
            ref=self.obj.Edges
            auto=list(self.obj.ExpandedEdges) if not full and self.chain.isChecked() else []
            self.chain_info.setText("Automatically added (orange): "+", ".join(auto) if auto else "No additional tangent edges")
            self.overlay.hover([(ref[0],name) for name in auto] if ref and ref[0] else [])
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
                "ToolTip":"Mirror one or more surfaces or solids as independent features with live preview" if self.kind=="Mirror" else "Round shared edges or replace a middle face with a Full Round"}
    def IsActive(self):return App.ActiveDocument is not None and not Gui.Control.activeDialog()
    def Activated(self):
        doc=App.ActiveDocument
        if not doc or Gui.Control.activeDialog():return
        initial=selected_entries(doc)
        doc.openTransaction("Create "+self.kind)
        try:
            if self.kind=="Mirror":obj=create_mirror(doc)
            else:obj=create_fillet(doc)
            EditViewProvider(obj.ViewObject,self.kind);panel=EditPanel(obj,self.kind,batch_mirror=self.kind=="Mirror")
            if self.kind=="Mirror":
                panel.inputs.prefill("source",[e for e in initial if not is_datum_plane(e[0])])
                if obj.Source:
                    panel.inputs.prefill("plane",[e for e in initial if is_datum_plane(e[0])])
            else:panel.inputs.prefill("source",initial)
            Gui.Control.showDialog(panel)
        except Exception as exc:
            doc.abortTransaction();App.Console.PrintError("Campsmith "+self.kind+": "+str(exc)+"\n")

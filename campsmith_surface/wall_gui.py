# SPDX-License-Identifier: LGPL-2.1-or-later
"""CAMPSMITH-style input selection and live preview for wall features."""
import FreeCAD as App
import FreeCADGui as Gui
from .task_status import StatusLabel
from .gui import QtCore,QtWidgets
from .input_selection import selected_entries,InputSelection,recompute_preview
from .wall import MODES,JOINS,create_wall_feature,default_tolerance
from . import icon_path,SURFACE_COLOR,SURFACE_LINE_COLOR


class WallTaskPanel:
    def __init__(self,obj,kind):
        self.obj,self.doc,self.kind=obj,obj.Document,kind
        self.ref=(obj.Source[0],[n for n in obj.Source[1] if n]) if obj.Source and obj.Source[0] else None
        self.finished=False;self.observing=False;self.valid=False;self.dirty=True
        self._refreshing=False
        self.hidden={};self.original_visibility=obj.ViewObject.Visibility
        self.form=QtWidgets.QWidget();self.form.setWindowTitle("3D Offset" if kind=="Offset" else "Thickness")
        layout=QtWidgets.QVBoxLayout(self.form)
        source_box=QtWidgets.QGroupBox("Source");sl=QtWidgets.QVBoxLayout(source_box)
        self.source_label=QtWidgets.QLabel();self.source_label.setWordWrap(True);sl.addWidget(self.source_label)
        self.face_list=QtWidgets.QListWidget();self.face_list.setMaximumHeight(100)
        self.face_list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection);sl.addWidget(self.face_list)
        row=QtWidgets.QHBoxLayout();self.pick_button=QtWidgets.QPushButton("Use selected object / faces");row.addWidget(self.pick_button)
        self.remove_button=QtWidgets.QPushButton("Remove");row.addWidget(self.remove_button)
        self.clear_button=QtWidgets.QPushButton("Clear");row.addWidget(self.clear_button);sl.addLayout(row)
        self.selection_hint=QtWidgets.QLabel();self.selection_hint.setWordWrap(True);sl.addWidget(self.selection_hint)
        layout.addWidget(source_box)
        params=QtWidgets.QGroupBox("Parameters");grid=QtWidgets.QFormLayout(params)
        self.amount=QtWidgets.QDoubleSpinBox();self.amount.setDecimals(4);self.amount.setRange(-1e5,1e5)
        self.amount.setSingleStep(.1);self.amount.setSuffix(" mm");self.amount.setValue(obj.Value.Value)
        grid.addRow("Distance" if kind=="Offset" else "Thickness",self.amount)
        self.mode=QtWidgets.QComboBox();self.mode.addItems(MODES);self.mode.setCurrentText(str(obj.Mode));grid.addRow("Mode",self.mode)
        self.join=QtWidgets.QComboBox();self.join.addItems(JOINS);self.join.setCurrentText(str(obj.Join));grid.addRow("Join",self.join)
        if kind=="Offset":
            self.fill=QtWidgets.QCheckBox("Fill offset");self.fill.setChecked(obj.Fill);grid.addRow(self.fill)
        else:self.fill=None
        self.refine=QtWidgets.QCheckBox("Refine result");self.refine.setChecked(obj.Refine);grid.addRow(self.refine)
        layout.addWidget(params)
        advanced=QtWidgets.QGroupBox("Advanced");ag=QtWidgets.QFormLayout(advanced)
        self.tolerance=QtWidgets.QDoubleSpinBox();self.tolerance.setDecimals(7);self.tolerance.setRange(1e-7,.01)
        self.tolerance.setSingleStep(.0001);self.tolerance.setSuffix(" mm");self.tolerance.setValue(obj.Tolerance.Value);ag.addRow("Tolerance",self.tolerance)
        self.tolerance.setToolTip("3D Offset defaults to the native Part Offset calculation tolerance. Existing features retain their saved tolerance.")
        self.intersection=QtWidgets.QCheckBox("Intersection");self.intersection.setChecked(obj.Intersection);ag.addRow(self.intersection)
        self.self_intersection=QtWidgets.QCheckBox("Self intersection");self.self_intersection.setChecked(obj.SelfIntersection);ag.addRow(self.self_intersection)
        for widget in (self.intersection,self.self_intersection):
            widget.setToolTip("Passed to the geometry kernel; support depends on FreeCAD/OCCT and the source shape.")
        self.advanced_toggle=QtWidgets.QCheckBox("Advanced options")
        self.advanced_toggle.toggled.connect(advanced.setVisible)
        layout.addWidget(self.advanced_toggle);layout.addWidget(advanced);advanced.setVisible(False)
        if obj.Intersection or obj.SelfIntersection or abs(obj.Tolerance.Value-default_tolerance(kind))>1e-12:
            self.advanced_toggle.setChecked(True)
        self.hide=QtWidgets.QCheckBox("Hide source on OK");self.hide.setChecked(True);layout.addWidget(self.hide)
        self.auto_preview=QtWidgets.QCheckBox("Auto preview");self.auto_preview.setChecked(True)
        self.auto_preview.setToolTip("Automatically recalculate after selections or parameter changes. Disable for expensive models and use Update preview.")
        layout.addWidget(self.auto_preview)
        self.preview_button=QtWidgets.QPushButton("Update preview");layout.addWidget(self.preview_button)
        self.preview_timer=QtCore.QTimer(self.form);self.preview_timer.setSingleShot(True)
        self.preview_timer.setInterval(150);self.preview_timer.timeout.connect(self._live_refresh)
        self.status=StatusLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        self.inputs=InputSelection(self,self.selection_changed,refresh_on_finish=False)
        self.inputs.bind("source",self.pick_button,self.register_source,"Select one object or its faces.")
        self.remove_button.clicked.connect(self.remove);self.clear_button.clicked.connect(self.clear)
        self.preview_button.clicked.connect(self.refresh)
        self.auto_preview.toggled.connect(self.preview_option_changed)
        for w in (self.amount,self.tolerance):w.valueChanged.connect(self.changed)
        for w in (self.mode,self.join):w.currentIndexChanged.connect(self.changed)
        for w in (self.refine,self.intersection,self.self_intersection,self.fill):
            if w is not None:w.toggled.connect(self.changed)
        self.sync();self.changed()
        try:Gui.Selection.addObserver(self);self.observing=True
        except Exception:pass

    def opening_faces(self,source):
        # Solid Thickness interprets its face list as faces to REMOVE.
        # Selecting the entire solid must never mark every face as an opening.
        return self.kind=="Thickness" and bool(source.Shape.Solids)

    def displayed_faces(self):
        if not self.ref:return []
        source,names=self.ref
        if names or self.opening_faces(source):return list(names)
        # An empty subelement list is intentionally the whole source.
        # Expand it only for display, keep the original stitched topology
        # (or original solid) as the actual offset input.
        return ["Face"+str(i+1) for i in range(len(source.Shape.Faces))]

    def sync(self):
        self.face_list.clear()
        if self.ref:
            source,names=self.ref
            self.source_label.setText(source.Label)
            shown=self.displayed_faces()
            self.face_list.addItems(shown)
            if self.opening_faces(source):
                self.selection_hint.setText("Selected faces are removed to create openings." if names else "Solid selected. Select the face(s) to remove as openings.")
            elif not names:
                self.selection_hint.setText("Whole source — {} face(s) registered.".format(len(shown)))
            else:
                self.selection_hint.setText("{} of {} faces registered.".format(len(shown),len(source.Shape.Faces)))
        else:
            self.source_label.setText("None")
            self.selection_hint.setText("Select one surface or solid.")
        self.remove_button.setEnabled(bool(self.face_list.count()))

    def register_source(self,entries):
        rows=[(o,n) for o,n,_ in entries if hasattr(o,"Shape") and not o.Shape.isNull() and o.Shape.Faces
              and (not n or n.startswith("Face"))]
        if not rows:return False
        sources=list(dict.fromkeys(o for o,_ in rows))
        if len(sources)!=1:
            self.status.setText("Select one source object at a time.",error=True);return False
        o=sources[0];names=list(dict.fromkeys(n for _,n in rows if n))
        whole=any(not n for _,n in rows)
        if whole:names=[]
        elif self.ref and self.ref[0]==o:
            if not self.ref[1] and not self.opening_faces(o):
                return False  # All faces already registered; Remove or Clear to narrow.
            names=list(dict.fromkeys(self.ref[1]+names))
        if names and not o.Shape.Solids and set(names)=={"Face"+str(i+1) for i in range(len(o.Shape.Faces))}:
            names=[]  # All faces of a surface: preserve its native connected shell.
        ref=(o,names)
        if ref==self.ref:return False
        self.ref=ref;self.sync();self.changed();return True

    def remove(self):
        if not self.ref:return
        o,_=self.ref
        names=self.displayed_faces()
        rows={self.face_list.row(item) for item in self.face_list.selectedItems()}
        if rows:
            remaining=[n for i,n in enumerate(names) if i not in rows]
            # Empty subset must not silently revert to "all faces".
            self.ref=(o,remaining) if remaining or self.opening_faces(o) else None
            self.sync();self.changed()

    def clear(self):
        self.inputs.cancel();self.ref=None;self.sync();self.changed()

    def restore_sources(self):
        for name,visible in self.hidden.items():
            o=self.doc.getObject(name)
            if o and o.ViewObject:o.ViewObject.Visibility=visible
        self.hidden.clear()

    def show_source(self):
        self.restore_sources()
        if self.ref and self.ref[0].ViewObject:
            source=self.ref[0];self.hidden[source.Name]=source.ViewObject.Visibility
            source.ViewObject.Visibility=True

    def hide_for_preview(self):
        self.restore_sources()
        if self.ref and self.ref[0].ViewObject:
            source=self.ref[0];self.hidden[source.Name]=source.ViewObject.Visibility
            source.ViewObject.Visibility=False

    def _readiness(self):
        if not self.ref:return False,"Select source geometry."
        if abs(self.amount.value())<1e-7:return False,"Enter a nonzero signed distance."
        if self.opening_faces(self.ref[0]) and not self.ref[1]:
            return False,"Select the solid face(s) to remove as openings."
        if self.fill is not None and self.fill.isChecked() and self.ref[0].Shape.Solids and not self.ref[1]:
            return False,"Fill offset requires a surface. Select faces or use Thickness."
        return True,""

    def schedule_preview(self):
        self.preview_timer.stop()
        if self.finished or self._refreshing or self.inputs.role is not None or not self.dirty:return
        ready,message=self._readiness()
        if not ready:self.status.setText(message,error=True)
        elif self.auto_preview.isChecked():
            self.status.setText("Updating preview...")
            self.preview_timer.start()
        else:self.status.setText("Update preview or click OK to calculate.")

    def preview_option_changed(self,*_):
        self.schedule_preview()

    def _live_refresh(self):
        if (not self.finished and not self._refreshing and self.dirty
                and self.auto_preview.isChecked() and self.inputs.role is None
                and self._readiness()[0]):
            self.refresh()

    def selection_changed(self,role):
        if self.finished:return
        if role is not None:
            self.preview_timer.stop()
            self.show_source();self.obj.ViewObject.Visibility=False
        elif self.valid and not self.dirty:
            self.hide_for_preview();self.obj.ViewObject.Visibility=True
        else:
            self.show_source()
            self.schedule_preview()

    def changed(self,*_):
        if self.finished:return
        self.dirty=True;self.valid=False;self.restore_sources()
        self.obj.ViewObject.Visibility=False
        if self.ref:self.show_source()
        self.schedule_preview()

    def refresh(self,*_):
        if self.finished or self._refreshing:return
        self.preview_timer.stop();self._refreshing=True
        try:
            self.inputs.cancel();self.restore_sources()
            self.obj.Source=(self.ref[0],self.ref[1] or [""]) if self.ref else None
            self.obj.Value=self.amount.value();self.obj.Tolerance=self.tolerance.value()
            self.obj.Mode=self.mode.currentText();self.obj.Join=self.join.currentText()
            self.obj.Intersection=self.intersection.isChecked();self.obj.SelfIntersection=self.self_intersection.isChecked()
            self.obj.Refine=self.refine.isChecked()
            if self.fill is not None:self.obj.Fill=self.fill.isChecked()
            ready,message=self._readiness()
            recompute_preview(self,ready,message)
            self.valid=self.obj.StatusMessage=="OK" and not self.obj.Shape.isNull()
            self.dirty=False;self.obj.ViewObject.Visibility=self.valid
            if self.valid:
                self.hide_for_preview()
                self.status.setText("Preview ready — "+self.obj.Method+
                                    " ("+str(len(self.obj.Shape.Faces))+" faces).")
            else:
                self.show_source();self.status.setText(self.obj.StatusMessage,error=True)
        finally:
            self._refreshing=False

    def addSelection(self,docname,objname,subname,point):
        self.inputs.handle(docname,objname,subname,point)

    def getStandardButtons(self):
        b=QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel
        return int(getattr(b,"value",b))

    def cleanup(self):
        self.preview_timer.stop()
        self.inputs.cancel()
        if self.observing:
            try:Gui.Selection.removeObserver(self)
            except Exception:pass
            self.observing=False

    def accept(self):
        if self.finished:return True
        self.inputs.cancel()
        if self.dirty:self.refresh()
        if not self.valid:return False
        if not self.hide.isChecked():self.restore_sources()
        self.finished=True;self.cleanup();self.doc.commitTransaction();Gui.Control.closeDialog();return True

    def reject(self):
        if not self.finished:
            self.finished=True;self.cleanup();self.restore_sources()
            name=self.obj.Name;self.doc.abortTransaction();self.doc.recompute()
            obj=self.doc.getObject(name)
            if obj and obj.ViewObject:obj.ViewObject.Visibility=self.original_visibility
        Gui.Control.closeDialog();return True


class WallView:
    def __init__(self,view,kind):
        self.kind=kind;view.Proxy=self;view.ShapeColor=SURFACE_COLOR;view.LineColor=SURFACE_LINE_COLOR
    def getIcon(self):return icon_path(self.kind.lower()+".svg")
    def claimChildren(self):return []
    def doubleClicked(self,view):
        if Gui.Control.activeDialog():return False
        obj=view.Object;obj.Document.openTransaction("Edit "+obj.Label)
        try:Gui.Control.showDialog(WallTaskPanel(obj,self.kind))
        except Exception:obj.Document.abortTransaction();raise
        return True
    def dumps(self):return self.kind
    def loads(self,state):self.kind=state or "Offset"


class WallCommand:
    def __init__(self,kind):self.kind=kind
    def GetResources(self):
        return {"Pixmap":icon_path(self.kind.lower()+".svg"),
                "MenuText":"3D Offset" if self.kind=="Offset" else "Thickness",
                "ToolTip":"Offset surfaces or solids, optionally fill a surface offset" if self.kind=="Offset"
                          else "Hollow a solid or thicken a surface into a wall"}
    def IsActive(self):return App.ActiveDocument is not None and not Gui.Control.activeDialog()
    def Activated(self):
        doc=App.ActiveDocument
        if not doc or Gui.Control.activeDialog():return
        initial=selected_entries(doc)
        doc.openTransaction("Create "+self.kind)
        try:
            obj=create_wall_feature(doc,self.kind);WallView(obj.ViewObject,self.kind)
            panel=WallTaskPanel(obj,self.kind)
            panel.inputs.prefill("source",initial)
            Gui.Control.showDialog(panel)
        except Exception as exc:
            doc.abortTransaction();App.Console.PrintError("Campsmith "+self.kind+": "+str(exc)+"\n")

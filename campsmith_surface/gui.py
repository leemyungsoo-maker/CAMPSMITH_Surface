# SPDX-License-Identifier: LGPL-2.1-or-later
"""Task panel and workbench command for Surface Loft."""
import FreeCAD as App
import FreeCADGui as Gui
try:
    from PySide import QtCore, QtWidgets
except ImportError:
    try:
        from PySide6 import QtCore, QtWidgets
    except ImportError:
        from PySide2 import QtCore, QtWidgets
from . import icon_path, SURFACE_COLOR, SURFACE_LINE_COLOR
from .loft import create_loft, profile_wire, normalize_refs, SurfaceLoft, profile_edge_names
from .segments import SPAN_MODES
from .selection_preview import ChainOverlay,flatten_refs
from .end_conditions import CONDITIONS


def chain_preference():
    return App.ParamGet("User parameter:BaseApp/Preferences/Mod/CampsmithSurface").GetBool("ChainSelection",True)


def selection_chain(obj,sub,chain):
    if chain and sub.startswith("Edge"):
        return profile_edge_names(obj,sub)
    return [sub] if sub else []


def selected_profiles(doc, exclude=None, chain=None, chain_resolver=profile_edge_names):
    """Group selected edges into one profile per source object, in selection order."""
    if chain is None:chain=chain_preference()
    refs = []
    for sel in Gui.Selection.getSelectionEx():
        source = sel.Object
        if not source or source == exclude or source.Document != doc:
            continue
        # getSelectionEx may return the parent of a nested selection. Resolve
        # the object owning each path if it has a usable edge/wire reference.
        names = list(sel.SubElementNames) or [""]
        for name in names:
            obj, sub = source, name
            if "." in name:
                prefix, sub = name.rsplit(".", 1)
                target = source.getSubObject(prefix + ".", 1)
                if target is not None and hasattr(target, "Document"):
                    obj = target
                else:
                    sub = name
            if obj == exclude or obj.Document != doc:
                continue
            if not hasattr(obj, "Shape"):
                continue
            if not sub and obj == source and name:
                sub = name
            if sub and not sub.startswith(("Edge", "Wire")):
                continue
            picked=chain_resolver(obj,sub) if chain and sub.startswith("Edge") else ([sub] if sub else [])
            existing = next((row for row in refs if row[0] == obj), None)
            if existing:
                if sub and existing[1]:
                    existing[1].extend(n for n in picked if n not in existing[1])
                elif not sub:
                    existing[1][:] = []
            else:
                refs.append((obj,picked))
    return refs


def subobject_ref(source, name):
    if "." in name:
        prefix, sub = name.rsplit(".",1)
        target = source.getSubObject(prefix+".",1)
        if target is not None and hasattr(target,"Document"):
            return target,sub
    return source,name


def selected_faces(doc,exclude=None):
    result=[]
    for sel in Gui.Selection.getSelectionEx():
        if not sel.Object or sel.Object.Document != doc:
            continue
        for name in sel.SubElementNames:
            obj,sub=subobject_ref(sel.Object,name)
            if obj != exclude and sub.startswith("Face"):
                result.append((obj,[sub]))
    return result


class EndControls:
    def __init__(self, panel, prefix, layout):
        self.panel,self.prefix=panel,prefix
        obj=panel.obj
        box=QtWidgets.QGroupBox(prefix+" Condition")
        self.box=box
        grid=QtWidgets.QFormLayout(box)
        self.condition=QtWidgets.QComboBox()
        self.condition.addItems(CONDITIONS)
        self.condition.setCurrentText(str(getattr(obj,prefix+"Condition")))
        grid.addRow("Type",self.condition)
        self.magnitude=QtWidgets.QDoubleSpinBox()
        self.magnitude.setDecimals(2);self.magnitude.setRange(0.01,100.0)
        self.magnitude.setSingleStep(0.1);self.magnitude.setValue(getattr(obj,prefix+"Magnitude"))
        grid.addRow("Magnitude",self.magnitude)
        self.angle=QtWidgets.QDoubleSpinBox()
        self.angle.setDecimals(1);self.angle.setRange(-89,89);self.angle.setSuffix("°")
        self.angle.setValue(getattr(obj,prefix+"Angle"))
        grid.addRow("Angle",self.angle)
        self.face_ref=getattr(obj,prefix+"Face")
        self.face_label=QtWidgets.QLabel();self.face_label.setWordWrap(True)
        grid.addRow("Support face",self.face_label)
        self.pick=QtWidgets.QPushButton("Use selected face")
        self.clear=QtWidgets.QPushButton("Clear")
        row=QtWidgets.QHBoxLayout();row.addWidget(self.pick);row.addWidget(self.clear)
        grid.addRow(row)
        self.pick.clicked.connect(self.pick_face)
        self.clear.clicked.connect(self.clear_face)
        self.condition.currentIndexChanged.connect(panel.refresh)
        self.magnitude.valueChanged.connect(panel.refresh)
        self.angle.valueChanged.connect(panel.refresh)
        layout.addWidget(box)
        self.update_state()

    def update_state(self):
        kind=self.condition.currentText()
        self.magnitude.setEnabled(kind!="Free")
        self.angle.setEnabled(kind=="Direction")
        use_face=kind in ("Tangent to Face","Perpendicular to Face")
        for widget in (self.face_label,self.pick,self.clear):
            widget.setEnabled(use_face)
        self.face_label.setText(self.face_ref[0].Label+" / "+", ".join(self.face_ref[1])
                                if self.face_ref and self.face_ref[0] else "Automatic (adjacent faces / sketch plane)")

    def pick_face(self):
        refs=selected_faces(self.panel.doc,self.panel.obj)
        if not refs or len({obj.Name for obj,_ in refs})!=1:
            self.panel.status.setText("Select support face(s) of one object in the 3D view.")
            return
        self.face_ref=(refs[0][0],list(dict.fromkeys(n for _,names in refs for n in names)))
        self.panel.refresh()

    def clear_face(self):
        self.face_ref=None;self.panel.refresh()

    def write(self):
        obj=self.panel.obj;prefix=self.prefix
        setattr(obj,prefix+"Condition",self.condition.currentText())
        setattr(obj,prefix+"Magnitude",self.magnitude.value())
        setattr(obj,prefix+"Angle",self.angle.value())
        setattr(obj,prefix+"Face",self.face_ref if self.face_ref else None)
        self.update_state()


class ProfileLabels:
    """Transient, camera-facing 3D profile numbers; not saved in the model."""
    def __init__(self):
        self.root=None;self.graph=None
        try:
            from pivy import coin
            self.coin=coin
            self.graph=Gui.activeDocument().activeView().getSceneGraph()
            self.root=coin.SoAnnotation();self.graph.addChild(self.root)
        except Exception:self.root=None

    def update(self,refs):
        if self.root is None:return
        c=self.coin
        try:
            self.root.removeAllChildren()
            pick=c.SoPickStyle();pick.style.setValue(c.SoPickStyle.UNPICKABLE);self.root.addChild(pick)
            for i,(obj,names) in enumerate(refs,1):
                try:
                    wire=profile_wire(obj,names)
                    edge=max(wire.Edges,key=lambda e:e.Length)
                    p=edge.valueAt((edge.FirstParameter+edge.LastParameter)/2)
                except Exception:continue
                node=c.SoSeparator()
                trans=c.SoTranslation();trans.translation.setValue(p.x,p.y,p.z)
                material=c.SoMaterial();material.diffuseColor.setValue(.9,.32,.05)
                font=c.SoFont();font.name.setValue("Arial:Bold");font.size.setValue(22.)
                label=c.SoText2();label.string.setValue(str(i));label.justification.setValue(c.SoText2.CENTER)
                for child in (trans,material,font,label):node.addChild(child)
                self.root.addChild(node)
        except Exception:pass

    def close(self):
        if self.root is not None and self.graph is not None:
            try:self.graph.removeChild(self.root)
            except Exception:pass
        self.root=None


class LoftPanel:
    def __init__(self, obj, is_new=False):
        self.obj, self.doc = obj, obj.Document
        self.is_new = is_new
        SurfaceLoft.add_end_properties(obj)
        SurfaceLoft.add_span_properties(obj)
        SurfaceLoft.add_method_property(obj)
        self.finished = False
        self.labels=ProfileLabels();self.overlay=ChainOverlay()
        self.observing=False
        self.refs = [(source, list(names)) for source, names in obj.Profiles]
        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Surface Loft")
        layout = QtWidgets.QVBoxLayout(self.form)
        layout.addWidget(QtWidgets.QLabel("Profiles (in loft order)"))
        self.list = QtWidgets.QListWidget()
        self.list.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.list.setMaximumHeight(120)
        layout.addWidget(self.list)
        self.chain=QtWidgets.QCheckBox("Chain Selection")
        self.chain.setChecked(chain_preference());self.chain.toggled.connect(self.removePreselection)
        self.chain.setToolTip("Click an edge of a sketch/wire or a naked surface boundary to select the complete connected profile.")
        layout.addWidget(self.chain)
        row = QtWidgets.QHBoxLayout()
        for title, action in (("Add selection", self.add_selection),
                              ("Remove", self.remove)):
            button = QtWidgets.QPushButton(title)
            button.clicked.connect(action)
            row.addWidget(button)
        layout.addLayout(row)
        row = QtWidgets.QHBoxLayout()
        for title, action in (("Move up", lambda: self.move(-1)),
                              ("Move down", lambda: self.move(1))):
            button = QtWidgets.QPushButton(title)
            button.clicked.connect(action)
            row.addWidget(button)
        layout.addLayout(row)
        self.ruled = QtWidgets.QCheckBox("Ruled surface")
        self.ruled.setChecked(obj.Ruled)
        self.closed = QtWidgets.QCheckBox("Closed loft (last to first)")
        self.closed.setChecked(obj.ClosedLoft)
        layout.addWidget(self.ruled)
        layout.addWidget(self.closed)
        self.span_group=QtWidgets.QGroupBox("Span Type")
        span_layout=QtWidgets.QVBoxLayout(self.span_group)
        self.span_table=QtWidgets.QTableWidget(0,2)
        self.span_table.setHorizontalHeaderLabels(["Profiles","Type"])
        self.span_table.verticalHeader().setVisible(False)
        self.span_table.horizontalHeader().setStretchLastSection(True)
        self.span_table.setMaximumHeight(120)
        self.span_table.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        span_layout.addWidget(self.span_table)
        self.g1=QtWidgets.QCheckBox("G1 at ruled/smooth junctions")
        self.g1.setChecked(obj.G1Transitions)
        self.g1.toggled.connect(self.refresh)
        span_layout.addWidget(self.g1)
        layout.addWidget(self.span_group)
        self.span_combos=[]
        self.span_pairs=[]
        self.initial_modes=list(obj.SpanModes)
        degree = QtWidgets.QHBoxLayout()
        degree.addWidget(QtWidgets.QLabel("Maximum degree"))
        self.degree = QtWidgets.QSpinBox()
        self.degree.setRange(2, 14)
        self.degree.setValue(obj.MaxDegree)
        degree.addWidget(self.degree)
        layout.addLayout(degree)
        self.start_controls=EndControls(self,"Start",layout)
        self.end_controls=EndControls(self,"End",layout)
        check_row=QtWidgets.QHBoxLayout()
        self.thickness=QtWidgets.QDoubleSpinBox()
        self.thickness.setDecimals(3);self.thickness.setRange(-1000.,1000.)
        self.thickness.setValue(-1.);self.thickness.setSuffix(" mm")
        self.thickness_button=QtWidgets.QPushButton("Check Thickness")
        self.thickness_button.setToolTip("Temporarily cap both ends, create a solid and test Thickness. Does not change the loft.")
        self.thickness_button.clicked.connect(self.check_thickness)
        check_row.addWidget(self.thickness);check_row.addWidget(self.thickness_button)
        layout.addLayout(check_row)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        hint = QtWidgets.QLabel("Chain ON: click a sketch edge or free surface edge to add its connected profile. Chain OFF: select edges and Add selection.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        for checkbox in (self.ruled, self.closed):
            checkbox.toggled.connect(self.refresh)
        self.degree.valueChanged.connect(self.refresh)
        self.sync_list()
        self.refresh()
        try:
            Gui.Selection.addObserver(self)
            self.observing=True
        except Exception:
            pass

    def cleanup(self):
        self.labels.close();self.overlay.close()
        if self.observing:
            try:Gui.Selection.removeObserver(self)
            except Exception:pass
            self.observing=False

    def setPreselection(self,docname,objname,subname,*_):
        self.overlay.hover_from(self,docname,objname,subname,profile_edge_names)
    def removePreselection(self,*_):self.overlay.hover([])

    def addSelection(self,docname,objname,subname,point):
        if self.finished or not self.chain.isChecked() or docname!=self.doc.Name:
            return
        source=self.doc.getObject(objname)
        if not source:return
        obj,sub=subobject_ref(source,subname)
        if obj==self.obj or not hasattr(obj,"Shape") or not sub.startswith("Edge"):
            return
        if any(ref[0]==obj for ref in self.refs):return
        try:
            names=selection_chain(obj,sub,True)
            profile_wire(obj,names)
        except Exception as exc:
            self.status.setText(str(exc));return
        self.refs.append((obj,names))
        self.sync_list(len(self.refs)-1)
        self.refresh()

    @staticmethod
    def ref_key(ref):
        source,names=ref
        return (source.Name if source else "",tuple(sorted(n for n in names if n)))

    def sync_spans(self):
        old={pair:combo.currentText() for pair,combo in zip(self.span_pairs,self.span_combos)}
        first=not self.span_pairs and bool(self.initial_modes)
        self.span_pairs=[(self.ref_key(a),self.ref_key(b)) for a,b in zip(self.refs,self.refs[1:])]
        self.span_combos=[]
        self.span_table.setRowCount(len(self.span_pairs))
        for i,pair in enumerate(self.span_pairs):
            item=QtWidgets.QTableWidgetItem("{} → {}".format(i+1,i+2))
            item.setFlags(item.flags() & ~QtCore.Qt.ItemIsEditable)
            self.span_table.setItem(i,0,item)
            combo=QtWidgets.QComboBox()
            combo.addItems(SPAN_MODES)
            initial=self.initial_modes[i] if first and i<len(self.initial_modes) else "Smooth"
            combo.setCurrentText(old.get(pair,old.get((pair[1],pair[0]),initial)))
            self.span_table.setCellWidget(i,1,combo)
            combo.currentIndexChanged.connect(self.refresh)
            self.span_combos.append(combo)
        self.initial_modes=[]

    def getStandardButtons(self):
        buttons = QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel
        return int(getattr(buttons, "value", buttons))

    def sync_list(self, index=-1):
        self.list.clear()
        for i,(source, names) in enumerate(self.refs,1):
            label = str(i)+". "+(source.Label if source else "(missing source)")
            if names and names[0]:
                label += "  [" + ", ".join(names) + "]"
            self.list.addItem(label)
        if 0 <= index < self.list.count():
            self.list.setCurrentRow(index)
        self.sync_spans()
        self.labels.update(self.refs);self.overlay.selected(flatten_refs(self.refs))
    
    def add_selection(self):
        added = []
        for source, names in selected_profiles(self.doc, self.obj,self.chain.isChecked()):
            if any(row[0] == source for row in self.refs):
                continue
            try:
                profile_wire(source, names)
            except Exception as exc:
                self.status.setText(str(exc))
                return
            added.append((source, names))
        if not added:
            self.status.setText("Select a new profile object or its edges first.")
            return
        self.refs.extend(added)
        self.sync_list(len(self.refs)-1)
        self.refresh()

    def remove(self):
        index = self.list.currentRow()
        if index >= 0:
            self.refs.pop(index)
            self.sync_list(min(index, len(self.refs)-1))
            self.refresh()

    def move(self, offset):
        index = self.list.currentRow()
        target = index + offset
        if index >= 0 and 0 <= target < len(self.refs):
            self.refs[index], self.refs[target] = self.refs[target], self.refs[index]
            self.sync_list(target)
            self.refresh()

    def refresh(self, *_):
        # Properties and the preview are the actual feature, inside one undo
        # transaction; Cancel restores the prior feature or removes a new one.
        self.obj.Profiles = normalize_refs(self.refs)
        self.obj.Ruled = self.ruled.isChecked()
        self.obj.ClosedLoft = self.closed.isChecked()
        self.obj.MaxDegree = self.degree.value()
        modes=[combo.currentText() for combo in self.span_combos]
        self.obj.SpanModes=modes
        self.obj.G1Transitions=self.g1.isChecked()
        spans_enabled=not (self.ruled.isChecked() or self.closed.isChecked())
        self.span_group.setEnabled(spans_enabled)
        self.g1.setEnabled(spans_enabled and "Ruled" in modes and "Smooth" in modes)
        first_ruled=spans_enabled and bool(modes) and modes[0]=="Ruled"
        last_ruled=spans_enabled and bool(modes) and modes[-1]=="Ruled"
        self.start_controls.write()
        self.end_controls.write()
        for control,is_ruled in ((self.start_controls,first_ruled),(self.end_controls,last_ruled)):
            control.box.setEnabled(spans_enabled and not is_ruled)
            control.box.setTitle(control.prefix+" Condition"+(" (Ruled span)" if is_ruled else ""))
        self.doc.recompute()
        self.valid = (self.obj.StatusMessage == "OK" and
                      not self.obj.Shape.isNull())
        self.degree.setEnabled(not self.ruled.isChecked())
        self.thickness_button.setEnabled(self.valid and not self.closed.isChecked())
        if self.valid:
            self.status.setText("Preview ready — {} face(s).\n{}".format(len(self.obj.Shape.Faces),self.obj.GeometryMethod))
        else:
            self.status.setText(self.obj.StatusMessage or "Select at least two profiles.")

    def check_thickness(self):
        if not self.valid:return
        from .thickness_check import check_thickness
        self.status.setText("Checking temporary caps and Thickness…")
        try:
            _,warnings=check_thickness(self.obj.Shape,self.thickness.value())
            if warnings:
                self.status.setText("Thickness created a valid solid, but detailed geometry check reports errors (see Report View).")
                App.Console.PrintWarning("Campsmith Surface Thickness: "+warnings+"\n")
            else:self.status.setText("Thickness passed — valid hollow solid and detailed geometry check.")
        except Exception as exc:
            self.status.setText("Thickness check failed: "+str(exc))

    def accept(self):
        if self.finished:
            return True
        self.refresh()
        if not self.valid:
            return False
        self.finished = True
        self.cleanup()
        App.ParamGet("User parameter:BaseApp/Preferences/Mod/CampsmithSurface").SetBool("ChainSelection",self.chain.isChecked())
        # Keep inputs visible: the user can inspect and hide them as desired.
        self.doc.commitTransaction()
        Gui.Control.closeDialog()
        return True

    def reject(self):
        if not self.finished:
            self.finished = True
            self.cleanup()
            self.doc.abortTransaction()
            self.doc.recompute()
        Gui.Control.closeDialog()
        return True


class LoftViewProvider:
    def __init__(self, vobj):
        vobj.Proxy = self
        vobj.ShapeColor = SURFACE_COLOR
        vobj.LineColor = SURFACE_LINE_COLOR

    def getIcon(self):
        return icon_path("loft.svg")

    def doubleClicked(self, vobj):
        if Gui.Control.activeDialog():
            return False
        obj = vobj.Object
        obj.Document.openTransaction("Edit Surface Loft")
        try:
            Gui.Control.showDialog(LoftPanel(obj))
        except Exception:
            obj.Document.abortTransaction()
            raise
        return True

    def dumps(self):
        return None

    def loads(self, state):
        pass


class LoftCommand:
    def GetResources(self):
        return {"Pixmap": icon_path("loft.svg"), "MenuText": "Loft",
                "ToolTip": "Create a parametric surface through ordered profiles"}

    def IsActive(self):
        return App.ActiveDocument is not None and not Gui.Control.activeDialog()

    def Activated(self):
        doc = App.ActiveDocument
        if not doc or Gui.Control.activeDialog():
            return
        refs = selected_profiles(doc)
        doc.openTransaction("Create Surface Loft")
        try:
            obj = create_loft(doc, refs)
            LoftViewProvider(obj.ViewObject)
            Gui.Control.showDialog(LoftPanel(obj, is_new=True))
        except Exception as exc:
            doc.abortTransaction()
            App.Console.PrintError("Campsmith Surface: {}\n".format(exc))


class SketchCommand:
    def GetResources(self):
        return {"Pixmap": icon_path("sketch.svg"),"MenuText":"Create Sketch",
                "ToolTip":"Create a native Part Design sketch with the FreeCAD attachment workflow"}

    def IsActive(self):
        return App.ActiveDocument is not None and not Gui.Control.activeDialog()

    def Activated(self):
        import PartDesignGui
        Gui.runCommand("PartDesign_NewSketch",0)


def register_commands():
    Gui.addCommand("CampsmithSurface_Sketch", SketchCommand())
    Gui.addCommand("CampsmithSurface_Loft", LoftCommand())
    from .blend_gui import BlendCommand
    Gui.addCommand("CampsmithSurface_BlendCurve", BlendCommand())

    from .patch_gui import PatchCommand
    Gui.addCommand("CampsmithSurface_Patch", PatchCommand())

    from .stitch_gui import StitchCommand
    Gui.addCommand("CampsmithSurface_Stitch", StitchCommand())

    from .extrude_gui import ExtrudeCommand
    Gui.addCommand("CampsmithSurface_Extrude", ExtrudeCommand())

    from .boundary_gui import BoundaryCommand
    Gui.addCommand("CampsmithSurface_Boundary", BoundaryCommand())

    from .edit_gui import EditCommand
    Gui.addCommand("CampsmithSurface_Mirror", EditCommand("Mirror"))
    Gui.addCommand("CampsmithSurface_Fillet", EditCommand("Fillet"))

    from .sweep_revolve_gui import MotionCommand
    Gui.addCommand("CampsmithSurface_Sweep", MotionCommand("Sweep"))
    Gui.addCommand("CampsmithSurface_Revolve", MotionCommand("Revolve"))

    from .offset_thickness_gui import WallCommand
    Gui.addCommand("CampsmithSurface_Offset", WallCommand("Offset"))
    Gui.addCommand("CampsmithSurface_Thickness", WallCommand("Thickness"))

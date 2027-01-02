# SPDX-License-Identifier: LGPL-2.1-or-later
"""Task panels for editable surface trimming and projected curves."""
import FreeCAD as App
import FreeCADGui as Gui
import Part
from .task_status import StatusLabel
from .gui import QtWidgets,QtCore,subobject_ref
from .loft import connected_edge_names,normalize_refs
from .edit import is_datum_plane
from .selection_preview import ChainOverlay,flatten_refs
from .input_selection import InputSelection,selected_entries,pairs
from .trim_project import (TRIM_TOOLS,PROJECTIONS,DIRECTIONS,PLANE_NORMALS,
                           create_trim,create_projection,_direction,_nearest_index,
                           _placement,_compound)
from . import icon_path,SURFACE_COLOR,SURFACE_LINE_COLOR

def _picks(doc,exclude):
    return pairs(selected_entries(doc,exclude))

def _group(refs):
    out=[]
    for o,n in refs:
        row=next((r for r in out if r[0]==o),None)
        if row:
            if not n:row[1][:]=[""]
            elif "" not in row[1] and n not in row[1]:row[1].append(n)
        else:out.append((o,[n]))
    return out

def _is_curve(o,n):
    return hasattr(o,"Shape") and bool(o.Shape.Edges) and not o.Shape.Faces and (not n or n.startswith(("Edge","Wire")))

def _is_surface(o,n):
    return hasattr(o,"Shape") and bool(o.Shape.Faces) and (not n or n.startswith("Face"))

def _refs_text(refs):
    return "\n".join(o.Label+(" / "+", ".join(n for n in names if n) if any(names) else "")
                     for o,names in refs if o) or "None"

def _button(row,title,cb):
    b=QtWidgets.QPushButton(title);b.clicked.connect(cb);row.addWidget(b);return b


class DirectionControls:
    def __init__(self,panel,layout):
        self.panel=panel
        self.box=QtWidgets.QWidget();form=QtWidgets.QFormLayout(self.box);form.setContentsMargins(0,0,0,0)
        self.mode=QtWidgets.QComboBox();self.mode.addItems(DIRECTIONS);self.mode.setCurrentText(str(panel.obj.Direction))
        form.addRow("Direction",self.mode)
        self.label=QtWidgets.QLabel();self.label.setWordWrap(True);form.addRow("Reference",self.label)
        row=QtWidgets.QHBoxLayout();self.pick_button=QtWidgets.QPushButton("Use selected direction");row.addWidget(self.pick_button)
        panel.inputs.bind("direction",self.pick_button,self.register,"Select one straight edge, axis, or planar face.",multi=False);_button(row,"Clear",self.clear)
        form.addRow(row);layout.addWidget(self.box)
        self.mode.currentIndexChanged.connect(panel.refresh)
        self.update()

    def pick(self):self.panel.inputs.request("direction")

    def register(self,entries):
        refs=[]
        for o,n,_ in entries:
            if is_datum_plane(o):n=""
            ref=(o,[n])
            try:_direction("Selected",ref,[])
            except Exception:continue
            if ref not in refs:refs.append(ref)
        if len(refs)!=1:return False
        if self.panel.obj.DirectionReference==refs[0] and self.mode.currentText()=="Selected":return False
        self.panel.obj.DirectionReference=refs[0]
        self.mode.blockSignals(True);self.mode.setCurrentText("Selected");self.mode.blockSignals(False)
        self.panel.refresh();return True

    def clear(self):
        self.panel.inputs.cancel("direction");self.panel.obj.DirectionReference=None
        self.mode.setCurrentText("Automatic");self.panel.refresh()

    def update(self):
        self.panel.obj.Direction=self.mode.currentText()
        ref=self.panel.obj.DirectionReference
        self.label.setText(_refs_text([ref]) if ref else "None (sketch normal)")
        self.pick_button.setEnabled(True)


class BasePanel:
    def __init__(self,obj,title):
        self.obj,self.doc=obj,obj.Document;self.finished=False;self.observing=False;self.busy=False
        self.form=QtWidgets.QWidget();self.form.setWindowTitle(title)
        self.layout=QtWidgets.QVBoxLayout(self.form)
        self.overlay=ChainOverlay()
        self.status=StatusLabel();self.status.setWordWrap(True)
        self.valid=False
        self.inputs=InputSelection(self,lambda _:self.removePreselection())
    def observe(self):
        try:Gui.Selection.addObserver(self);self.observing=True
        except Exception:pass
    def cleanup(self):
        self.inputs.cancel();self.overlay.close()
        if self.observing:
            try:Gui.Selection.removeObserver(self)
            except Exception:pass
            self.observing=False
    def getStandardButtons(self):
        b=QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel
        return int(getattr(b,"value",b))
    def removePreselection(self,*_):self.overlay.hover([])
    def reject(self):
        if not self.finished:
            self.finished=True;self.cleanup();self.doc.abortTransaction();self.doc.recompute()
        Gui.Control.closeDialog();return True
    def accept(self):
        self.refresh()
        if not self.valid:return False
        self.finished=True;self.cleanup();self.doc.commitTransaction();Gui.Control.closeDialog();return True


class TrimPanel(BasePanel):
    def __init__(self,obj):
        super().__init__(obj,"Trim Surface")
        self.hidden={};self.parts=[];self.kept=[]
        self.source_label=QtWidgets.QLabel();self.source_label.setWordWrap(True)
        self.source_box=QtWidgets.QGroupBox("Surface to trim");sl=QtWidgets.QVBoxLayout(self.source_box)
        sl.addWidget(self.source_label);self.source_button=QtWidgets.QPushButton("Use selected surface");sl.addWidget(self.source_button)
        self.inputs.bind("source",self.source_button,self.register_source,"Select one surface or shell to trim.",multi=False);self.layout.addWidget(self.source_box)
        self.trim_box=QtWidgets.QGroupBox("Trimming tool");trim_layout=QtWidgets.QVBoxLayout(self.trim_box)
        self.mode=QtWidgets.QComboBox();self.mode.addItems(TRIM_TOOLS);self.mode.setCurrentText(str(obj.ToolType))
        form=QtWidgets.QFormLayout();form.addRow("Trimming tool",self.mode)
        self.offset=QtWidgets.QDoubleSpinBox();self.offset.setRange(-1e6,1e6);self.offset.setDecimals(3);self.offset.setSuffix(" mm");self.offset.setValue(obj.Offset.Value)
        form.addRow("Plane offset",self.offset);trim_layout.addLayout(form)
        self.tool_group=QtWidgets.QWidget();tl=QtWidgets.QVBoxLayout(self.tool_group);tl.setContentsMargins(0,0,0,0)
        self.tool_label=QtWidgets.QLabel();self.tool_label.setWordWrap(True);tl.addWidget(self.tool_label)
        self.chain=QtWidgets.QCheckBox("Chain Selection");self.chain.setChecked(True);tl.addWidget(self.chain)
        row=QtWidgets.QHBoxLayout();self.tools_button=QtWidgets.QPushButton("Use selection");row.addWidget(self.tools_button)
        self.inputs.bind("tools",self.tools_button,self.register_tools,"Select trimming surfaces, datums or curves.");_button(row,"Clear",self.clear_tools);tl.addLayout(row)
        trim_layout.addWidget(self.tool_group)
        self.extend=QtWidgets.QCheckBox("Extend trimming tool");self.extend.setChecked(obj.Extend);trim_layout.addWidget(self.extend)
        self.direction=DirectionControls(self,trim_layout);self.layout.addWidget(self.trim_box)
        keep=QtWidgets.QGroupBox("Regions to keep");kl=QtWidgets.QVBoxLayout(keep)
        self.region_list=QtWidgets.QListWidget();self.region_list.setMaximumHeight(145);kl.addWidget(self.region_list)
        self.region_list.itemChanged.connect(self.change_item)
        _button(kl,"Clear keep selection",self.clear_keep)
        hint=QtWidgets.QLabel("Click a region to keep it. Unselected regions are hidden; use the list to add them back. Clear keep selection shows all regions again.")
        hint.setWordWrap(True);kl.addWidget(hint);self.layout.addWidget(keep)
        self.hide=QtWidgets.QCheckBox("Hide original surface on OK");self.hide.setChecked(True);self.layout.addWidget(self.hide)
        self.layout.addWidget(self.status)
        self.mode.currentIndexChanged.connect(self.mode_changed)
        self.offset.valueChanged.connect(self.refresh);self.extend.toggled.connect(self.refresh)
        self.chain.toggled.connect(self.removePreselection)
        self.refresh();self.observe()

    def restore_sources(self):
        for name,visible in self.hidden.items():
            o=self.doc.getObject(name)
            if o and o.ViewObject:o.ViewObject.Visibility=visible
        self.hidden.clear()

    def hide_source(self):
        o=self.obj.Source
        if o and o.ViewObject:
            if o.Name not in self.hidden:self.hidden[o.Name]=o.ViewObject.Visibility
            o.ViewObject.Visibility=False

    def pick_source(self):self.inputs.request("source")

    def register_source(self,entries):
        picks=list(dict.fromkeys(o for o,n,_ in entries if _is_surface(o,n) and not o.Shape.Solids and not any(o==tool for tool,_ in self.obj.Tools)))
        if len(picks)!=1 or picks[0]==self.obj.Source:return False
        self.restore_sources();self.obj.Source=picks[0]
        self.obj.Tools=[(o,names) for o,names in self.obj.Tools if o!=picks[0]]
        self.obj.KeepPoints=[];self.refresh();return True

    def mode_changed(self,*_):
        self.inputs.cancel()
        self.obj.Tools=[];self.obj.KeepPoints=[];self.refresh()

    def pick_tools(self):self.inputs.request("tools")

    def register_tools(self,entries):
        kind=self.mode.currentText();picks=[]
        for o,n,_ in entries:
            if o==self.obj.Source:continue
            if kind=="Surface / Datum":
                if is_datum_plane(o):picks.append((o,""))
                elif _is_surface(o,n):picks.append((o,n))
            elif kind in ("Sketch curves","Curves on surface") and _is_curve(o,n):
                if self.chain.isChecked() and n.startswith("Edge"):
                    picks.extend((o,s) for s in connected_edge_names(o,n) if s)
                else:picks.append((o,n))
        if not picks:return False
        old=list(self.obj.Tools)
        merged=normalize_refs(_group([(o,n) for o,names in old for n in (names or [""])]+picks))
        if merged==old:return False
        self.obj.Tools=merged;self.obj.KeepPoints=[];self.refresh();return True

    def clear_tools(self):
        self.inputs.cancel("tools");self.obj.Tools=[];self.obj.KeepPoints=[];self.refresh()

    def clear_keep(self):
        self.obj.KeepPoints=[];self.kept=[];self.sync_regions()

    def change_item(self,item):
        if self.busy:return
        i=self.region_list.row(item)
        if i<0 or i>=len(self.parts):return
        self.set_region(i,item.checkState()==QtCore.Qt.Checked)

    def set_region(self,i,keep):
        if i<0 or i>=len(self.parts):return
        # Store an actual interior point, not a centre of mass that may lie
        # in a hole or off a curved face.
        pl=_placement(self.obj.Source);points=list(self.obj.KeepPoints)
        filtered=[]
        for p in points:
            try:
                if _nearest_index(self.parts,pl.multVec(p))!=i:filtered.append(p)
            except Exception:pass
        if keep:
            f=max(self.parts[i].Faces,key=lambda face:face.Area);u0,u1,v0,v1=f.ParameterRange
            point=None
            for a,b in ((.5,.5),(.25,.25),(.75,.75),(.25,.75),(.75,.25),(.1,.5),(.9,.5),(.5,.1),(.5,.9)):
                p=f.valueAt(u0+(u1-u0)*a,v0+(v1-v0)*b)
                if f.isInside(p,1e-7,False):
                    try:
                        if _nearest_index(self.parts,p)==i:point=p;break
                    except Exception:pass
            if point is None:
                for p in f.tessellate(.1)[0]:
                    try:
                        if _nearest_index(self.parts,p)==i:point=p;break
                    except Exception:pass
            if point is None:self.sync_regions();self.status.setText("Click inside this region in the 3D view.",error=True);return
            filtered.append(pl.inverse().multVec(point))
        self.obj.KeepPoints=filtered;self.kept=self.obj.Proxy.picked(self.obj,self.parts);self.sync_regions()

    def pick_region_point(self,p):
        i=_nearest_index(self.parts,p)
        if i in self.kept:self.set_region(i,False)
        else:
            pl=_placement(self.obj.Source);self.obj.KeepPoints=list(self.obj.KeepPoints)+[pl.inverse().multVec(p)]
            self.kept=self.obj.Proxy.picked(self.obj,self.parts);self.sync_regions()

    def sync_regions(self):
        from .gui import QtCore
        self.busy=True
        try:
            self.region_list.clear()
            for i,part in enumerate(self.parts):
                item=QtWidgets.QListWidgetItem("Region {}  —  {:.3f} mm²".format(i+1,part.Area))
                item.setFlags(item.flags()|QtCore.Qt.ItemIsUserCheckable)
                item.setCheckState(QtCore.Qt.Checked if i in self.kept else QtCore.Qt.Unchecked)
                self.region_list.addItem(item)
            if self.parts:
                # With no selection, show all split regions to allow an
                # initial viewport pick. Once a region is kept, display only
                # kept geometry; hidden candidates remain available in the
                # complete region list and in self.parts.
                visible=[self.parts[i] for i in self.kept] if self.kept else self.parts
                self.obj.Shape=_compound(visible)
                if self.obj.ViewObject:
                    try:
                        self.obj.ViewObject.DiffuseColor=[SURFACE_COLOR]*len(self.obj.Shape.Faces)
                    except Exception:pass
            self.valid=bool(self.kept)
            if self.parts:self.status.setText("{} regions — {} to keep. {}".format(len(self.parts),len(self.kept),
                "Use the list to restore hidden regions." if self.kept else "Click a region or tick the list."),error=not self.valid)
        finally:self.busy=False

    def refresh(self,*_):
        if self.busy:return
        self.obj.ToolType=self.mode.currentText();kind=self.mode.currentText()
        self.obj.Offset=self.offset.value() if kind not in ("Sketch curves","Curves on surface") else 0.
        self.obj.Extend=self.extend.isChecked()
        self.direction.update()
        self.source_label.setText(self.obj.Source.Label if self.obj.Source else "None")
        self.tool_label.setText(_refs_text(self.obj.Tools))
        self.trim_box.setTitle("Trimming curves" if kind in ("Sketch curves","Curves on surface") else "Trimming plane" if kind in PLANE_NORMALS else "Trimming surface / datum")
        self.tool_group.setVisible(kind not in PLANE_NORMALS)
        self.chain.setVisible(kind in ("Sketch curves","Curves on surface"))
        self.offset.setEnabled(kind not in ("Sketch curves","Curves on surface"))
        self.direction.box.setVisible(kind=="Sketch curves")
        self.overlay.selected(flatten_refs(self.obj.Tools) if kind in ("Sketch curves","Curves on surface") else [])
        try:
            self.parts=self.obj.Proxy.regions(self.obj)
            try:self.kept=self.obj.Proxy.picked(self.obj,self.parts)
            except Exception:self.obj.KeepPoints=[];self.kept=[]
            self.hide_source();self.sync_regions()
        except Exception as e:
            self.parts=[];self.kept=[];self.obj.Shape=Part.Shape()
            self.restore_sources();self.sync_regions();self.status.setText(str(e),error=True)

    def setPreselection(self,docname,objname,subname,*_):
        if self.inputs.role=="tools" and self.mode.currentText() in ("Sketch curves","Curves on surface"):
            def resolver(o,n):return connected_edge_names(o,n) if _is_curve(o,n) else []
            self.overlay.hover_from(self,docname,objname,subname,resolver)

    def addSelection(self,docname,objname,subname,point):
        if self.finished or self.busy or docname!=self.doc.Name:return
        if self.inputs.handle(docname,objname,subname,point):return
        if objname==self.obj.Name and subname.startswith("Face") and self.parts:
            try:
                self.pick_region_point(App.Vector(point))
                try:Gui.Selection.clearSelection()
                except Exception:pass
            except Exception as e:self.status.setText(str(e),error=True)

    def accept(self):
        if not self.valid:return False
        self.obj.touch();self.doc.recompute()
        if self.obj.StatusMessage!="OK":self.status.setText(self.obj.StatusMessage,error=True);return False
        if self.obj.ViewObject:
            self.obj.ViewObject.ShapeColor=SURFACE_COLOR
            try:self.obj.ViewObject.DiffuseColor=[SURFACE_COLOR]*len(self.obj.Shape.Faces)
            except Exception:pass
        if not self.hide.isChecked():self.restore_sources()
        self.finished=True;self.cleanup();self.doc.commitTransaction();Gui.Control.closeDialog();return True

    def reject(self):
        self.restore_sources();return super().reject()


class ProjectionPanel(BasePanel):
    def __init__(self,obj):
        super().__init__(obj,"Projected Curve")
        self.curves_label=QtWidgets.QLabel();self.curves_label.setWordWrap(True)
        self.targets_label=QtWidgets.QLabel();self.targets_label.setWordWrap(True)
        self.curves_box=QtWidgets.QGroupBox("Curves");cl=QtWidgets.QVBoxLayout(self.curves_box)
        cl.addWidget(self.curves_label)
        self.chain=QtWidgets.QCheckBox("Chain Selection");self.chain.setChecked(True);cl.addWidget(self.chain)
        row=QtWidgets.QHBoxLayout();self.curves_button=QtWidgets.QPushButton("Use selected curves");row.addWidget(self.curves_button)
        self.inputs.bind("curves",self.curves_button,lambda e:self.register("curves",e),"Select curves.");_button(row,"Clear",self.clear_curves);cl.addLayout(row)
        self.layout.addWidget(self.curves_box)
        self.targets_box=QtWidgets.QGroupBox("Faces / bodies");tl=QtWidgets.QVBoxLayout(self.targets_box)
        tl.addWidget(self.targets_label)
        row=QtWidgets.QHBoxLayout();self.targets_button=QtWidgets.QPushButton("Use selected faces");row.addWidget(self.targets_button)
        self.inputs.bind("targets",self.targets_button,lambda e:self.register("targets",e),"Select target faces or bodies.");_button(row,"Clear",self.clear_targets);tl.addLayout(row)
        self.layout.addWidget(self.targets_box)
        for button in (self.curves_button,self.targets_button):button.setCheckable(True)
        self.mode=QtWidgets.QComboBox();self.mode.addItems(PROJECTIONS);self.mode.setCurrentText(str(obj.Projection))
        self.layout.addWidget(self.mode)
        self.direction=DirectionControls(self,self.layout)
        self.both=QtWidgets.QCheckBox("Both Sides");self.both.setChecked(obj.BothSides);self.layout.addWidget(self.both)
        self.flip=QtWidgets.QCheckBox("Flip");self.flip.setChecked(obj.Flip);self.layout.addWidget(self.flip)
        self.keep_box=QtWidgets.QGroupBox("Keep Point (optional)");kl=QtWidgets.QVBoxLayout(self.keep_box)
        self.keep_label=QtWidgets.QLabel();self.keep_label.setWordWrap(True);kl.addWidget(self.keep_label)
        _button(kl,"Keep all runs",self.clear_keep)
        self.layout.addWidget(self.keep_box)
        self.layout.addWidget(self.status)
        self.mode.currentIndexChanged.connect(self.refresh);self.both.toggled.connect(self.refresh);self.flip.toggled.connect(self.refresh)
        self.chain.toggled.connect(self.removePreselection)
        self.refresh();self.observe()

    @property
    def pick_role(self):return self.inputs.role

    def _set_pick_role(self,role):self.inputs.set_role(role)

    def _input_picks(self,role,picks):
        refs=[]
        for o,n in picks:
            if role=="curves" and _is_curve(o,n):
                if self.chain.isChecked() and n.startswith("Edge"):
                    refs.extend((o,s) for s in connected_edge_names(o,n))
                else:refs.append((o,n))
            elif role=="targets" and _is_surface(o,n):refs.append((o,n))
        return refs

    def _merge_picks(self,role,picks):
        prop="Curves" if role=="curves" else "Targets"
        old=getattr(self.obj,prop)
        existing=[(o,n) for o,names in old for n in (names or [""])]
        merged=normalize_refs(_group(existing+picks))
        if merged==old:return False
        setattr(self.obj,prop,merged);self.obj.UseKeepPoint=False
        return True

    def register(self,role,entries):
        picks=self._input_picks(role,pairs(entries))
        if not picks or not self._merge_picks(role,picks):return False
        self.refresh();return True

    def pick_curves(self):self.inputs.request("curves")
    def pick_targets(self):self.inputs.request("targets")
    def clear_curves(self):
        self.inputs.cancel("curves");self.obj.Curves=[];self.obj.UseKeepPoint=False;self.refresh()
    def clear_targets(self):
        self.inputs.cancel("targets");self.obj.Targets=[];self.obj.UseKeepPoint=False;self.refresh()
    def clear_keep(self):self.obj.UseKeepPoint=False;self.refresh()

    def refresh(self,*_):
        self.obj.Projection=self.mode.currentText();along=self.mode.currentText()=="Along Direction"
        self.direction.update()
        self.obj.BothSides=self.both.isChecked();self.obj.Flip=self.flip.isChecked()
        if not along:self.inputs.cancel("direction")
        self.direction.box.setVisible(along);self.both.setVisible(along);self.flip.setVisible(along and not self.both.isChecked());self.keep_box.setVisible(along)
        self.curves_label.setText(_refs_text(self.obj.Curves));self.targets_label.setText(_refs_text(self.obj.Targets))
        self.overlay.selected(flatten_refs(self.obj.Curves))
        self.keep_label.setText("One run selected — click Keep all runs to reset." if self.obj.UseKeepPoint else "Click a projected curve to keep only its connected run.")
        self.busy=True
        try:self.obj.touch();self.doc.recompute()
        finally:self.busy=False
        self.valid=self.obj.StatusMessage=="OK" and not self.obj.Shape.isNull()
        message="Projected curve ready — {} connected run(s).".format(len(self.obj.Shape.Wires)) if self.valid else self.obj.StatusMessage
        self.status.setText(message,error=not self.valid)

    def setPreselection(self,docname,objname,subname,*_):
        if self.pick_role!="curves":self.removePreselection();return
        def resolver(o,n):return connected_edge_names(o,n) if _is_curve(o,n) else []
        self.overlay.hover_from(self,docname,objname,subname,resolver)

    def addSelection(self,docname,objname,subname,point):
        if self.finished or self.busy or docname!=self.doc.Name:return
        if self.inputs.handle(docname,objname,subname,point):return
        if objname==self.obj.Name and subname.startswith("Edge") and self.mode.currentText()=="Along Direction" and self.valid:
            self.obj.KeepPoint=App.Vector(point);self.obj.UseKeepPoint=True;self.refresh()
            try:Gui.Selection.clearSelection()
            except Exception:pass


class TrimProjectView:
    def __init__(self,vobj,kind):
        self.kind=kind;vobj.Proxy=self
        vobj.ShapeColor=SURFACE_COLOR;vobj.LineColor=SURFACE_LINE_COLOR
        if kind=="Projected Curve":vobj.LineColor=(.1,.55,.7);vobj.LineWidth=3.
    def getIcon(self):return icon_path("trim.svg" if self.kind=="Trim Surface" else "project.svg")
    def claimChildren(self):return []
    def doubleClicked(self,vobj):
        if Gui.Control.activeDialog():return False
        obj=vobj.Object;obj.Document.openTransaction("Edit "+self.kind)
        try:Gui.Control.showDialog(TrimPanel(obj) if self.kind=="Trim Surface" else ProjectionPanel(obj))
        except Exception:obj.Document.abortTransaction();raise
        return True
    def dumps(self):return self.kind
    def loads(self,state):self.kind=state or "Trim Surface"


class TrimProjectCommand:
    def __init__(self,kind):self.kind=kind
    def GetResources(self):
        return {"Pixmap":icon_path("trim.svg" if self.kind=="Trim Surface" else "project.svg"),
                "MenuText":self.kind,"ToolTip":"Trim surfaces by plane, face or curves and click regions to keep" if self.kind=="Trim Surface" else "Project 3D curves onto faces along a direction or by nearest points"}
    def IsActive(self):return App.ActiveDocument is not None and not Gui.Control.activeDialog()
    def Activated(self):
        doc=App.ActiveDocument
        if not doc or Gui.Control.activeDialog():return
        initial=selected_entries(doc)
        doc.openTransaction("Create "+self.kind)
        try:
            if self.kind=="Trim Surface":
                obj=create_trim(doc)
                TrimProjectView(obj.ViewObject,self.kind);panel=TrimPanel(obj)
                # More than one surface may be source or cutter: do not guess.
                surfaces=[e for e in initial if _is_surface(e[0],e[1]) and not e[0].Shape.Solids and not is_datum_plane(e[0])]
                panel.inputs.prefill("source",surfaces)
                if obj.Source:
                    panel.inputs.prefill("tools",[e for e in initial if is_datum_plane(e[0])])
            else:
                obj=create_projection(doc)
                TrimProjectView(obj.ViewObject,self.kind);panel=ProjectionPanel(obj)
                panel.inputs.prefill("curves",[e for e in initial if _is_curve(e[0],e[1])])
                panel.inputs.prefill("targets",[e for e in initial if _is_surface(e[0],e[1])])
            Gui.Control.showDialog(panel)
        except Exception as e:
            doc.abortTransaction();App.Console.PrintError("Campsmith "+self.kind+": "+str(e)+"\n")

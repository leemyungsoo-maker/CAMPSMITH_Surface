# SPDX-License-Identifier: LGPL-2.1-or-later
"""Minimal Boundary Surface panel: curves, edges, and per-edge tangency."""
import FreeCAD as App
import FreeCADGui as Gui
from .task_status import StatusLabel
from .gui import QtCore, QtWidgets, subobject_ref, ProfileLabels
from .patch_gui import selected_boundary
from .patch import boundary_chain
from .boundary import create_boundary, SurfaceBoundary
from .loft import _world_shape
from .selection_preview import ChainOverlay
from .input_selection import selected_entries,InputSelection,recompute_preview
from . import icon_path, SURFACE_COLOR, SURFACE_LINE_COLOR


def _flat(refs):
    rows=[]
    for obj,names in refs:
        if obj is None:continue
        actual=[n for n in names if n]
        if not actual and not obj.Shape.Faces:
            actual=["Edge"+str(i+1) for i in range(len(obj.Shape.Edges))]
        rows.extend((obj,n) for n in actual)
    return rows


def _group(refs):
    groups=[]
    for obj,name in refs:
        # Only merge consecutive picks. LinkSubList supports repeated objects,
        # so interleaved picks retain their order after saving and reopening.
        if groups and groups[-1][0]==obj:groups[-1][1].append(name)
        else:groups.append((obj,[name]))
    return groups


def _split(refs):
    return ([r for r in refs if not r[0].Shape.Faces],[r for r in refs if r[0].Shape.Faces])


def internal_chain(obj,seed,tol=1e-6):
    """Follow an endpoint-connected guide within its own curve object.

    Stop at branches rather than accidentally collecting another guide.
    A crossing in edge interiors is not a connection for chain picking.
    """
    if obj.Shape.Faces:raise ValueError("Select sketches or standalone internal curves.")
    if not seed.startswith("Edge") or not seed[4:].isdigit():return []
    edges=obj.Shape.Edges;i=int(seed[4:])-1
    if i not in range(len(edges)):raise ValueError("Missing internal curve edge.")
    points=[[v.Point for v in e.Vertexes] for e in edges]
    seen={i};todo=[i]
    while todo:
        j=todo.pop()
        for p in points[j]:
            nearby=[k for k,vs in enumerate(points) if k!=j and any((p-q).Length<=tol for q in vs)]
            if len(nearby)==1 and nearby[0] not in seen:
                seen.add(nearby[0]);todo.append(nearby[0])
    return ["Edge"+str(j+1) for j in sorted(seen)]


class EdgeLabels(ProfileLabels):
    def update_edges(self,refs,selected):
        if self.root is None:return
        c=self.coin
        try:
            self.root.removeAllChildren()
            pick=c.SoPickStyle();pick.style.setValue(c.SoPickStyle.UNPICKABLE);self.root.addChild(pick)
            for number,(obj,name) in enumerate(refs,1):
                e=_world_shape(obj,name);p=e.valueAt((e.FirstParameter+e.LastParameter)/2)
                node=c.SoSeparator();m=c.SoMaterial()
                active=(obj,name) in selected
                m.diffuseColor.setValue(*((1.,.1,.7) if active else (.9,.32,.05)))
                node.addChild(m)
                if active:
                    coords=c.SoCoordinate3()
                    pts=[tuple(e.valueAt(e.FirstParameter+(e.LastParameter-e.FirstParameter)*i/32)) for i in range(33)]
                    coords.point.setValues(0,len(pts),pts)
                    style=c.SoDrawStyle();style.lineWidth.setValue(3.)
                    line=c.SoLineSet();line.numVertices.setValue(len(pts))
                    for child in (style,coords,line):node.addChild(child)
                trans=c.SoTranslation();trans.translation.setValue(p.x,p.y,p.z)
                font=c.SoFont();font.name.setValue("Arial:Bold");font.size.setValue(22.)
                label=c.SoText2()
                label.string.setValue(str(number));label.justification.setValue(c.SoText2.CENTER)
                for child in (trans,font,label):node.addChild(child)
                self.root.addChild(node)
        except Exception:pass


class BoundaryPanel:
    def __init__(self,obj):
        self.obj,self.doc=obj,obj.Document
        self.curves=_flat(obj.BoundaryCurves);self.edges=_flat(obj.BoundaryEdges)
        SurfaceBoundary.add_properties(obj)
        self.tangents=_flat(obj.TangentEdges);self.curvatures=_flat(obj.CurvatureEdges)
        self.internal=_flat(obj.InternalCurves);self.curve_tangents=_flat(obj.TangentCurves)
        self.labels=EdgeLabels();self.overlay=ChainOverlay()
        self.finished=False;self.observing=False;self.calculating=False
        self.inputs=InputSelection(self,lambda _:self.removePreselection())
        self.form=QtWidgets.QWidget();self.form.setWindowTitle("Boundary Surface")
        layout=QtWidgets.QVBoxLayout(self.form)
        boundary_box=QtWidgets.QGroupBox("Boundary");outer=QtWidgets.QVBoxLayout(boundary_box);layout.addWidget(boundary_box)
        outer.addWidget(QtWidgets.QLabel("Boundary Curves"))
        self.curve_table=self.table("Curve");outer.addWidget(self.curve_table)
        outer.addWidget(QtWidgets.QLabel("Boundary Edges"))
        self.edge_table=self.table("Edge");outer.addWidget(self.edge_table)
        self.curve_table.itemSelectionChanged.connect(self.update_labels);self.edge_table.itemSelectionChanged.connect(self.update_labels)
        self.chain=QtWidgets.QCheckBox("Chain Selection");self.chain.setChecked(False);outer.addWidget(self.chain)
        self.chain.toggled.connect(lambda on:self.chain_mode_changed(self.chain,on))
        row=QtWidgets.QHBoxLayout()
        for title,fn in (("Add selection",self.add_selection),("Remove",self.remove),("Clear",self.clear)):
            button=QtWidgets.QPushButton(title);row.addWidget(button)
            if title=="Add selection":self.inputs.bind("boundary",button,self.register_boundary,"Select boundary curves or surface edges.");self.add_button=button
            else:button.clicked.connect(fn)
        outer.addLayout(row)
        continuity_row=QtWidgets.QHBoxLayout();outer.addLayout(continuity_row)
        for mode in ("G0","G1"):
            button=QtWidgets.QPushButton("Set selected "+mode);continuity_row.addWidget(button)
            button.clicked.connect(lambda _=False,m=mode:self.set_selected_continuity(m))
        inner_box=QtWidgets.QGroupBox("Internal Curves");inner_layout=QtWidgets.QVBoxLayout(inner_box);layout.addWidget(inner_box)
        self.internal_list=QtWidgets.QListWidget();self.internal_list.setMaximumHeight(88)
        self.internal_list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        inner_layout.addWidget(self.internal_list)
        self.internal_chain=QtWidgets.QCheckBox("Chain Selection");self.internal_chain.setChecked(False)
        self.internal_chain.setToolTip("Click a guide edge to add its connected internal chain. Stops at branches.")
        self.internal_chain.toggled.connect(lambda on:self.chain_mode_changed(self.internal_chain,on))
        inner_layout.addWidget(self.internal_chain)
        row=QtWidgets.QHBoxLayout()
        for title,fn in (("Add selection",self.add_internal),("Remove",self.remove_internal),("Clear",self.clear_internal)):
            button=QtWidgets.QPushButton(title);row.addWidget(button)
            if title=="Add selection":self.inputs.bind("internal",button,self.register_internal,"Select internal guide curves.");self.internal_button=button
            else:button.clicked.connect(fn)
        inner_layout.addLayout(row)
        hint=QtWidgets.QLabel("One closed boundary. Curve G1 uses a virtual face normal to the curve plane. Internal curves constrain the shape without closing the boundary.")
        hint.setWordWrap(True);layout.addWidget(hint)
        self.status=StatusLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        self.sync();self.refresh()
        try:Gui.Selection.addObserver(self);self.observing=True
        except Exception:pass

    def getStandardButtons(self):
        buttons=QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel
        return int(getattr(buttons,"value",buttons))

    @staticmethod
    def table(label):
        table=QtWidgets.QTableWidget(0,2);table.setHorizontalHeaderLabels([label,"Continuity"])
        table.verticalHeader().show();table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(0,QtWidgets.QHeaderView.Stretch)
        table.horizontalHeader().setSectionResizeMode(1,QtWidgets.QHeaderView.Fixed)
        sample=QtWidgets.QPushButton("Calc...");table.setColumnWidth(1,max(76,sample.sizeHint().width()+12))
        table.setFixedHeight(150);return table

    def sync(self):
        self.internal_list.clear()
        for obj,name in self.internal:self.internal_list.addItem(obj.Label+" / "+name)
        for table,refs,curve in ((self.curve_table,self.curves,True),(self.edge_table,self.edges,False)):
            table.blockSignals(True);table.setRowCount(0);table.setRowCount(len(refs))
            start=1 if curve else len(self.curves)+1
            table.setVerticalHeaderLabels([str(start+i) for i in range(len(refs))])
            for i,ref in enumerate(refs):
                obj,name=ref
                table.setItem(i,0,QtWidgets.QTableWidgetItem(obj.Label+" / "+name))
                mode=QtWidgets.QPushButton(self.continuity_label(ref,curve))
                tip="Click to toggle G0 / G1."
                if curve:tip+=" G1 uses a virtual support perpendicular to the curve plane."
                elif ref in self.curvatures:tip="Legacy G2: click to explicitly change to G0."
                mode.setToolTip(tip)
                mode.clicked.connect(lambda _=False,r=ref,c=curve,t=table,row=i,b=mode:self.toggle_continuity(r,c,t,row,b))
                table.setCellWidget(i,1,mode)
            table.blockSignals(False)

    def continuity_label(self,ref,curve):
        if not curve and ref in self.curvatures:return "G2"
        return "G1" if ref in (self.curve_tangents if curve else self.tangents) else "G0"

    def toggle_continuity(self,ref,curve,table,row,button):
        if self.finished or self.calculating:return
        if ref not in (self.curves if curve else self.edges):return
        previous=(list(self.curve_tangents),list(self.tangents),list(self.curvatures))
        old=self.continuity_label(ref,curve)
        table.selectRow(row)
        self.calculating=True
        button.setText("Calc...")
        self.form.setEnabled(False)
        self.status.setText("Calculating continuity...")
        button.repaint();self.status.repaint()
        try:
            # Paint the state before the synchronous OCCT calculation while
            # excluding additional mouse/keyboard events.
            flag=getattr(QtCore.QEventLoop,"ExcludeUserInputEvents",None)
            if flag is None:flag=QtCore.QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
            QtWidgets.QApplication.processEvents(flag)
            target=self.curve_tangents if curve else self.tangents
            if ref in target:target.remove(ref)
            if not curve and ref in self.curvatures:self.curvatures.remove(ref)
            if old=="G0":target.append(ref)
            self.refresh()
            if not self.valid and old!="G2":
                message=self.status.text()
                self.curve_tangents,self.tangents,self.curvatures=previous
                self.refresh()
                self.status.setText("Continuity unchanged — "+message,error=True)
        except Exception as exc:
            self.curve_tangents,self.tangents,self.curvatures=previous
            self.refresh()
            self.status.setText("Continuity unchanged — "+str(exc),error=True)
        finally:
            button.setText(self.continuity_label(ref,curve))
            self.form.setEnabled(True);self.calculating=False

    def set_selected_continuity(self,mode):
        """Change several selected rows in one solve, not through invalid
        intermediate constraint combinations."""
        if self.finished or self.calculating:return
        selected=[]
        for table,refs,curve in ((self.curve_table,self.curves,True),(self.edge_table,self.edges,False)):
            selected.extend((refs[i],curve) for i in sorted({x.row() for x in table.selectedIndexes()}) if i<len(refs))
        if not selected:
            self.status.setText("Select boundary rows to change continuity.",error=True);return
        previous=(list(self.curve_tangents),list(self.tangents),list(self.curvatures))
        self.calculating=True;self.form.setEnabled(False);self.status.setText("Calculating continuity...")
        self.status.repaint()
        try:
            flag=getattr(QtCore.QEventLoop,"ExcludeUserInputEvents",None)
            if flag is None:flag=QtCore.QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
            QtWidgets.QApplication.processEvents(flag)
            for ref,curve in selected:
                target=self.curve_tangents if curve else self.tangents
                if ref in target:target.remove(ref)
                if not curve and ref in self.curvatures:self.curvatures.remove(ref)
                if mode=="G1":target.append(ref)
            self.refresh()
            if not self.valid:
                message=self.status.text()
                self.curve_tangents,self.tangents,self.curvatures=previous
                self.refresh();self.status.setText("Continuity unchanged — "+message,error=True)
        except Exception as exc:
            self.curve_tangents,self.tangents,self.curvatures=previous
            self.refresh();self.status.setText("Continuity unchanged — "+str(exc),error=True)
        finally:
            self.sync();self.update_labels();self.form.setEnabled(True);self.calculating=False

    def update_labels(self,*_):
        selected=[]
        for table,refs in ((self.curve_table,self.curves),(self.edge_table,self.edges)):
            selected.extend(refs[i] for i in {idx.row() for idx in table.selectedIndexes()} if i<len(refs))
        self.labels.update_edges(self.curves+self.edges,selected)

    def chain_mode_changed(self,control,on):
        # The active button, not a checkbox, decides the input destination.
        self.removePreselection()

    def _pick_ref(self,docname,objname,subname):
        if self.finished or self.calculating or docname!=self.doc.Name:return None
        source=self.doc.getObject(objname)
        if not source:return None
        obj,sub=subobject_ref(source,subname)
        if obj==self.obj or not hasattr(obj,"Shape") or not sub.startswith("Edge"):return None
        return obj,sub

    def setPreselection(self,docname,objname,subname,*_):
        if self.inputs.role=="internal" and self.internal_chain.isChecked():
            try:
                picked=self._pick_ref(docname,objname,subname)
                if not picked:self.overlay.hover([]);return
                obj,sub=picked
                refs=[(obj,n) for n in internal_chain(obj,sub)]
                # Do not preview an automatic pick which would remove a boundary.
                self.overlay.hover([] if any(r in self.curves for r in refs) else refs)
            except Exception:self.overlay.hover([])
        elif self.inputs.role=="boundary":self.overlay.hover_from(self,docname,objname,subname,boundary_chain)
        else:self.removePreselection()
    def removePreselection(self,*_):self.overlay.hover([])

    def add_internal_refs(self,refs,move_boundary=False):
        if any(obj.Shape.Faces for obj,_ in refs):raise ValueError("Select sketches or standalone internal curves.")
        if not move_boundary and any(r in self.curves for r in refs):
            # A click on the existing rim must not remove it from Boundary Curves.
            return
        changed=False
        for ref in refs:
            if ref not in self.internal:self.internal.append(ref);changed=True
            if ref in self.curves:self.curves.remove(ref);changed=True
            if ref in self.curve_tangents:self.curve_tangents.remove(ref);changed=True
        if changed:self.sync();self.refresh()
        return changed

    def add_internal(self):self.inputs.request("internal")

    def register_internal(self,entries):
        refs=selected_boundary(self.doc,self.obj,False,entries)
        refs=[(o,n) for o,n in refs if not o.Shape.Faces]
        if self.internal_chain.isChecked():
            expanded=[]
            for obj,seed in refs:
                for name in internal_chain(obj,seed):
                    if (obj,name) not in expanded:expanded.append((obj,name))
            refs=expanded
        # Never silently move a registered boundary into the internal list.
        return self.add_internal_refs(refs,move_boundary=False)

    def add_refs(self,refs):
        curves,edges=_split(refs)
        new_curves=[r for r in curves if r not in self.curves and r not in self.internal]
        new_edges=[r for r in edges if r not in self.edges]
        if not new_curves and not new_edges:return False
        self.curves.extend(new_curves);self.edges.extend(new_edges);self.sync();self.refresh();return True

    def addSelection(self,docname,objname,subname,point):
        if not self.calculating:self.inputs.handle(docname,objname,subname,point)

    def add_selection(self):self.inputs.request("boundary")

    def register_boundary(self,entries):
        return self.add_refs(selected_boundary(self.doc,self.obj,self.chain.isChecked(),entries))

    def remove(self):
        for i in sorted({idx.row() for idx in self.curve_table.selectedIndexes()},reverse=True):
            ref=self.curves.pop(i)
            if ref in self.curve_tangents:self.curve_tangents.remove(ref)
        for i in sorted({idx.row() for idx in self.edge_table.selectedIndexes()},reverse=True):
            ref=self.edges.pop(i)
            if ref in self.tangents:self.tangents.remove(ref)
            if ref in self.curvatures:self.curvatures.remove(ref)
        self.sync();self.refresh()

    def remove_internal(self):
        for i in sorted([self.internal_list.row(item) for item in self.internal_list.selectedItems()],reverse=True):self.internal.pop(i)
        self.sync();self.refresh()

    def clear_internal(self):
        self.inputs.cancel("internal");self.internal=[];self.sync();self.refresh()

    def clear(self):
        self.inputs.cancel("boundary");self.curves=[];self.edges=[];self.tangents=[];self.curvatures=[];self.curve_tangents=[];self.sync();self.refresh()

    def refresh(self,*_):
        if self.curvatures:
            self.valid=False
            self.update_labels();self.overlay.selected(self.curves+self.edges+self.internal)
            self.status.setText("Legacy G2 is temporarily disabled. Choose G0/G1 on every legacy edge to edit, or Cancel to preserve the saved settings.",error=True)
            return
        self.obj.BoundaryCurves=_group(self.curves);self.obj.BoundaryEdges=_group(self.edges)
        self.obj.TangentEdges=_group(self.tangents);self.obj.CurvatureEdges=_group(self.curvatures)
        self.obj.InternalCurves=_group(self.internal);self.obj.TangentCurves=_group(self.curve_tangents)
        self.update_labels();self.overlay.selected(self.curves+self.edges+self.internal)
        recompute_preview(self,bool(self.curves or self.edges),"Select boundary curves and/or surface edges.")
        self.valid=self.obj.StatusMessage=="OK" and not self.obj.Shape.isNull()
        self.status.setText(("Boundary surface ready — "+str(len(self.tangents)+len(self.curve_tangents))+" G1, "+str(len(self.internal))+" internal curve(s) verified.")
                            if self.valid else self.obj.StatusMessage or "Choose a closed boundary.",error=not self.valid)
        if self.valid and self.obj.MaximumTolerance.Value>1e-4:
            self.status.setText(self.status.text()+"\nBRep tolerance: {:.6g} mm; check geometry before Thickness.".format(self.obj.MaximumTolerance.Value))

    def cleanup(self):
        self.inputs.cancel();self.labels.close();self.overlay.close()
        if self.observing:
            try:Gui.Selection.removeObserver(self)
            except Exception:pass
            self.observing=False

    def accept(self):
        if self.finished:return True
        if self.calculating:return False
        self.refresh()
        if not self.valid:return False
        self.finished=True;self.cleanup();self.doc.commitTransaction();Gui.Control.closeDialog();return True

    def reject(self):
        if self.calculating:return False
        if not self.finished:
            self.finished=True;self.cleanup();self.doc.abortTransaction();self.doc.recompute()
        Gui.Control.closeDialog();return True


class BoundaryViewProvider:
    def __init__(self,vobj):
        vobj.Proxy=self;vobj.ShapeColor=SURFACE_COLOR;vobj.LineColor=SURFACE_LINE_COLOR
    def getIcon(self):return icon_path("boundary.svg")
    def doubleClicked(self,vobj):
        if Gui.Control.activeDialog():return False
        obj=vobj.Object;obj.Document.openTransaction("Edit Boundary Surface")
        try:Gui.Control.showDialog(BoundaryPanel(obj))
        except Exception:obj.Document.abortTransaction();raise
        return True
    def dumps(self):return None
    def loads(self,state):pass


class BoundaryCommand:
    def GetResources(self):
        return {"Pixmap":icon_path("boundary.svg"),"MenuText":"Boundary Surface",
                "ToolTip":"Fill one boundary loop of curves and surface edges with per-edge tangent conditions"}
    def IsActive(self):return App.ActiveDocument is not None and not Gui.Control.activeDialog()
    def Activated(self):
        doc=App.ActiveDocument
        if not doc or Gui.Control.activeDialog():return
        initial=selected_entries(doc)
        doc.openTransaction("Create Boundary Surface")
        try:
            obj=create_boundary(doc,[],[])
            BoundaryViewProvider(obj.ViewObject);panel=BoundaryPanel(obj)
            panel.inputs.prefill("boundary",initial)
            Gui.Control.showDialog(panel)
        except Exception as exc:
            doc.abortTransaction();App.Console.PrintError("Campsmith Boundary Surface: "+str(exc)+"\n")

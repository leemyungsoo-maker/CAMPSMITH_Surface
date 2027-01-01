# SPDX-License-Identifier: LGPL-2.1-or-later
"""Minimal Boundary Surface panel: curves, edges, and per-edge tangency."""
import FreeCAD as App
import FreeCADGui as Gui
from .gui import QtWidgets, subobject_ref, ProfileLabels
from .patch_gui import selected_boundary
from .patch import boundary_chain
from .boundary import create_boundary, SurfaceBoundary
from .loft import _world_shape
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
        existing=next((r for r in groups if r[0]==obj),None)
        if existing:existing[1].append(name)
        else:groups.append((obj,[name]))
    return groups


def _split(refs):
    return ([r for r in refs if not r[0].Shape.Faces],[r for r in refs if r[0].Shape.Faces])


class EdgeLabels(ProfileLabels):
    def update_edges(self,refs,selected):
        if self.root is None:return
        c=self.coin
        try:
            self.root.removeAllChildren()
            for obj,name in refs:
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
                label=c.SoText2();num=name[4:]
                if sum(other==name for _,other in refs)>1:num=obj.Label+" "+num
                label.string.setValue(num);label.justification.setValue(c.SoText2.CENTER)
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
        self.labels=EdgeLabels()
        self.finished=False;self.observing=False
        self.form=QtWidgets.QWidget();self.form.setWindowTitle("Boundary Surface")
        layout=QtWidgets.QVBoxLayout(self.form)
        layout.addWidget(QtWidgets.QLabel("Boundary Curves"))
        self.curve_list=QtWidgets.QListWidget();self.curve_list.setMaximumHeight(110)
        self.curve_list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        layout.addWidget(self.curve_list)
        curve_row=QtWidgets.QHBoxLayout()
        for title,value in (("Curve G0",False),("Curve G1 ⟂ plane",True)):
            button=QtWidgets.QPushButton(title);button.clicked.connect(lambda _,v=value:self.set_curve_mode(v));curve_row.addWidget(button)
        layout.addLayout(curve_row)
        layout.addWidget(QtWidgets.QLabel("Boundary Edges"))
        self.edge_table=QtWidgets.QTableWidget(0,2);self.edge_table.setHorizontalHeaderLabels(["Edge","Continuity"])
        self.edge_table.verticalHeader().hide();self.edge_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.edge_table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.edge_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.edge_table.horizontalHeader().setSectionResizeMode(0,QtWidgets.QHeaderView.Stretch)
        self.edge_table.horizontalHeader().setSectionResizeMode(1,QtWidgets.QHeaderView.Fixed)
        sample=QtWidgets.QComboBox();sample.addItems(["G0","G1","G2"]);self.edge_table.setColumnWidth(1,max(76,sample.sizeHint().width()+12))
        self.edge_table.setMinimumHeight(110);self.edge_table.setMaximumHeight(190)
        layout.addWidget(self.edge_table)
        self.edge_table.itemSelectionChanged.connect(self.update_labels)
        layout.addWidget(QtWidgets.QLabel("Internal Curves"))
        self.internal_list=QtWidgets.QListWidget();self.internal_list.setMaximumHeight(88)
        self.internal_list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        layout.addWidget(self.internal_list)
        button=QtWidgets.QPushButton("Add internal selection");button.clicked.connect(self.add_internal);layout.addWidget(button)
        self.chain=QtWidgets.QCheckBox("Chain Selection");self.chain.setChecked(False);layout.addWidget(self.chain)
        row=QtWidgets.QHBoxLayout()
        for title,fn in (("Add selection",self.add_selection),("Remove",self.remove),("Clear",self.clear)):
            button=QtWidgets.QPushButton(title);button.clicked.connect(fn);row.addWidget(button)
        layout.addLayout(row)
        hint=QtWidgets.QLabel("One closed boundary. Curve G1 uses a virtual face normal to the curve plane. Internal curves constrain the shape without closing the boundary.")
        hint.setWordWrap(True);layout.addWidget(hint)
        self.status=QtWidgets.QLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        self.sync();self.refresh()
        try:Gui.Selection.addObserver(self);self.observing=True
        except Exception:pass

    def getStandardButtons(self):
        buttons=QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel
        return int(getattr(buttons,"value",buttons))

    def sync(self):
        self.curve_list.clear()
        for obj,name in self.curves:self.curve_list.addItem(obj.Label+" / "+name+("  [G1]" if (obj,name) in self.curve_tangents else "  [G0]"))
        self.internal_list.clear()
        for obj,name in self.internal:self.internal_list.addItem(obj.Label+" / "+name)
        self.edge_table.setRowCount(0);self.edge_table.setRowCount(len(self.edges))
        for i,ref in enumerate(self.edges):
            obj,name=ref
            self.edge_table.setItem(i,0,QtWidgets.QTableWidgetItem(obj.Label+" / "+name))
            mode=QtWidgets.QComboBox();mode.addItems(["G0","G1","G2"])
            mode.setCurrentIndex(2 if ref in self.curvatures else int(ref in self.tangents))
            mode.currentIndexChanged.connect(lambda value,r=ref:self.set_tangent(r,value))
            mode.activated.connect(lambda _,row=i:self.edge_table.selectRow(row))
            self.edge_table.setCellWidget(i,1,mode)

    def set_tangent(self,ref,value):
        if ref not in self.edges:return
        if ref in self.tangents:self.tangents.remove(ref)
        if ref in self.curvatures:self.curvatures.remove(ref)
        if value==1:self.tangents.append(ref)
        if value==2:self.curvatures.append(ref)
        self.refresh()

    def update_labels(self,*_):
        selected=[self.edges[i] for i in {idx.row() for idx in self.edge_table.selectedIndexes()} if i<len(self.edges)]
        self.labels.update_edges(self.edges,selected)

    def set_curve_mode(self,value):
        for item in self.curve_list.selectedItems():
            ref=self.curves[self.curve_list.row(item)]
            if value and ref not in self.curve_tangents:self.curve_tangents.append(ref)
            elif not value and ref in self.curve_tangents:self.curve_tangents.remove(ref)
        self.sync();self.refresh()

    def add_internal(self):
        try:
            refs=selected_boundary(self.doc,self.obj,False)
            if any(obj.Shape.Faces for obj,_ in refs):raise ValueError("Select sketches or standalone internal curves.")
            for ref in refs:
                if ref not in self.internal:self.internal.append(ref)
                if ref in self.curves:self.curves.remove(ref)
                if ref in self.curve_tangents:self.curve_tangents.remove(ref)
            self.sync();self.refresh()
        except Exception as exc:self.status.setText(str(exc))

    def add_refs(self,refs):
        curves,edges=_split(refs)
        new_curves=[r for r in curves if r not in self.curves and r not in self.internal]
        new_edges=[r for r in edges if r not in self.edges]
        if not new_curves and not new_edges:return
        self.curves.extend(new_curves);self.edges.extend(new_edges);self.sync();self.refresh()

    def addSelection(self,docname,objname,subname,point):
        if self.finished or not self.chain.isChecked() or docname!=self.doc.Name:return
        source=self.doc.getObject(objname)
        if not source:return
        obj,sub=subobject_ref(source,subname)
        if obj==self.obj or not hasattr(obj,"Shape") or not sub.startswith("Edge"):return
        try:self.add_refs([(obj,n) for n in boundary_chain(obj,sub)])
        except Exception as exc:self.status.setText(str(exc))

    def add_selection(self):
        try:self.add_refs(selected_boundary(self.doc,self.obj,self.chain.isChecked()))
        except Exception as exc:self.status.setText(str(exc))

    def remove(self):
        for i in sorted([self.curve_list.row(item) for item in self.curve_list.selectedItems()],reverse=True):
            ref=self.curves.pop(i)
            if ref in self.curve_tangents:self.curve_tangents.remove(ref)
        for i in sorted({idx.row() for idx in self.edge_table.selectedIndexes()},reverse=True):
            ref=self.edges.pop(i)
            if ref in self.tangents:self.tangents.remove(ref)
            if ref in self.curvatures:self.curvatures.remove(ref)
        for i in sorted([self.internal_list.row(item) for item in self.internal_list.selectedItems()],reverse=True):
            self.internal.pop(i)
        self.sync();self.refresh()

    def clear(self):
        self.curves=[];self.edges=[];self.tangents=[];self.curvatures=[];self.internal=[];self.curve_tangents=[];self.sync();self.refresh()

    def refresh(self,*_):
        self.obj.BoundaryCurves=_group(self.curves);self.obj.BoundaryEdges=_group(self.edges)
        self.obj.TangentEdges=_group(self.tangents);self.obj.CurvatureEdges=_group(self.curvatures)
        self.obj.InternalCurves=_group(self.internal);self.obj.TangentCurves=_group(self.curve_tangents)
        self.update_labels()
        self.doc.recompute()
        self.valid=self.obj.StatusMessage=="OK" and not self.obj.Shape.isNull()
        self.status.setText(("Boundary surface ready — "+str(len(self.tangents)+len(self.curve_tangents))+" G1, "+str(len(self.curvatures))+" G2, "+str(len(self.internal))+" internal curve(s) verified.")
                            if self.valid else self.obj.StatusMessage or "Choose a closed boundary.")
        if self.valid and self.obj.MaximumTolerance.Value>1e-4:
            self.status.setText(self.status.text()+"\nBRep tolerance: {:.6g} mm; check geometry before Thickness.".format(self.obj.MaximumTolerance.Value))

    def cleanup(self):
        self.labels.close()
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
        doc.openTransaction("Create Boundary Surface")
        try:
            curves,edges=_split(selected_boundary(doc,chain=False))
            obj=create_boundary(doc,_group(curves),_group(edges))
            BoundaryViewProvider(obj.ViewObject);Gui.Control.showDialog(BoundaryPanel(obj))
        except Exception as exc:
            doc.abortTransaction();App.Console.PrintError("Campsmith Boundary Surface: "+str(exc)+"\n")

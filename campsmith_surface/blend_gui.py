# SPDX-License-Identifier: LGPL-2.1-or-later
"""Interactive FreeCAD task panel for the parametric 3D Blend Curve."""
import FreeCAD as App
import FreeCADGui as Gui
from .task_status import StatusLabel
from .gui import QtWidgets, subobject_ref
from .input_selection import selected_entries,InputSelection,recompute_preview
from . import icon_path
from .blend import (CONTINUITY, create_blend, resolve_edge, edge_point,
                    default_parameters)


def edge_ref(source,name):
    obj,sub=subobject_ref(source,name)
    if sub and not sub.startswith("Edge"):
        return None
    ref=(obj,[sub]) if sub else (obj,[""])
    try:
        resolve_edge(ref)
        return ref
    except Exception:
        return None


def selected_edges(doc,exclude=None):
    result=[]
    for sel in Gui.Selection.getSelectionEx():
        if not sel.Object or sel.Object.Document != doc:
            continue
        points=list(getattr(sel,"PickedPoints",[]))
        for i,name in enumerate(list(sel.SubElementNames) or [""]):
            ref=edge_ref(sel.Object,name)
            if ref and ref[0] != exclude:
                result.append((ref,points[i] if i<len(points) and name else None))
    return result


def picked_parameter(ref,point,default):
    if point is None:return default
    edge=resolve_edge(ref)
    return 0.0 if (edge_point(edge,0)-point).Length < (edge_point(edge,1)-point).Length else 1.0


class Markers:
    """Small transient 3D endpoint dots, kept out of the FreeCAD document."""
    def __init__(self):
        self.root=None;self.graph=None
        try:
            from pivy import coin
            self.coin=coin
            self.graph=Gui.activeDocument().activeView().getSceneGraph()
            self.root=coin.SoAnnotation();self.graph.addChild(self.root)
        except Exception:
            self.root=None

    def update(self,items):
        if self.root is None:return
        try:
            self.root.removeAllChildren()
            for i,(ref,param) in enumerate(items):
                if not ref:continue
                p=edge_point(resolve_edge(ref),param)
                node=self.coin.SoSeparator()
                color=self.coin.SoMaterial();color.diffuseColor.setValue(*( (1.0,0.48,0.10) if i==0 else (0.05,0.75,0.85) ))
                style=self.coin.SoDrawStyle();style.pointSize=9
                coord=self.coin.SoCoordinate3();coord.point.set1Value(0,p.x,p.y,p.z)
                for child in (color,style,coord,self.coin.SoPointSet()):node.addChild(child)
                self.root.addChild(node)
        except Exception:
            pass

    def close(self):
        if self.graph is not None and self.root is not None:
            try:self.graph.removeChild(self.root)
            except Exception:pass
        self.root=None


class BlendEndControls:
    def __init__(self,panel,index,layout):
        self.panel,self.index=panel,index
        prefix=self.prefix=("Start","End")[index]
        o=panel.obj
        self.ref=getattr(o,prefix+"Edge")
        box=QtWidgets.QGroupBox(("Start / Curve 1","End / Curve 2")[index])
        grid=QtWidgets.QFormLayout(box)
        self.label=QtWidgets.QLabel();self.label.setWordWrap(True)
        grid.addRow("Curve",self.label)
        line=QtWidgets.QHBoxLayout()
        self.pick=QtWidgets.QPushButton("Pick curve")
        clear=QtWidgets.QPushButton("Clear")
        line.addWidget(self.pick);line.addWidget(clear);grid.addRow(line)
        panel.inputs.bind(index,self.pick,lambda e:panel.register(index,e),"Click near the intended endpoint of Curve {}.".format(index+1),multi=False)
        clear.clicked.connect(lambda:panel.clear(index))
        self.parameter=QtWidgets.QDoubleSpinBox()
        self.parameter.setDecimals(3);self.parameter.setRange(0,1);self.parameter.setSingleStep(0.05)
        self.parameter.setValue(getattr(o,prefix+"Parameter"))
        grid.addRow("Position (0–1)",self.parameter)
        flip=QtWidgets.QPushButton("Other endpoint")
        flip.clicked.connect(lambda:self.parameter.setValue(1.0 if self.parameter.value()<0.5 else 0.0))
        grid.addRow(flip)
        self.continuity=QtWidgets.QComboBox();self.continuity.addItems(CONTINUITY[:2])
        saved=str(getattr(o,prefix+"Continuity"))
        if saved in CONTINUITY[2:]:
            self.continuity.addItem("Legacy "+saved);self.continuity.setCurrentIndex(2);self.continuity.model().item(2).setEnabled(False)
        else:self.continuity.setCurrentText(saved)
        grid.addRow("Continuity",self.continuity)
        self.magnitude=QtWidgets.QDoubleSpinBox()
        self.magnitude.setDecimals(2);self.magnitude.setRange(0.01,100);self.magnitude.setSingleStep(.1)
        self.magnitude.setValue(getattr(o,prefix+"Magnitude"))
        grid.addRow("Magnitude",self.magnitude)
        self.reverse=QtWidgets.QCheckBox("Reverse tangent")
        self.reverse.setChecked(getattr(o,prefix+"Reverse"))
        grid.addRow(self.reverse)
        self.parameter.valueChanged.connect(panel.refresh)
        self.continuity.currentIndexChanged.connect(panel.refresh)
        self.magnitude.valueChanged.connect(panel.refresh)
        self.reverse.toggled.connect(panel.refresh)
        layout.addWidget(box)

    def write(self):
        o=self.panel.obj;p=self.prefix
        setattr(o,p+"Edge",self.ref if self.ref else None)
        setattr(o,p+"Parameter",self.parameter.value())
        setattr(o,p+"Continuity",self.continuity.currentText())
        setattr(o,p+"Magnitude",self.magnitude.value())
        setattr(o,p+"Reverse",self.reverse.isChecked())
        active=self.continuity.currentIndex()>0
        self.magnitude.setEnabled(active);self.reverse.setEnabled(active)
        self.label.setText(self.ref[0].Label+" / "+", ".join(self.ref[1]) if self.ref and self.ref[0] else "Select an edge")


class BlendPanel:
    def __init__(self,obj):
        self.obj,self.doc=obj,obj.Document
        self.finished=False;self.observing=False
        self.inputs=InputSelection(self,self.pick_role_changed)
        self.form=QtWidgets.QWidget();self.form.setWindowTitle("Blend Curve")
        layout=QtWidgets.QVBoxLayout(self.form)
        self.hint=QtWidgets.QLabel("Pick near the end of each curve in the 3D view.")
        self.hint.setWordWrap(True);layout.addWidget(self.hint)
        self.ends=[BlendEndControls(self,i,layout) for i in range(2)]
        self.status=StatusLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        self.markers=Markers()
        try:
            Gui.Selection.addObserver(self);self.observing=True
        except Exception:
            pass
        self.refresh()

    def getStandardButtons(self):
        buttons=QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel
        return int(getattr(buttons,"value",buttons))

    @property
    def armed(self):return self.inputs.role

    def pick_role_changed(self,role):
        if role is not None:self.hint.setText("Click near the intended endpoint of Curve {}.".format(role+1))
        else:self.hint.setText("Adjust continuity, magnitude or position; pick again to replace an edge.")

    def arm(self,index):self.inputs.request(index)

    def clear(self,index):
        self.inputs.cancel(index);self.ends[index].ref=None;self.refresh()

    def register(self,index,entries):
        refs=[]
        for obj,sub,point in entries:
            ref=edge_ref(obj,sub)
            if ref:refs.append((ref,point))
        if len(refs)!=1:return False
        ref,point=refs[0];end=self.ends[index]
        try:p=App.Vector(*point) if point is not None and not hasattr(point,"Length") else point
        except Exception:p=None
        param=picked_parameter(ref,p,1.0 if index==0 else 0.0)
        other=self.ends[1-index]
        if ref==other.ref and abs(other.parameter.value()-param)<1e-9:return False
        if end.ref==ref and abs(end.parameter.value()-param)<1e-9:return False
        end.ref=ref
        end.parameter.blockSignals(True);end.parameter.setValue(param);end.parameter.blockSignals(False)
        self.refresh();return True

    def addSelection(self,docname,objname,subname,point):
        self.inputs.handle(docname,objname,subname,point)

    def refresh(self,*_):
        if any(end.continuity.currentIndex()>=2 for end in self.ends):
            self.valid=False
            self.status.setText("Legacy G2/G3 is temporarily disabled. Choose G0/G1 at both ends to edit, or Cancel to preserve the saved settings.",error=True)
            return
        for end in self.ends:end.write()
        recompute_preview(self,all(end.ref for end in self.ends),"Select the two blend curves.")
        self.valid=self.obj.StatusMessage=="OK" and not self.obj.Shape.isNull()
        self.status.setText("Preview ready — length {:.3f} mm".format(self.obj.Shape.Length) if self.valid else self.obj.StatusMessage,error=not self.valid)
        self.markers.update([(end.ref,end.parameter.value()) for end in self.ends])
        if self.armed is not None:self.hint.setText("Click near the intended endpoint of Curve {}.".format(self.armed+1))
        else:self.hint.setText("Adjust continuity, magnitude or position; pick again to replace an edge.")

    def cleanup(self):
        self.inputs.cancel()
        if self.observing:
            try:Gui.Selection.removeObserver(self)
            except Exception:pass
            self.observing=False
        self.markers.close()

    def accept(self):
        if self.finished:return True
        self.refresh()
        if not self.valid:return False
        self.finished=True;self.cleanup();self.doc.commitTransaction()
        Gui.Control.closeDialog();return True

    def reject(self):
        if not self.finished:
            self.finished=True;self.cleanup();self.doc.abortTransaction();self.doc.recompute()
        Gui.Control.closeDialog();return True


class BlendViewProvider:
    def __init__(self,vobj):
        vobj.Proxy=self;vobj.LineColor=(0.05,0.57,0.68);vobj.LineWidth=3.0
    def getIcon(self):return icon_path("blend.svg")
    def doubleClicked(self,vobj):
        if Gui.Control.activeDialog():return False
        obj=vobj.Object;obj.Document.openTransaction("Edit Blend Curve")
        try:Gui.Control.showDialog(BlendPanel(obj))
        except Exception:obj.Document.abortTransaction();raise
        return True
    def dumps(self):return None
    def loads(self,state):pass


class BlendCommand:
    def GetResources(self):
        return {"Pixmap":icon_path("blend.svg"),"MenuText":"Blend Curve",
                "ToolTip":"Create a smooth 3D curve between two edges"}
    def IsActive(self):
        return App.ActiveDocument is not None and not Gui.Control.activeDialog()
    def Activated(self):
        doc=App.ActiveDocument
        if not doc or Gui.Control.activeDialog():return
        initial=selected_entries(doc)
        doc.openTransaction("Create Blend Curve")
        try:
            obj=create_blend(doc)
            BlendViewProvider(obj.ViewObject)
            panel=BlendPanel(obj)
            edges=[e for e in initial if edge_ref(e[0],e[1])]
            if len(edges)<=2:
                for i,e in enumerate(edges):panel.inputs.prefill(i,[e])
            Gui.Control.showDialog(panel)
        except Exception as exc:
            doc.abortTransaction();App.Console.PrintError("Campsmith Blend Curve: {}\n".format(exc))

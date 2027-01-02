# SPDX-License-Identifier: LGPL-2.1-or-later
"""CAMPSMITH Exact Wrap selection and placement task panel."""
import FreeCAD as App
import FreeCADGui as Gui
from .gui import QtWidgets
from .trim_project_gui import BasePanel,_group,_is_curve,_is_surface,_refs_text,_button
from .input_selection import selected_entries,recompute_preview
from .wrap import create_wrap,target_face,Developable
from .loft import normalize_refs
from . import icon_path,SURFACE_LINE_COLOR


class WrapPanel(BasePanel):
    def __init__(self,obj):
        super().__init__(obj,"Wrap Curve")
        self.curves=[(o,list(names)) for o,names in obj.Curves]
        self.target=(obj.Target[0],list(obj.Target[1])) if obj.Target and obj.Target[0] else None
        self.anchor=(obj.AnchorU,obj.AnchorV) if obj.UseAnchor else None
        box=QtWidgets.QGroupBox("Curves");layout=QtWidgets.QVBoxLayout(box)
        self.curve_list=QtWidgets.QListWidget();self.curve_list.setMaximumHeight(100)
        self.curve_list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection);layout.addWidget(self.curve_list)
        row=QtWidgets.QHBoxLayout();self.curves_button=QtWidgets.QPushButton("Use selected curves");row.addWidget(self.curves_button)
        self.inputs.bind("curves",self.curves_button,self.register_curves,"Select planar sketches or curve edges.")
        _button(row,"Remove",self.remove_curves);_button(row,"Clear",self.clear_curves);layout.addLayout(row);self.layout.addWidget(box)
        box=QtWidgets.QGroupBox("Target surface");layout=QtWidgets.QVBoxLayout(box)
        self.target_label=QtWidgets.QLabel();self.target_label.setWordWrap(True);layout.addWidget(self.target_label)
        row=QtWidgets.QHBoxLayout();self.target_button=QtWidgets.QPushButton("Use selected face");row.addWidget(self.target_button)
        self.inputs.bind("target",self.target_button,self.register_target,"Select one cylindrical or straight-extruded face.",multi=False)
        _button(row,"Clear",self.clear_target);layout.addLayout(row);self.layout.addWidget(box)
        box=QtWidgets.QGroupBox("Placement");layout=QtWidgets.QVBoxLayout(box)
        self.anchor_label=QtWidgets.QLabel();self.anchor_label.setWordWrap(True);layout.addWidget(self.anchor_label)
        row=QtWidgets.QHBoxLayout();self.anchor_button=QtWidgets.QPushButton("Pick anchor on face");row.addWidget(self.anchor_button)
        self.inputs.bind("anchor",self.anchor_button,self.register_anchor,"Click a point on the target face.",multi=False)
        _button(row,"Reset",self.clear_anchor);layout.addLayout(row)
        form=QtWidgets.QFormLayout()
        def amount(label,value,suffix,limit):
            w=QtWidgets.QDoubleSpinBox();w.setDecimals(3);w.setRange(-limit,limit);w.setValue(value);w.setSuffix(suffix)
            form.addRow(label,w);w.valueChanged.connect(self.refresh);return w
        self.x=amount("Horizontal offset",obj.HorizontalOffset.Value," mm",1e6)
        self.y=amount("Vertical offset",obj.VerticalOffset.Value," mm",1e6)
        self.rotation=amount("Rotation",obj.Rotation.Value,"°",360.)
        self.flip=QtWidgets.QCheckBox("Flip horizontally");self.flip.setChecked(obj.Flip);self.flip.toggled.connect(self.refresh);form.addRow(self.flip)
        layout.addLayout(form);self.layout.addWidget(box)
        self.layout.addWidget(self.status)
        hint=QtWidgets.QLabel("Exact Wrap centers the artwork on the face or picked anchor. Offsets use intrinsic arc length and axial height. Supports cylinders and normal straight extrusions.")
        hint.setWordWrap(True);self.layout.addWidget(hint)
        self.refresh();self.observe()

    def register_curves(self,entries):
        refs=[(o,n) for o,n,_ in entries if _is_curve(o,n)]
        if not refs:return False
        updated=_group([(o,n) for o,names in self.curves for n in names]+refs)
        if normalize_refs(updated)==normalize_refs(self.curves):return False
        self.curves=updated;self.refresh();return True

    def remove_curves(self):
        rows={self.curve_list.row(item) for item in self.curve_list.selectedItems()}
        self.curves=[ref for i,ref in enumerate(self.curves) if i not in rows];self.refresh()

    def clear_curves(self):
        self.inputs.cancel("curves");self.curves=[];self.refresh()

    def register_target(self,entries):
        refs=[(o,[n] if n else [""]) for o,n,_ in entries if _is_surface(o,n)]
        if len(refs)!=1:return False
        Developable(target_face(refs[0]))
        self.target=refs[0];self.anchor=None;self.refresh();return True

    def clear_target(self):
        self.inputs.cancel();self.target=None;self.anchor=None;self.refresh()

    def register_anchor(self,entries):
        if not self.target:return False
        o,names=self.target;dev=Developable(target_face(self.target))
        for source,sub,point in entries:
            if source!=o or point is None or (any(names) and sub not in names):continue
            u,v=dev.s.parameter(point)
            if (dev.s.value(u,v)-point).Length>0.01:continue
            self.anchor=dev.anchor((u,v));self.refresh();return True
        self.status.setText("Click an actual point on the selected target face.",error=True)
        return False

    def clear_anchor(self):
        self.inputs.cancel("anchor");self.anchor=None;self.refresh()

    def addSelection(self,docname,objname,subname,point):
        self.inputs.handle(docname,objname,subname,point)

    def refresh(self,*_):
        if self.finished:return
        self.curve_list.clear()
        for o,names in self.curves:self.curve_list.addItem(_refs_text([(o,names)]))
        self.target_label.setText(_refs_text([self.target]) if self.target else "None")
        self.anchor_label.setText("Picked surface point" if self.anchor is not None else "Face center")
        self.anchor_button.setEnabled(self.target is not None)
        self.obj.Curves=normalize_refs(self.curves);self.obj.Target=self.target
        self.obj.HorizontalOffset=self.x.value();self.obj.VerticalOffset=self.y.value()
        self.obj.Rotation=self.rotation.value();self.obj.Flip=self.flip.isChecked()
        self.obj.UseAnchor=self.anchor is not None
        if self.anchor is not None:self.obj.AnchorU,self.obj.AnchorV=self.anchor
        recompute_preview(self,bool(self.curves and self.target),"Select planar curves and one target face.")
        self.valid=self.obj.StatusMessage=="OK" and not self.obj.Shape.isNull()
        self.status.setText("Wrap ready — maximum edge length error {:.6f} mm.".format(self.obj.LengthError.Value) if self.valid else self.obj.StatusMessage,error=not self.valid)
        self.obj.ViewObject.Visibility=self.valid


class WrapView:
    def __init__(self,view):
        view.Proxy=self
        view.LineColor=(0.86,0.14,0.45);view.LineWidth=3.
    def getIcon(self):return icon_path("wrap.svg")
    def doubleClicked(self,view):
        if Gui.Control.activeDialog():return False
        doc=view.Object.Document;doc.openTransaction("Edit Wrap Curve")
        try:Gui.Control.showDialog(WrapPanel(view.Object))
        except Exception:doc.abortTransaction();raise
        return True
    def dumps(self):return None
    def loads(self,state):pass


class WrapCommand:
    def GetResources(self):return {"Pixmap":icon_path("wrap.svg"),"MenuText":"Wrap Curve",
                                  "ToolTip":"Wrap planar artwork onto cylindrical or straight-extruded faces without changing its length"}
    def IsActive(self):return App.ActiveDocument is not None and not Gui.Control.activeDialog()
    def Activated(self):
        doc=App.ActiveDocument
        if not doc or Gui.Control.activeDialog():return
        initial=selected_entries(doc)
        doc.openTransaction("Create Wrap Curve")
        try:
            obj=create_wrap(doc);WrapView(obj.ViewObject);panel=WrapPanel(obj)
            panel.inputs.prefill("curves",[e for e in initial if _is_curve(e[0],e[1])])
            panel.inputs.prefill("target",[e for e in initial if _is_surface(e[0],e[1])])
            Gui.Control.showDialog(panel)
        except Exception as exc:
            doc.abortTransaction();App.Console.PrintError("Campsmith Wrap Curve: "+str(exc)+"\n")

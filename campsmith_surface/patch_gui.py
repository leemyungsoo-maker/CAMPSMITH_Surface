# SPDX-License-Identifier: LGPL-2.1-or-later
"""Task panel for creating and editing a bounded surface patch."""
import FreeCAD as App
import FreeCADGui as Gui
from .task_status import StatusLabel
from .gui import QtWidgets,QtCore,subobject_ref,chain_preference
from .selection_preview import ChainOverlay,flatten_refs
from .input_selection import InputSelection,selected_entries,recompute_preview
from . import icon_path, SURFACE_COLOR, SURFACE_LINE_COLOR
from .loft import normalize_refs
from .patch import PATCH_MODES,PATCH_LABELS,boundary_chain,create_patch


def selected_boundary(doc,exclude=None,chain=True,entries=None):
    refs=[]
    for obj,sub,_ in selected_entries(doc,exclude) if entries is None else entries:
        if not hasattr(obj,"Shape"):continue
        if sub.startswith("Edge"):names=boundary_chain(obj,sub) if chain else [sub]
        elif not sub and not obj.Shape.Faces:names=["Edge"+str(i+1) for i in range(len(obj.Shape.Edges))]
        else:continue
        for n in names:
            if (obj,n) not in refs:refs.append((obj,n))
    return refs


class PatchPanel:
    def __init__(self,obj):
        self.obj,self.doc=obj,obj.Document
        self.finished=False;self.observing=False;self.overlay=ChainOverlay()
        self.inputs=InputSelection(self,lambda _:self.removePreselection())
        self.refs=[(source,n) for source,names in obj.Boundary for n in names if n]
        self.form=QtWidgets.QWidget();self.form.setWindowTitle("Surface Patch")
        layout=QtWidgets.QVBoxLayout(self.form)
        layout.addWidget(QtWidgets.QLabel("Boundary edges (one closed loop)"))
        self.list=QtWidgets.QListWidget();self.list.setMaximumHeight(130)
        self.list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        layout.addWidget(self.list)
        self.chain=QtWidgets.QCheckBox("Chain Selection")
        self.chain.setChecked(True)
        self.chain.toggled.connect(self.removePreselection);layout.addWidget(self.chain)
        row=QtWidgets.QHBoxLayout()
        for title,fn in (("Add selection",self.add_selection),("Remove",self.remove),("Clear",self.clear)):
            button=QtWidgets.QPushButton(title);row.addWidget(button)
            if title=="Add selection":self.inputs.bind("boundary",button,self.register,"Select boundary edges.");self.add_button=button
            else:button.clicked.connect(fn)
        layout.addLayout(row)
        self.mode=QtWidgets.QComboBox();self.mode.addItems(PATCH_LABELS[:2])
        legacy=PATCH_MODES.index(str(obj.Continuity))
        if legacy>=2:
            self.mode.addItem("Legacy G2");self.mode.setCurrentIndex(2);self.mode.model().item(2).setEnabled(False)
        else:self.mode.setCurrentIndex(legacy)
        options=QtWidgets.QFormLayout();options.addRow("Continuity",self.mode);layout.addLayout(options)
        self.join=QtWidgets.QCheckBox("Join to source surface (solid when closed)")
        self.join.setChecked(obj.JoinSource);layout.addWidget(self.join)
        hint=QtWidgets.QLabel("Click Add selection, then a free edge to select its closed boundary. G1 needs an adjacent support face for every edge. Enable Join to close a surface in two steps.")
        hint.setWordWrap(True);layout.addWidget(hint)
        self.status=StatusLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        self.mode.currentIndexChanged.connect(self.refresh);self.join.toggled.connect(self.refresh)
        self.sync();self.refresh()
        try:Gui.Selection.addObserver(self);self.observing=True
        except Exception:pass

    def getStandardButtons(self):
        buttons=QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel
        return int(getattr(buttons,"value",buttons))

    def sync(self):
        self.list.clear()
        for obj,name in self.refs:self.list.addItem((obj.Label if obj else "(missing)")+" / "+name)

    def add_refs(self,refs):
        new=[r for r in refs if r not in self.refs]
        if not new:return False
        self.refs.extend(new);self.sync();self.refresh();return True

    def setPreselection(self,docname,objname,subname,*_):
        if self.inputs.role=="boundary":self.overlay.hover_from(self,docname,objname,subname,boundary_chain)
        else:self.removePreselection()
    def removePreselection(self,*_):self.overlay.hover([])

    def addSelection(self,docname,objname,subname,point):
        self.inputs.handle(docname,objname,subname,point)

    def add_selection(self):self.inputs.request("boundary")

    def register(self,entries):
        return self.add_refs(selected_boundary(self.doc,self.obj,self.chain.isChecked(),entries))

    def remove(self):
        for row in sorted([self.list.row(item) for item in self.list.selectedItems()],reverse=True):
            self.refs.pop(row)
        self.sync();self.refresh()

    def clear(self):
        self.inputs.cancel();self.refs=[];self.sync();self.refresh()

    def refresh(self,*_):
        self.overlay.selected(self.refs)
        if self.mode.currentIndex()>=2:
            self.valid=False;self.status.setText("Legacy G2 is temporarily disabled. Choose G0/G1 to edit, or Cancel to preserve the saved setting.",error=True);return
        grouped=[]
        for obj,name in self.refs:
            existing=next((r for r in grouped if r[0]==obj),None)
            if existing:existing[1].append(name)
            else:grouped.append((obj,[name]))
        self.obj.Boundary=normalize_refs(grouped)
        self.obj.Continuity=PATCH_MODES[self.mode.currentIndex()];self.obj.JoinSource=self.join.isChecked()
        recompute_preview(self,bool(self.refs),"Select a closed boundary.")
        self.valid=self.obj.StatusMessage=="OK" and not self.obj.Shape.isNull()
        if self.valid:
            category="Solid" if self.obj.Shape.Solids else "Joined shell" if self.join.isChecked() else "Patch face"
            self.status.setText(category+" ready — "+str(len(self.obj.Shape.Faces))+" face(s).")
        else:self.status.setText(self.obj.StatusMessage or "Select a closed boundary.",error=True)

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
        self.finished=True;self.cleanup()
        if self.join.isChecked():
            for obj,_ in self.refs:
                obj.ViewObject.Visibility=False
        self.doc.commitTransaction();Gui.Control.closeDialog();return True

    def reject(self):
        if not self.finished:
            self.finished=True;self.cleanup();self.doc.abortTransaction();self.doc.recompute()
        Gui.Control.closeDialog();return True


class PatchViewProvider:
    def __init__(self,vobj):
        vobj.Proxy=self;vobj.ShapeColor=SURFACE_COLOR;vobj.LineColor=SURFACE_LINE_COLOR
    def getIcon(self):return icon_path("patch.svg")
    def doubleClicked(self,vobj):
        if Gui.Control.activeDialog():return False
        obj=vobj.Object;obj.Document.openTransaction("Edit Surface Patch")
        try:Gui.Control.showDialog(PatchPanel(obj))
        except Exception:obj.Document.abortTransaction();raise
        return True
    def dumps(self):return None
    def loads(self,state):pass


class PatchCommand:
    def GetResources(self):
        return {"Pixmap":icon_path("patch.svg"),"MenuText":"Patch","ToolTip":"Fill a closed boundary with G0/G1 continuity; optionally join the source surface"}
    def IsActive(self):
        return App.ActiveDocument is not None and not Gui.Control.activeDialog()
    def Activated(self):
        doc=App.ActiveDocument
        if not doc or Gui.Control.activeDialog():return
        initial=selected_entries(doc)
        doc.openTransaction("Create Surface Patch")
        try:
            obj=create_patch(doc);PatchViewProvider(obj.ViewObject)
            panel=PatchPanel(obj)
            panel.inputs.prefill("boundary",initial)
            Gui.Control.showDialog(panel)
        except Exception as exc:
            doc.abortTransaction();App.Console.PrintError("Campsmith Surface Patch: "+str(exc)+"\n")

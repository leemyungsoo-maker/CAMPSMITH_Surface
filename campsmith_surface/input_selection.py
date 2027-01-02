# SPDX-License-Identifier: LGPL-2.1-or-later
"""Explicit, one-shot input picking shared by CAMPSMITH task panels.

A button registers currently selected compatible geometry or arms its role.
New commands may register the selection captured before activation,
without arming any role. Only an explicitly armed role receives subsequent
viewport/tree clicks; Ctrl keeps multi-input roles armed. No global selection preferences or selection gates are modified.
"""
import FreeCADGui as Gui


def open_feature_editor(obj, transaction, panel_factory):
    """Edit saved inputs without carrying a tree selection into the view.

    This is deliberately separate from new-command activation: startup
    preselection must still be captured for new features. The panel reads
    persistent feature properties, so clearing the GUI selection here
    cannot remove its input references or its own preview overlays.
    """
    if Gui.Control.activeDialog():return False
    Gui.Selection.clearSelection()
    obj.Document.openTransaction(transaction)
    try:Gui.Control.showDialog(panel_factory())
    except Exception:
        obj.Document.abortTransaction()
        raise
    # Dialog setup may change visibility/recompute the preview. Clear only
    # FreeCAD's actual selection, not the panel's registered input state.
    Gui.Selection.clearSelection()
    return True


def selected_entries(doc, exclude=None):
    from .gui import subobject_ref
    out=[]
    for sel in Gui.Selection.getSelectionEx():
        if not sel.Object or sel.Object.Document!=doc:continue
        points=list(getattr(sel,"PickedPoints",[]))
        for i,name in enumerate(list(sel.SubElementNames) or [""]):
            o,n=subobject_ref(sel.Object,name)
            if not usable(o,doc,exclude):continue
            if not any(o==a and n==b for a,b,_ in out):
                out.append((o,n,points[i] if name and i<len(points) else None))
    return out


def usable(obj,doc,exclude):
    return bool(obj and obj.Document==doc and obj!=exclude and
                (exclude is None or exclude not in getattr(obj,"OutListRecursive",[])))


def pairs(entries):
    return [(o,n) for o,n,_ in entries]


class InputSelection:
    def __init__(self,panel,on_change=None,refresh_on_finish=True):
        self.panel=panel
        self.role=None
        self.roles={}
        self.pending=[]
        self.busy=False
        self.on_change=on_change
        self.refresh_on_finish=refresh_on_finish
        self.preview_selectable=None

    def bind(self,role,button,handler,prompt,multi=True,batch=False):
        self.roles[role]=(button,button.text(),handler,prompt,multi,batch)
        button.setCheckable(True)
        button.clicked.connect(lambda _=False,r=role:self.request(r))
        return button

    def set_role(self,role):
        changed=role!=self.role
        if changed:self.pending=[]
        self.role=role
        for key,(button,label,*_) in self.roles.items():
            button.blockSignals(True)
            button.setChecked(key==role)
            button.setText("Selecting..." if key==role else label)
            button.blockSignals(False)
        if changed:
            # Preview geometry often overlaps its sources. Keep it out of
            # input picking, but restore its original pickability while
            # idle (Trim regions and Projected Curve Keep Point need it).
            try:
                view=getattr(getattr(self.panel,"obj",None),"ViewObject",None)
                if view is not None and hasattr(view,"Selectable"):
                    if role is not None and self.preview_selectable is None:
                        self.preview_selectable=bool(view.Selectable);view.Selectable=False
                    elif role is None and self.preview_selectable is not None:
                        view.Selectable=self.preview_selectable;self.preview_selectable=None
            except Exception:pass
            if self.on_change:self.on_change(role)

    def cancel(self,role=None):
        if role is None or self.role==role:self.set_role(None)

    def prompt(self):
        if self.role is None:return
        _,_,_,prompt,multi,_=self.roles[self.role]
        self.panel.status.setText(prompt+(" Ctrl-click to continue; click the button again to finish." if multi else ""))

    def _apply(self,role,entries):
        if not entries:return False
        self.busy=True
        try:
            return bool(self.roles[role][2](entries))
        except Exception as exc:
            self.panel.status.setText(str(exc),error=True)
            return False
        finally:self.busy=False

    def prefill(self,role,entries):
        """Register startup inputs through the normal handler, always idle.

        The command captures entries before creating its feature. Editing an
        existing feature does not call this method. Empty input never arms.
        """
        if self.busy or self.panel.finished or self.role is not None:return False
        return self._apply(role,entries)

    def request(self,role):
        if self.busy or self.panel.finished:return
        if self.role==role:
            self.cancel()
            if self.refresh_on_finish:self.panel.refresh()
            return
        self.cancel()
        status=self.panel.status
        revision=status.revision
        if self._apply(role,selected_entries(self.panel.doc,getattr(self.panel,"obj",None))):
            return
        error=status.text() if status.revision!=revision and status.is_error else None
        self.set_role(role)
        if error is not None:status.setText(error,error=True)
        else:self.prompt()

    def ctrl_held(self):
        from .gui import QtWidgets,QtCore
        return bool(QtWidgets.QApplication.keyboardModifiers() & QtCore.Qt.ControlModifier)

    def handle(self,docname,objname,subname,point):
        if self.role is None:return False
        if self.busy or self.panel.finished or docname!=self.panel.doc.Name:return True
        from .gui import subobject_ref
        source=self.panel.doc.getObject(objname)
        if source is None:return True
        obj,sub=subobject_ref(source,subname)
        if not usable(obj,self.panel.doc,getattr(self.panel,"obj",None)):return True
        role=self.role
        _,_,_,_,multi,batch=self.roles[role]
        entry=(obj,sub,point)
        # Replacement groups (e.g. one rail with several edges) receive
        # only entries collected in this armed session, never stale picks
        # from a previously active button.
        if batch:
            if not any(obj==a and sub==b for a,b,_ in self.pending):
                self.pending.append(entry)
            entries=list(self.pending)
        else:entries=[entry]
        if self._apply(role,entries):
            if not (multi and self.ctrl_held()):
                self.cancel()
            else:self.prompt()
        return True

def recompute_preview(panel,ready,message):
    """Do not send an intentionally incomplete input set to the solver."""
    if ready:
        panel.doc.recompute()
    else:
        import Part
        panel.obj.Shape=Part.Shape()
        panel.obj.StatusMessage=message

# SPDX-License-Identifier: LGPL-2.1-or-later
"""Inspect geometry repeatedly; make an independent copy only on request."""
from contextlib import contextmanager
import FreeCAD as App
import FreeCADGui as Gui

from .task_status import StatusLabel
from . import icon_path, SURFACE_COLOR, SURFACE_LINE_COLOR
from .gui import QtCore, QtWidgets
from .geometry_check import check_source, create_checked_copy
from .input_selection import InputSelection, selected_entries


def _sources(entries):
    return list(dict.fromkeys(o for o,_,_ in entries if hasattr(o,"Shape") and o.Shape.Faces))


def selected_source(doc):
    sources=_sources(selected_entries(doc))
    if len(sources)!=1:
        raise ValueError("Select one solid or surface object.")
    return sources[0]


@contextmanager
def checking_cursor():
    wait_cursor = getattr(QtCore.Qt, "WaitCursor", None)
    if wait_cursor is None:
        wait_cursor = QtCore.Qt.CursorShape.WaitCursor
    QtWidgets.QApplication.setOverrideCursor(wait_cursor)
    try:
        exclude_input = getattr(QtCore.QEventLoop, "ExcludeUserInputEvents", None)
        if exclude_input is None:
            exclude_input = QtCore.QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
        QtWidgets.QApplication.processEvents(exclude_input)
        yield
    finally:
        QtWidgets.QApplication.restoreOverrideCursor()


class CheckSourcePanel:
    """Source selection, repeatable inspection and explicit copy action."""
    def __init__(self,doc,command):
        self.doc,self.command=doc,command
        self.source=None;self.report=None;self.failed=False;self.finished=False;self.observing=False;self.busy=False
        self.form=QtWidgets.QWidget();self.form.setWindowTitle("Geometry Check & Copy")
        layout=QtWidgets.QVBoxLayout(self.form)
        source_box=QtWidgets.QGroupBox("Source");source_layout=QtWidgets.QVBoxLayout(source_box)
        self.label=QtWidgets.QLabel("None");self.label.setWordWrap(True);source_layout.addWidget(self.label)
        row=QtWidgets.QHBoxLayout()
        self.button=QtWidgets.QPushButton("Use selected object");row.addWidget(self.button)
        self.clear_button=QtWidgets.QPushButton("Clear");row.addWidget(self.clear_button)
        source_layout.addLayout(row);layout.addWidget(source_box)
        result_box=QtWidgets.QGroupBox("Geometry check");result_layout=QtWidgets.QVBoxLayout(result_box)
        self.result=QtWidgets.QPlainTextEdit();self.result.setReadOnly(True)
        self.result.setMinimumHeight(160);result_layout.addWidget(self.result);layout.addWidget(result_box)
        self.hide=QtWidgets.QCheckBox("Hide source after copy");self.hide.setChecked(True);layout.addWidget(self.hide)
        row=QtWidgets.QHBoxLayout()
        self.check_button=QtWidgets.QPushButton("Check");self.copy_button=QtWidgets.QPushButton("Copy")
        row.addWidget(self.check_button);row.addWidget(self.copy_button);layout.addLayout(row)
        self.status=StatusLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        self.inputs=InputSelection(self)
        self.inputs.bind("source",self.button,self.register,"Select one solid or surface object.",multi=False)
        self.clear_button.clicked.connect(self.clear)
        self.check_button.clicked.connect(self.check)
        self.copy_button.clicked.connect(self.copy)
        self.refresh()
        try:Gui.Selection.addObserver(self);self.observing=True
        except Exception:pass

    def register(self,entries):
        sources=_sources(entries)
        if len(sources)!=1:return False
        self.set_source(sources[0]);return True

    def set_source(self,source):
        self.source=source;self.report=None;self.failed=False
        self.label.setText(source.Label)
        self.result.clear()
        self.check()

    def clear(self):
        self.inputs.cancel()
        self.source=None;self.report=None;self.failed=False
        self.label.setText("None");self.result.clear();self.refresh()

    def refresh(self):
        self.check_button.setEnabled(self.source is not None and not self.busy)
        self.copy_button.setEnabled(bool(self.report and self.report.can_copy and not self.busy))
        self.clear_button.setEnabled(self.source is not None and not self.busy)
        if self.failed:
            self.status.setText("Check or copy failed — see Geometry check above.",error=True)
        else:
            self.status.setText("Select one solid or surface object." if self.source is None else
                                "Check again or click Copy to create an independent object." if self.report else
                                "Click Check to inspect the source.",error=self.source is None)

    def _start(self,status):
        if self.busy or self.finished or self.source is None:return False
        self.inputs.cancel()
        self.busy=True;self.failed=False
        for button in (self.button,self.clear_button,self.check_button,self.copy_button):button.setEnabled(False)
        self.status.setText(status)
        return True

    def _end(self):
        self.busy=False;self.button.setEnabled(True);self.refresh()

    def _failure(self,exc):
        self.report=None;self.failed=True;self.result.setPlainText(str(exc))
        App.Console.PrintError("Geometry Check & Copy: "+str(exc)+"\n")

    def check(self,*_):
        if not self._start("Checking geometry (BRep + BOPCheck)..."):return False
        try:
            with checking_cursor():
                _,self.report=check_source(self.doc,self.source)
            self.result.setPlainText(self.source.Label+"\n"+self.report.summary())
            App.Console.PrintMessage("Geometry Check & Copy: "+self.result.toPlainText()+"\n")
        except Exception as exc:self._failure(exc)
        finally:self._end()
        return self.report is not None

    def copy(self,*_):
        if not self.report or not self._start("Checking and copying geometry..."):return False
        obj=None
        try:
            with checking_cursor():
                self.doc.openTransaction("Geometry Check & Copy")
                try:
                    # Check the current source, not an old report or cached BRep.
                    obj,self.report=create_checked_copy(self.doc,self.source)
                    view=self.source.ViewObject
                    obj.ViewObject.ShapeColor=getattr(view,"ShapeColor",SURFACE_COLOR)
                    obj.ViewObject.LineColor=getattr(view,"LineColor",SURFACE_LINE_COLOR)
                    if view and hasattr(view,"Transparency"):
                        obj.ViewObject.Transparency=view.Transparency
                    obj.ViewObject.Visibility=True
                    if view and self.hide.isChecked():view.Visibility=False
                    self.doc.commitTransaction()
                except Exception:
                    self.doc.abortTransaction();raise
            self.result.setPlainText(self.source.Label+"\n"+self.report.summary())
        except Exception as exc:self._failure(exc);obj=None
        finally:self._end()
        if obj is not None:
            # Selection is a convenience, not part of the committed copy.
            try:Gui.Selection.clearSelection();Gui.Selection.addSelection(obj)
            except Exception:pass
            self.status.setText("Independent copy created: "+obj.Label+". Source retained.")
            App.Console.PrintMessage("Geometry Check & Copy: Independent copy created: "+obj.Label+"\n")
        return obj is not None

    def addSelection(self,docname,objname,subname,point):
        if not self.busy:self.inputs.handle(docname,objname,subname,point)

    def getStandardButtons(self):
        button=QtWidgets.QDialogButtonBox.Close
        return int(getattr(button,"value",button))

    def cleanup(self):
        self.finished=True;self.inputs.cancel()
        if self.observing:
            try:Gui.Selection.removeObserver(self)
            except Exception:pass
            self.observing=False

    def accept(self):
        self.cleanup();Gui.Control.closeDialog();return True

    def reject(self):
        return self.accept()


class GeometryCheckCommand:
    def GetResources(self):
        return {"Pixmap":icon_path("geometry_check.svg"),"MenuText":"Geometry Check && Copy",
                "ToolTip":"Check surface or solid geometry; optionally create an independent valid geometry copy"}

    def IsActive(self):
        return App.ActiveDocument is not None and not Gui.Control.activeDialog()

    def Activated(self):
        doc=App.ActiveDocument
        if not doc or Gui.Control.activeDialog():return
        try:source=selected_source(doc)
        except ValueError:source=None
        panel=CheckSourcePanel(doc,self)
        Gui.Control.showDialog(panel)
        if source is not None:panel.set_source(source)

# SPDX-License-Identifier: LGPL-2.1-or-later
"""Manual smoke test: run in FreeCAD Python with Qt offscreen and pivy installed."""
import sys,types
import FreeCAD as A,Part
from pivy import coin
root=coin.SoSeparator()
class Selection:
    def addObserver(self,o):pass
    def removeObserver(self,o):pass
    def getSelectionEx(self):return []
gui=types.ModuleType("FreeCADGui");gui.Selection=Selection()
gui.activeDocument=lambda: types.SimpleNamespace(activeView=lambda:types.SimpleNamespace(getSceneGraph=lambda:root))
gui.Control=types.SimpleNamespace(closeDialog=lambda:None)
sys.modules["FreeCADGui"]=gui
from campsmith_surface.gui import QtWidgets
app=QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from campsmith_surface.boundary import create_boundary
from campsmith_surface.boundary_gui import BoundaryPanel
from campsmith_surface.patch import create_patch
from campsmith_surface.patch_gui import PatchPanel
from campsmith_surface.sweep_revolve import create_sweep,create_revolve
from campsmith_surface.sweep_revolve_gui import SurfaceMotionPanel
from campsmith_surface.selection_preview import ChainOverlay
V=A.Vector;doc=A.newDocument("GuiSmoke")
def feat(n,s):
 o=doc.addObject("Part::Feature",n);o.Shape=s;return o
circle=feat("Circle",Part.makeCircle(5));path=feat("Path",Part.makeLine(V(),V(0,0,10)))
rect=feat("Rect",Part.makePolygon([V(),V(6,0,0),V(6,6,0),V(0,6,0),V()]))
b=create_boundary(doc,[(rect,["Edge1","Edge2","Edge3","Edge4"])],[]);doc.recompute()
panel=BoundaryPanel(b);assert panel.curve_table.rowCount()==4;assert panel.curve_table.cellWidget(0,1).count()==2
assert panel.labels.root.getNumChildren()==5,panel.labels.root.getNumChildren()
assert panel.overlay.s.getNumChildren()==4,panel.overlay.s.getNumChildren()
panel.chain.setChecked(True);panel.setPreselection(doc.Name,rect.Name,"Edge1")
assert panel.overlay.h.getNumChildren()==4,panel.overlay.h.getNumChildren()
panel.removePreselection();assert panel.overlay.h.getNumChildren()==0
panel.curve_table.selectRow(2);assert panel.curve_table.selectedIndexes()
panel.cleanup();assert root.getNumChildren()==0
params=A.ParamGet("User parameter:BaseApp/Preferences/Mod/CampsmithSurface")
original=params.GetBool("ChainSelection",True)
try:
 params.SetBool("ChainSelection",False)
 patch=create_patch(doc)
 p=PatchPanel(patch);assert p.chain.isChecked()
 p.addSelection(doc.Name,rect.Name,"Edge1",V())
 assert len(p.refs)==4 and p.valid
 assert p.overlay.s.getNumChildren()==4
 p.cleanup()
finally:params.SetBool("ChainSelection",original)
assert root.getNumChildren()==0
s=create_sweep(doc,[(circle,[])],[(path,[])]);p=SurfaceMotionPanel(s,"Sweep");assert p.valid;p.cleanup()
line=feat("Line",Part.makeLine(V(5,0,0),V(5,0,10)));r=create_revolve(doc,[(line,[])]);p=SurfaceMotionPanel(r,"Revolve");assert p.valid;p.cleanup()
print("UI smoke passed, scene nodes cleaned up")
from campsmith_surface.offset_thickness import create_wall
from campsmith_surface.offset_thickness_gui import WallPanel
plate=feat("Plate",Part.makePlane(10,5))
w=create_wall(doc,"Thickness",(plate,["Face1"]))
p=WallPanel(w,"Thickness");p.refresh();assert p.valid,p.status.text()
p.direction.setCurrentText("Symmetric");assert p.dirty and not p.valid;p.refresh();assert p.valid
assert abs(w.Shape.Volume-100)<1e-6
o=create_wall(doc,"Offset",(plate,["Face1"]))
p=WallPanel(o,"Offset");p.refresh();assert p.valid,p.status.text()
p.reverse.setChecked(True);p.refresh();assert p.valid and abs(o.Shape.BoundBox.ZMin+1)<1e-6,(p.status.text(),o.Reversed,o.Distance.Value,o.Shape.BoundBox)
print("Thickness and Offset Surface task panel smoke passed")

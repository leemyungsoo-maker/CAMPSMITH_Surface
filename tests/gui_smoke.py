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
from campsmith_surface.boundary_gui import BoundaryPanel,_group,_flat,internal_chain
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
panel=BoundaryPanel(b);assert panel.curve_table.rowCount()==4;assert panel.curve_table.cellWidget(0,1).text()=="G0"
assert panel.labels.root.getNumChildren()==5,panel.labels.root.getNumChildren()
assert panel.curve_table.height()==panel.edge_table.height()
assert [panel.curve_table.verticalHeaderItem(i).text() for i in range(4)]==["1","2","3","4"]
def markers(p):
 return [str(p.labels.root.getChild(i).getChild(p.labels.root.getChild(i).getNumChildren()-1).string[0]) for i in range(1,p.labels.root.getNumChildren())]
assert markers(panel)==["1","2","3","4"],markers(panel)
assert panel.overlay.s.getNumChildren()==4,panel.overlay.s.getNumChildren()
panel.chain.setChecked(True);panel.add_button.click();panel.setPreselection(doc.Name,rect.Name,"Edge1")
assert panel.overlay.h.getNumChildren()==4,panel.overlay.h.getNumChildren()
panel.removePreselection();assert panel.overlay.h.getNumChildren()==0
panel.add_button.click()
panel.curve_table.selectRow(2);assert panel.curve_table.selectedIndexes()
btn=panel.curve_table.cellWidget(0,1);original_refresh=panel.refresh;observed=[]
def mock_refresh():
 if panel.curves[0] in panel.curve_tangents:
  observed.append(btn.text());panel.valid=False;panel.status.setText("simulated solver failure")
 else:original_refresh()
panel.refresh=mock_refresh
btn.click()
assert observed==["Calc..."] and btn.text()=="G0" and panel.valid
# A successful toggle displays Calc... until the solve returns, then
# exposes the new state; clicking again returns to G0.
def successful_refresh():
 assert btn.text()=="Calc..."
 panel.valid=True
panel.refresh=successful_refresh
btn.click();assert btn.text()=="G1"
btn.click();assert btn.text()=="G0"
panel.refresh=original_refresh;panel.refresh()
panel.cleanup();assert root.getNumChildren()==0
# Mixed boundary: interleaved picks of duplicate Edge1 names from different
# objects must keep unique compact numbers and survive save/reload.
import tempfile,os
mixed_doc=A.newDocument("BoundaryNumbering")
def mixed_feat(n,s):
 o=mixed_doc.addObject("Part::Feature",n);o.Shape=s;return o
a,bp,c,d=V(),V(6,0,0),V(6,6,0),V(0,6,0)
ac=mixed_feat("TwoCurves",Part.Compound([Part.makeLine(a,bp),Part.makeLine(c,d)]))
bc=mixed_feat("OtherCurve",Part.makeLine(bp,c))
edge=mixed_feat("SupportFace",Part.Face(Part.makePolygon([d,a,V(-2,0,0),V(-2,6,0),d])))
refs=[(ac,"Edge1"),(bc,"Edge1"),(ac,"Edge2")]
mixed=create_boundary(mixed_doc,_group(refs),[(edge,["Edge1"])])
mixed_doc.recompute()
p=BoundaryPanel(mixed)
assert p.valid,p.status.text()
assert p.curves==refs
assert [p.curve_table.verticalHeaderItem(i).text() for i in range(3)]==["1","2","3"]
assert p.edge_table.verticalHeaderItem(0).text()=="4"
assert markers(p)==["1","2","3","4"],markers(p)
p.curve_table.selectRow(1)
assert markers(p)==["1","2","3","4"]
p.remove()
assert p.edge_table.verticalHeaderItem(0).text()=="3" and markers(p)==["1","2","3"]
p.curves=refs[:];p.sync();p.refresh();assert p.valid
p.cleanup()
with tempfile.TemporaryDirectory() as tmp:
 file=os.path.join(tmp,"numbering.FCStd")
 mixed_doc.saveAs(file);A.closeDocument(mixed_doc.Name)
 mixed_doc=A.openDocument(file)
 mixed=mixed_doc.getObject("CampsmithBoundary")
 p=BoundaryPanel(mixed)
 assert [(o.Name,n) for o,n in p.curves]==[("TwoCurves","Edge1"),("OtherCurve","Edge1"),("TwoCurves","Edge2")]
 assert p.valid and markers(p)==["1","2","3","4"]
 p.cleanup();A.closeDocument(mixed_doc.Name)
assert root.getNumChildren()==0
# Internal chain picking is independent of boundary chain picking. A
# single click adds three tangent-connected arcs and excludes a disconnected
# edge of the same source. Crossings between different guides are not chains.
from test_cross_and_guided_region import three_arc_chain
rim=feat("SpoonRim",Part.Ellipse(V(),18,13).toShape())
guide=feat("SpoonGuide",Part.Compound(three_arc_chain(18,10,V(1,0,0))+[Part.makeLine(V(50,0,0),V(51,0,0))]))
other=feat("CrossGuide",Part.Compound(three_arc_chain(13,10,V(0,1,0))))
branched=feat("Branch",Part.Compound([Part.makeLine(V(0,0,0),V(1,0,0)),Part.makeLine(V(1,0,0),V(2,0,0)),Part.makeLine(V(1,0,0),V(1,1,0))]))
assert internal_chain(branched,"Edge1")==["Edge1"]
spoon=create_boundary(doc,[(rim,["Edge1"])],[]);doc.recompute()
p=BoundaryPanel(spoon);assert p.valid
assert not p.chain.isChecked() and not p.internal_chain.isChecked()
p.chain.setChecked(True);p.internal_chain.setChecked(True)
assert p.internal_chain.isChecked() and p.chain.isChecked()
p.internal_button.click()
p.setPreselection(doc.Name,guide.Name,"Edge2")
assert p.overlay.h.getNumChildren()==3
p.addSelection(doc.Name,guide.Name,"Edge2",V())
assert p.internal==[(guide,"Edge1"),(guide,"Edge2"),(guide,"Edge3")]
assert p.internal_list.count()==3 and p.overlay.s.getNumChildren()==4
p.addSelection(doc.Name,guide.Name,"Edge1",V());assert len(p.internal)==3
assert p.inputs.role is None
p.internal_button.click()
p.setPreselection(doc.Name,rim.Name,"Edge1");assert p.overlay.h.getNumChildren()==0
p.addSelection(doc.Name,rim.Name,"Edge1",V());assert p.curves==[(rim,"Edge1")]
p.addSelection(doc.Name,other.Name,"Edge2",V())
assert len(p.internal)==6 and p.valid,p.status.text()
assert p.inputs.role is None
assert p.overlay.s.getNumChildren()==7
p.chain.setChecked(True);assert p.internal_chain.isChecked()
p.chain.setChecked(False);p.internal_chain.setChecked(False);p.clear_internal()
assert not p.internal and p.overlay.s.getNumChildren()==1
# Manual Add selection remains single-edge when its chain is off.
gui.Selection.getSelectionEx=lambda:[types.SimpleNamespace(Object=guide,SubElementNames=["Edge2"])]
p.add_internal();assert p.internal==[(guide,"Edge2")]
p.clear_internal();p.internal_chain.setChecked(True)
p.add_internal();assert p.internal==[(guide,"Edge1"),(guide,"Edge2"),(guide,"Edge3")]
gui.Selection.getSelectionEx=lambda:[]
p.cleanup();assert root.getNumChildren()==0
params=A.ParamGet("User parameter:BaseApp/Preferences/Mod/CampsmithSurface")
original=params.GetBool("ChainSelection",True)
try:
 params.SetBool("ChainSelection",False)
 patch=create_patch(doc)
 p=PatchPanel(patch);assert p.chain.isChecked()
 p.addSelection(doc.Name,rect.Name,"Edge1",V());assert not p.refs
 p.add_button.click();p.addSelection(doc.Name,rect.Name,"Edge1",V())
 assert len(p.refs)==4 and p.valid
 assert p.overlay.s.getNumChildren()==4
 p.cleanup()
finally:params.SetBool("ChainSelection",original)
assert root.getNumChildren()==0
s=create_sweep(doc,[(circle,[])],[(path,[])]);p=SurfaceMotionPanel(s,"Sweep");assert p.valid
mid=feat("SweepMid",Part.makeCircle(7,V(0,0,5)))
end=feat("SweepEnd",Part.makeCircle(3,V(0,0,10)))
gui.Selection.getSelectionEx=lambda:[types.SimpleNamespace(Object=mid,SubElementNames=["Edge1"])]
p.pick("Profile");assert p.valid and len(p.refs["Profile"])==2,p.status.text()
gui.Selection.getSelectionEx=lambda:[types.SimpleNamespace(Object=end,SubElementNames=["Edge1"])]
p.pick("Profile");assert p.valid and len(p.refs["Profile"])==3,p.status.text()
assert "3 profile(s)" in p.status.text()
p.lists["Profile"].setCurrentRow(1);p.remove_profiles()
assert p.valid and len(p.refs["Profile"])==2
gui.Selection.getSelectionEx=lambda:[]
p.cleanup();assert root.getNumChildren()==0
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
# Rail selection targets are independent of the section list. Rail 1 and 2
# may refer to different edges of a single source object.
from campsmith_surface.loft import create_loft
from campsmith_surface.gui import LoftPanel
from test_rail_loft import groove_curves
p0,p1,r0,r1=groove_curves()
p0=feat("GuideSectionA",p0);p1=feat("GuideSectionB",p1)
rail_source=feat("BothRailEdges",Part.Compound([r0,r1]))
l=create_loft(doc,[(p0,["Edge1"]),(p1,["Edge1"])])
p=LoftPanel(l)
assert p.valid,p.status.text()
p.chain.setChecked(True)
p.rail_buttons[0].click()
p.setPreselection(doc.Name,rail_source.Name,"Edge1")
assert p.rail_overlay.h.getNumChildren()==1
p.addSelection(doc.Name,rail_source.Name,"Edge1",V())
assert p.rails[0]==[(rail_source,["Edge1"])] and not p.valid
assert len(p.refs)==2
p.rail_buttons[1].click()
p.addSelection(doc.Name,rail_source.Name,"Edge2",V())
assert p.valid,p.status.text()
assert p.rail_overlay.s.getNumChildren()==2
assert p.rail_labels.root.getNumChildren()==3
assert markers(types.SimpleNamespace(labels=p.rail_labels))==["R1","R2"]
p.start_controls.condition.setCurrentText("Direction")
assert not p.valid
p.start_controls.condition.setCurrentText("Free")
assert p.valid
p.clear_rails()
assert p.valid and p.rail_overlay.s.getNumChildren()==0
p.chain.setChecked(False)
gui.Selection.getSelectionEx=lambda:[types.SimpleNamespace(Object=rail_source,SubElementNames=["Edge2"])]
p.add_rail(1)
assert p.rails[1]==[(rail_source,["Edge2"])]
gui.Selection.getSelectionEx=lambda:[types.SimpleNamespace(Object=rail_source,SubElementNames=["Edge1"])]
p.add_rail(0)
assert p.valid,p.status.text()
gui.Selection.getSelectionEx=lambda:[]
p.cleanup()
assert root.getNumChildren()==0,root.getNumChildren()
print("Two-rail Loft UI smoke passed")
# Trim chooses regions, rather than accepting an arbitrary boolean side.
from campsmith_surface.trim_project import create_trim,create_projection
from campsmith_surface.trim_project_gui import TrimPanel,ProjectionPanel
tf=feat("TrimPlate",Part.makePlane(10,10))
tr=create_trim(doc,tf);tr.ToolType="YZ";tr.Offset=4
p=TrimPanel(tr)
assert p.source_box.title()=="Surface to trim" and p.trim_box.title()=="Trimming plane"
assert len(p.parts)==2 and not p.valid,p.status.text()
assert abs(tr.Shape.Area-100)<1e-6 and len(tr.Shape.Faces)==2
p.pick_region_point(V(1,5,0));assert p.valid and len(tr.KeepPoints)==1
assert abs(tr.Shape.Area-40)<1e-6 and len(tr.Shape.Faces)==1
# Other region is no longer in the visible preview, but remains in the list.
from campsmith_surface.gui import QtCore
assert p.region_list.count()==2
other=next(i for i in range(p.region_list.count()) if i not in p.kept)
p.region_list.item(other).setCheckState(QtCore.Qt.Checked)
assert len(tr.KeepPoints)==2 and abs(tr.Shape.Area-100)<1e-6
p.pick_region_point(V(1,5,0));assert len(tr.KeepPoints)==1
assert abs(tr.Shape.Area-60)<1e-6 and len(tr.Shape.Faces)==1
p.clear_keep();assert not p.valid and abs(tr.Shape.Area-100)<1e-6
p.region_list.item(0).setCheckState(QtCore.Qt.Checked)
assert p.valid,p.status.text()
assert len(tr.Shape.Faces)==1
tr.touch();doc.recompute();assert tr.StatusMessage=="OK",tr.StatusMessage
p.cleanup();assert root.getNumChildren()==0
f=feat("ProjectionCylinder",Part.makeCylinder(5,20).Faces[0])
c=feat("ProjectionLine",Part.makeLine(V(0,-3,5),V(0,3,15)))
pr=create_projection(doc,[(c,[])],[(f,[])]);pr.Direction="X"
p=ProjectionPanel(pr);assert p.valid,p.status.text()
p.both.setChecked(True);assert p.valid and len(pr.Shape.Wires)==2
p.addSelection(doc.Name,pr.Name,"Edge1",V(-5,0,10));assert p.valid and len(pr.Shape.Wires)==1
p.clear_keep();assert len(pr.Shape.Wires)==2
p.setPreselection(doc.Name,c.Name,"Edge1")
assert p.overlay.h.getNumChildren()==0
p.curves_button.click();assert p.pick_role=="curves"
p.setPreselection(doc.Name,c.Name,"Edge1")
assert p.overlay.h.getNumChildren()==1
p.curves_button.click();assert p.pick_role is None
p.cleanup();assert root.getNumChildren()==0
# New dialogs are idle, target-first works, Ctrl keeps the pick active,
# preselection registers immediately and repeated picks append.
q=create_projection(doc);q.Direction="Z"
plate=feat("ProjectionPlate",Part.makePlane(20,20,V(0,0,10)))
c1=feat("FirstLine",Part.makeLine(V(1,1,0),V(5,1,0)))
c2=feat("SecondLine",Part.makeLine(V(1,4,0),V(5,4,0)))
c3=feat("ThirdLine",Part.makeLine(V(1,7,0),V(5,7,0)))
p=ProjectionPanel(q)
assert p.curves_box.title()=="Curves" and p.targets_box.title()=="Faces / bodies"
assert p.pick_role is None and not p.curves_button.isChecked() and not p.targets_button.isChecked()
p.addSelection(doc.Name,c1.Name,"Edge1",V());p.addSelection(doc.Name,plate.Name,"Face1",V())
assert not q.Curves and not q.Targets
p.targets_button.click()
assert p.pick_role=="targets" and p.targets_button.text()=="Selecting..."
p.addSelection(doc.Name,plate.Name,"Face1",V())
assert p.pick_role is None and q.Targets[0][0]==plate and p.targets_button.text()=="Use selected faces"
p.addSelection(doc.Name,c1.Name,"Edge1",V());assert not q.Curves
p.curves_button.click();p.inputs.ctrl_held=lambda:True
p.addSelection(doc.Name,c1.Name,"Edge1",V())
assert p.pick_role=="curves" and len(q.Curves)==1 and p.valid,p.status.text()
p.inputs.ctrl_held=lambda:False
p.addSelection(doc.Name,c2.Name,"Edge1",V())
assert p.pick_role is None and len(q.Curves)==2 and len(q.Shape.Wires)==2
assert p.curves_button.text()=="Use selected curves"
p.addSelection(doc.Name,c3.Name,"Edge1",V());assert len(q.Curves)==2
gui.Selection.getSelectionEx=lambda:[types.SimpleNamespace(Object=c3,SubElementNames=["Edge1"])]
p.curves_button.click()
assert p.pick_role is None and len(q.Curves)==3 and len(q.Shape.Wires)==3
gui.Selection.getSelectionEx=lambda:[]
p.curves_button.click();assert p.pick_role=="curves"
p.targets_button.click();assert p.pick_role=="targets" and not p.curves_button.isChecked()
p.targets_button.click();assert p.pick_role is None
p.cleanup();assert root.getNumChildren()==0
print("Trim Surface and Projected Curve UI smoke passed")
# Direction selection must not accidentally append a second profile.
from campsmith_surface.extrude import create_extrude
from campsmith_surface.extrude_gui import ExtrudePanel
curve=Part.BSplineCurve();curve.interpolate([V(0,0,0),V(1,2,3),V(2,-1,5),V(3,4,8)])
source=feat("SpatialProfile",curve.toShape())
axis=feat("ExtrudeAxis",Part.makeLine(V(),V(0,0,10)))
e=create_extrude(doc,[(source,["Edge1"])])
p=ExtrudePanel(e);assert not p.valid
p.direction.setCurrentText("Z");assert p.valid and not p.taper.isEnabled()
p.direction.setCurrentText("Selected");assert not p.valid
p.pick_direction.click();p.addSelection(doc.Name,axis.Name,"Edge1",V())
assert p.valid and len(p.refs)==1 and p.direction_ref[0]==axis and not p.pick_direction.isChecked()
p.direction.setCurrentText("Normal");assert not p.valid and p.taper.isEnabled()
p.cleanup();assert root.getNumChildren()==0
print("Directional extrusion UI smoke passed")
# Unstitch creates independent linked features only on acceptance.
from campsmith_surface.unstitch_gui import UnstitchPanel
source=feat("CompoundToUnstitch",Part.Compound([Part.makePlane(5,5),Part.makePlane(5,5,V(5,0,0))]))
doc.openTransaction("Unstitch smoke")
p=UnstitchPanel(doc)
assert not p.valid and not p.picking
p.pick_button.click();assert p.picking and p.pick_button.text()=="Selecting..."
p.addSelection(doc.Name,source.Name,"Face1",V())
assert p.valid and not p.picking and p.mode.currentText()=="Selected Faces" and p.selected_faces==["Face1"]
assert p.parts_list.count()==2 and not p.outputs
assert p.accept() and len(p.outputs)==2
assert all(o.Source==source and o.StatusMessage=="OK" for o in p.outputs)
box_source=feat("SolidToUnstitch",Part.makeBox(3,4,5))
doc.openTransaction("Unstitch faces smoke")
p=UnstitchPanel(doc,box_source)
assert not p.valid and p.mode.currentText()=="Selected Faces" and p.parts_list.count()==0
p.mode.setCurrentText("By Region");assert not p.valid
p.mode.setCurrentText("By Face");assert p.valid and p.parts_list.count()==6
p.reject()
print("Unstitch UI smoke passed")

# Unified explicit input selection: both entry orders, invalid input, Ctrl
# continuation, cancel and switching role without assigning stale picks.
from campsmith_surface.stitch import create_stitch
from campsmith_surface.stitch_gui import StitchPanel
from campsmith_surface.blend import create_blend
from campsmith_surface.blend_gui import BlendPanel
from campsmith_surface.edit import create_mirror
from campsmith_surface.edit_gui import EditPanel
from campsmith_surface.geometry_check_gui import CheckSourcePanel

def preselect(*refs):
    gui.Selection.getSelectionEx=lambda:[types.SimpleNamespace(Object=o,SubElementNames=[n] if n else []) for o,n in refs]
def click(panel,o,n,point=None):
    panel.addSelection(doc.Name,o.Name,n,point if point is not None else V())
def empty():preselect()
def active(panel,role,button):
    assert panel.inputs.role==role and button.text()=="Selecting..." and button.isChecked()
def idle(panel):
    assert panel.inputs.role is None
    assert all(not entry[0].isChecked() and entry[0].text()==entry[1] for entry in panel.inputs.roles.values())

# Trim: source first, tool first, Ctrl and append, keep-region interaction
# is separate from input picking. Test surface/datum type here.
source=feat("TrimSelectSource",Part.makePlane(10,10))
tool=feat("TrimSelectTool",Part.makePlane(10,10,V(4,0,0),V(1,0,0)))
tool2=feat("TrimSelectTool2",Part.makePlane(10,10,V(7,0,0),V(1,0,0)))
t=create_trim(doc)
p=TrimPanel(t);p.mode.setCurrentText("Surface / Datum")
idle(p);click(p,source,"Face1");assert t.Source is None
empty();p.tools_button.click();active(p,"tools",p.tools_button)
click(p,guide,"Edge1");active(p,"tools",p.tools_button)
click(p,tool,"Face1");idle(p);assert len(t.Tools)==1
preselect((source,"Face1"))
p.source_button.click();idle(p);assert t.Source==source
assert len(p.parts)==2,p.status.text()
empty();p.tools_button.click();click(p,tool2,"Face1");idle(p)
assert len(t.Tools)==2 and len(p.parts)==3,p.status.text()
p.source_button.click();assert p.inputs.role=="source"
p.tools_button.click();assert p.inputs.role=="tools"
p.tools_button.click();idle(p)
p.pick_region_point(V(1,5,0));assert p.valid
p.cleanup();empty()

# Stitch: idle picks do nothing, one-shot button-first appends, Ctrl and
# preselect-first append rather than change the input list.
a=feat("StitchPick1",Part.makePlane(3,3))
b=feat("StitchPick2",Part.makePlane(3,3,V(3,0,0)))
c=feat("StitchPick3",Part.makePlane(3,3,V(6,0,0)))
st=create_stitch(doc);p=StitchPanel(st);idle(p)
click(p,a,"Face1");assert not p.refs
p.add_button.click();p.inputs.ctrl_held=lambda:True
click(p,a,"Face1");active(p,"surfaces",p.add_button)
p.inputs.ctrl_held=lambda:False;click(p,b,"Face1");idle(p);assert p.refs==[a,b] and p.valid
preselect((c,"Face1"));p.add_button.click();idle(p);assert p.refs==[a,b,c]
p.cleanup();empty()

# Blend: exact endpoint position survives both input styles. No implicit
# activation of the second curve; separate role is required.
a=feat("BlendPickA",Part.makeLine(V(0,0,0),V(3,0,0)))
b=feat("BlendPickB",Part.makeLine(V(6,2,0),V(9,2,0)))
bl=create_blend(doc);p=BlendPanel(bl);idle(p)
click(p,a,"Edge1",V(3,0,0));assert not p.ends[0].ref
p.ends[0].pick.click();active(p,0,p.ends[0].pick);click(p,a,"Edge1",V(3,0,0));idle(p)
assert p.ends[0].parameter.value()==1.0 and not p.ends[1].ref
gui.Selection.getSelectionEx=lambda:[types.SimpleNamespace(Object=b,SubElementNames=["Edge1"],PickedPoints=[V(6,2,0)])]
p.ends[1].pick.click();idle(p);assert p.ends[1].parameter.value()==0 and p.valid,p.status.text()
p.cleanup();empty()

# Loft sections and sweep inputs retain order; clicking blank roles does
# not change another list. Separate rail buttons have no target combo.
l=create_loft(doc);p=LoftPanel(l);idle(p)
p.add_button.click();p.inputs.ctrl_held=lambda:True;click(p,p0,"Edge1");active(p,"profiles",p.add_button)
p.inputs.ctrl_held=lambda:False;click(p,p1,"Edge1");idle(p)
assert [o for o,_ in p.refs]==[p0,p1]
p.rail_buttons[0].click();active(p,"rail0",p.rail_buttons[0]);click(p,rail_source,"Edge1");idle(p)
p.rail_buttons[1].click();click(p,rail_source,"Edge2");idle(p)
assert p.valid,p.status.text()
p.cleanup()
sw=create_sweep(doc);p=SurfaceMotionPanel(sw,"Sweep")
p.pick_buttons["Path"].click();click(p,path,"Edge1");idle(p)
p.pick_buttons["Profile"].click();click(p,circle,"Edge1");idle(p)
assert p.valid,p.status.text()
p.cleanup()

# Mirror and Check & Copy: role is single input, no automatic assignment.
mi=create_mirror(doc);p=EditPanel(mi,"Mirror");idle(p);click(p,a,"Edge1");assert not mi.Source
p.pick_button.click();click(p,source,"Face1");idle(p);assert mi.Source==source and p.valid
p.cleanup();empty()
class Check:
    def execute(self,*_):raise AssertionError("selection must not copy")
p=CheckSourcePanel(doc,Check());idle(p)
click(p,source,"Face1");assert p.source is None
p.button.click();click(p,source,"Face1");idle(p);assert p.source==source
p.cleanup()
print("Unified picker coverage: Trim, Stitch, Blend, Loft, Sweep, Mirror, Geometry Check passed.")

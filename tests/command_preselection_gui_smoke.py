# SPDX-License-Identifier: LGPL-2.1-or-later
"""Actual command activation: preselection is consumed, idle picking remains explicit."""
import runpy
from pathlib import Path
import FreeCAD as App, FreeCADGui as Gui, Part
Gui.showMainWindow()
from campsmith_surface import gui,stitch_gui,sweep_revolve_gui,trim_project_gui,wrap_gui,extrude_gui,patch_gui,boundary_gui,edit_gui,blend_gui,wall_gui,unstitch_gui

runpy.run_path(str(Path(__file__).resolve().parents[1]/"InitGui.py"),init_globals={"Workbench":Gui.Workbench})
Gui.activateWorkbench("CampsmithSurfaceWorkbench")
doc=App.newDocument("CommandPreselection");doc.UndoMode=1;V=App.Vector
panels=[];originals=[]
def capture(module,name):
    old=getattr(module,name)
    def factory(*args,**kwargs):
        p=old(*args,**kwargs);panels.append(p);return p
    setattr(module,name,factory);originals.append((module,name,old))
for mod,name in ((gui,"LoftPanel"),(stitch_gui,"StitchPanel"),
                (sweep_revolve_gui,"SurfaceMotionPanel"),(trim_project_gui,"TrimPanel"),
                (trim_project_gui,"ProjectionPanel"),(wrap_gui,"WrapPanel"),
                (extrude_gui,"ExtrudePanel"),(patch_gui,"PatchPanel"),
                (boundary_gui,"BoundaryPanel"),(edit_gui,"EditPanel"),
                (blend_gui,"BlendPanel"),(wall_gui,"WallTaskPanel"),(unstitch_gui,"UnstitchPanel")):
    capture(mod,name)
def feature(name,shape):
    o=doc.addObject("Part::Feature",name);o.Shape=shape;return o
# Exercise whole-object tree picks as well as viewport subelements.
a=feature("PlateA",Part.makePlane(10,10))
b=feature("PlateB",Part.makePlane(10,10,V(10,0,0)))
far=feature("DisconnectedPlate",Part.makePlane(10,10,V(40,0,0)))
p0=feature("ProfileA",Part.makeCircle(3,V(0,0,0)))
p1=feature("ProfileB",Part.makeCircle(3,V(0,0,12)))
path=feature("Path",Part.makeLine(V(0,0,0),V(0,0,12)))
cylinder=feature("Cylinder",Part.makeCylinder(30,80))
sphere=feature("Sphere",Part.makeSphere(20))
box=feature("Box",Part.makeBox(20,20,20))
line1=feature("LineA",Part.makeLine(V(0,0,0),V(5,0,0)))
line2=feature("LineB",Part.makeLine(V(10,2,0),V(15,2,0)))
doc.recompute()
def open_cmd(cmd,*refs):
    Gui.Selection.clearSelection()
    for o,n in refs:
        if n:Gui.Selection.addSelection(o,n)
        else:Gui.Selection.addSelection(o)
    count=len(panels);Gui.runCommand("CampsmithSurface_"+cmd,0)
    assert Gui.Control.activeDialog() and len(panels)==count+1,cmd
    p=panels[-1]
    assert p.inputs.role is None,cmd
    assert all(not b.isChecked() and b.text()==label for b,label,*_ in p.inputs.roles.values()),cmd
    return p
def close(p):
    assert p.reject()
    assert not Gui.Control.activeDialog()
    Gui.Selection.clearSelection()
def reopen_feature(obj):
    # Simulate the tree's preselected feature and an unrelated selection.
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(obj);Gui.Selection.addSelection(far)
    assert Gui.Selection.getSelection()
    count=len(panels)
    assert obj.ViewObject.Proxy.doubleClicked(obj.ViewObject)
    assert Gui.Control.activeDialog() and len(panels)==count+1
    gui.QtWidgets.QApplication.processEvents()
    assert not Gui.Selection.getSelectionEx(),obj.Label
    p=panels[-1]
    assert p.inputs.role is None and p.obj==obj and p.valid,p.status.text()
    return p
try:
    p=open_cmd("Stitch",(a,"Face1"),(b,"Face1"))
    assert p.refs==[a,b] and p.valid,p.status.text()
    assert not p.status.is_error and not p.status.styleSheet()
    close(p)
    p=open_cmd("Stitch",(a,""),(b,""))
    assert p.refs==[a,b] and p.valid,p.status.text()
    stitch=p.obj;assert p.accept()
    p=reopen_feature(stitch);assert p.refs==[a,b] and list(stitch.Sources)==[a,b]
    close(p)
    a.ViewObject.Visibility=True;b.ViewObject.Visibility=True
    p=open_cmd("Stitch")
    assert p.status.is_error and "color:" in p.status.styleSheet()
    Gui.Selection.addSelection(box)
    p.add_button.click()
    assert p.inputs.role=="surfaces" and p.status.is_error and "not solids" in p.status.text()
    Gui.Selection.clearSelection();p.add_button.click()
    assert p.inputs.role is None
    p.add_button.click()
    assert p.inputs.role=="surfaces" and not p.status.is_error
    Gui.Selection.addSelection(a,"Face1")
    assert p.refs==[a] and p.inputs.role is None and p.status.is_error
    Gui.Selection.clearSelection();Gui.Selection.addSelection(far,"Face1")
    p.add_button.click()
    assert not p.valid and p.status.is_error and "stitch" in p.status.text().lower()
    p.list.item(1).setSelected(True);p.remove()
    Gui.Selection.clearSelection();Gui.Selection.addSelection(b,"Face1")
    p.add_button.click()
    assert p.valid and not p.status.is_error and not p.status.styleSheet()
    p.clear();assert not p.valid and p.status.is_error
    close(p)
    p=open_cmd("Loft",(p0,""),(p1,""))
    assert [o for o,_ in p.refs]==[p0,p1] and not any(p.rails)
    assert p.valid,p.status.text()
    groups=[p.form.layout().itemAt(i).widget() for i in range(p.form.layout().count())]
    titles=[w.title() for w in groups if isinstance(w,gui.QtWidgets.QGroupBox)]
    assert titles==["Span Type","Start Condition","End Condition","Rail Curves (optional)"],titles
    close(p)
    p=open_cmd("Sweep",(p0,""),(p1,""))
    assert [o for o,_ in p.refs["Profile"]]==[p0,p1] and not p.refs["Path"] and not p.refs["Guide"]
    Gui.Selection.clearSelection();p.pick_buttons["Path"].click()
    Gui.Selection.addSelection(path,"Edge1")
    assert p.valid and p.inputs.role is None,p.status.text()
    close(p)
    p=open_cmd("Trim",(a,"Face1"));assert p.obj.Source==a;close(p)
    p=open_cmd("Trim",(a,"Face1"),(b,"Face1"));assert p.obj.Source is None and not p.obj.Tools;close(p)
    p=open_cmd("ProjectedCurve",(p0,""),(a,"Face1"))
    assert p.obj.Curves and p.obj.Targets;close(p)
    p=open_cmd("Wrap",(p0,""),(cylinder,"Face1"))
    assert p.curves and p.target and p.valid,p.status.text();close(p)
    p=open_cmd("Extrude",(p0,""));assert p.refs and p.valid;close(p)
    p=open_cmd("Extrude",(a,"Face1"));assert p.refs==[(a,["Face1"])] and p.valid;close(p)
    curved=feature("CurvedButton",Part.makeCylinder(10,20).Faces[0].Surface.toShape(.3,1.2,5,15))
    doc.recompute()
    p=open_cmd("Extrude",(curved,"Face1"))
    assert p.refs==[(curved,["Face1"])] and p.valid and "center normal" in p.status.text(),p.status.text()
    p.reverse.setChecked(True);assert p.valid and p.obj.Reversed;close(p)
    p=open_cmd("Patch",(p0,""));assert p.refs and p.valid,p.status.text();close(p)
    a_open=feature("OpenBoundaryA",Part.makePolygon([V(-5,0,0),V(0,0,0),V(10,0,0),V(10,10,0)]))
    b_open=feature("OpenBoundaryB",Part.makePolygon([V(10,10,0),V(0,10,0),V(0,0,0),V(-5,-5,0)]))
    doc.recompute()
    explicit=[(a_open,"Edge2"),(a_open,"Edge3"),(b_open,"Edge1"),(b_open,"Edge2")]
    p=open_cmd("Patch",*explicit)
    assert not p.chain.isChecked() and p.refs==explicit and p.valid,p.status.text()
    assert abs(p.obj.Shape.Area-100)<1e-6
    close(p)
    p=open_cmd("Patch",(a,"Edge1"))
    assert p.chain.isChecked() and len(p.refs)==4 and p.valid,p.status.text()
    close(p)

    p=open_cmd("Boundary",(p0,""));assert p.obj.BoundaryCurves;close(p)
    p=open_cmd("Boundary",*((a,"Edge"+str(i)) for i in range(1,5)))
    assert p.valid and len(p.edges)==4,p.status.text()
    p.edge_table.selectAll();p.set_selected_continuity("G1")
    assert p.valid and len(p.tangents)==4,p.status.text()
    p.edge_table.selectAll();p.set_selected_continuity("G0")
    assert p.valid and not p.tangents,p.status.text()
    close(p)
    p=open_cmd("Mirror",(a,""));assert p.obj.Source==a;close(p)
    p=open_cmd("Mirror",(a,"Face1"),(b,""),(box,"Edge1"))
    assert p.valid and [f.Source for f in p.mirror_features]==[a,b,box],p.status.text()
    p.mode.setCurrentText("YZ");p.offset.setValue(2.)
    assert all(f.Plane=="YZ" and f.Offset.Value==2. for f in p.mirror_features)
    p.source_list.item(1).setSelected(True);p.remove_mirror()
    assert [f.Source for f in p.mirror_features]==[a,box]
    p.clear_mirrors();assert not p.valid and len(p.mirror_features)==1
    Gui.Selection.clearSelection();p.pick_button.click();assert p.inputs.role=="source"
    p.inputs.ctrl_held=lambda:True;Gui.Selection.addSelection(a)
    assert p.inputs.role=="source"
    p.inputs.ctrl_held=lambda:False;Gui.Selection.addSelection(b)
    assert p.inputs.role is None and p.valid
    names=[f.Name for f in p.mirror_features]
    assert p.accept() and not Gui.Control.activeDialog()
    assert [doc.getObject(n).Source for n in names]==[a,b]
    doc.getObject(names[0]).Offset=5.;doc.recompute()
    assert doc.getObject(names[1]).Offset.Value==2.
    mirror=doc.getObject(names[0])
    p=reopen_feature(mirror);assert p.obj.Source==a and p.obj.Offset.Value==5.
    close(p)
    Gui.Selection.clearSelection()
    p=open_cmd("Mirror",(a,""),(b,""));names=[f.Name for f in p.mirror_features];close(p)
    assert all(doc.getObject(n) is None for n in names)
    p=open_cmd("Fillet",(box,"Edge1"))
    assert p.obj.Edges[0]==box and list(p.obj.Edges[1])==["Edge1"] and p.valid,p.status.text()
    fillet=p.obj;assert p.accept()
    p=reopen_feature(fillet);assert fillet.Edges[0]==box and list(fillet.Edges[1])==["Edge1"]
    p.pick_button.click();assert p.inputs.role=="source"
    assert box.ViewObject.Visibility
    close(p)
    box.ViewObject.Visibility=True
    p=open_cmd("BlendCurve",(line1,""),(line2,""));assert all(e.ref for e in p.ends);close(p)
    p=open_cmd("Revolve",(line1,""));assert p.refs["Profile"];close(p)
    p=open_cmd("Offset",(a,""));assert p.ref==(a,[]);close(p)
    p=open_cmd("Offset",(a,"Face1"));assert p.ref==(a,[]) and p.displayed_faces()==["Face1"];close(p)
    p=open_cmd("Thickness",(box,"Face1"));assert p.ref==(box,["Face1"]);close(p)
    p=open_cmd("Unstitch",(cylinder,""));assert p.source==cylinder and not p.valid and not p.selected_faces;close(p)
    joined=feature("JoinedEight",Part.makeShell([Part.makePlane(10,10,V(i*10,0,0)) for i in range(8)]))
    doc.recompute()
    p=open_cmd("Unstitch",(joined,"Face1"),(joined,"Face2"))
    assert p.source==joined and p.selected_faces==["Face1","Face2"] and p.valid
    assert p.parts_list.count()==2 and "6 face(s)" in p.parts_list.item(0).text() and "2 face(s)" in p.parts_list.item(1).text()
    assert p.accept() and not Gui.Control.activeDialog()
    assert not joined.ViewObject.Visibility and len(joined.Shape.Faces)==8
    assert [len(o.Shape.Faces) for o in p.outputs]==[6,2] and all(o.ViewObject.Visibility for o in p.outputs)
    names=[o.Name for o in p.outputs];doc.undo();doc.recompute()
    assert joined.ViewObject.Visibility and all(doc.getObject(n) is None for n in names)
    p=open_cmd("Unstitch")
    p.pick_button.click();assert p.picking
    p.inputs.ctrl_held=lambda:True;Gui.Selection.addSelection(joined,"Face1")
    assert p.picking and p.selected_faces==["Face1"]
    p.inputs.ctrl_held=lambda:False;Gui.Selection.addSelection(joined,"Face2")
    assert not p.picking and p.selected_faces==["Face1","Face2"]
    p.face_list.item(0).setSelected(True);p.remove_button.click()
    assert p.selected_faces==["Face2"] and p.valid
    p.clear_button.click();assert not p.selected_faces and not p.valid
    close(p)
    for cmd in ("Loft","Sweep","Boundary","Patch","Extrude","Revolve","BlendCurve","Mirror","Fillet","Trim","ProjectedCurve","Wrap","Stitch","Unstitch","Offset","Thickness"):
        p=open_cmd(cmd)
        assert p.status.is_error and "color:" in p.status.styleSheet(),(cmd,p.status.text())
        close(p)
    print("Command preselection, empty-idle and red status smoke passed, including Stitch failure/recovery and explicit selection prompts.")
finally:
    if Gui.Control.activeDialog():Gui.Control.closeDialog()
    for mod,name,old in originals:setattr(mod,name,old)
    App.closeDocument(doc.Name)

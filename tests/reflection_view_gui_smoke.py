# SPDX-License-Identifier: LGPL-2.1-or-later
"""Run in FreeCAD Python with QT_QPA_PLATFORM=offscreen."""
import FreeCAD as App, FreeCADGui as Gui, Part
Gui.showMainWindow()
from pivy import coin
from campsmith_surface.reflection_view import _native_face_parents, _key, _type
from campsmith_surface.reflection_view_gui import controller, DisplayModeCommand, ViewSettingsDialog, preferences, FINE_DEVIATION, FINE_ANGLE

doc=App.newDocument("ReflectionSmoke")
c=controller()
try:
    sphere=doc.addObject("Part::Feature","Sphere")
    sphere.Shape=Part.makeSphere(10)
    sphere.ViewObject.DisplayMode="Flat Lines"
    curve=doc.addObject("Part::Feature","Curve");curve.Shape=Part.makeCircle(12)
    doc.recompute()
    parents=list(_native_face_parents(sphere.ViewObject.RootNode))
    assert parents and not list(_native_face_parents(curve.ViewObject.RootNode))
    original={_key(p):p.getNumChildren() for p in parents}
    volume=sphere.Shape.Volume
    color=tuple(sphere.ViewObject.ShapeColor)
    dev0=float(sphere.ViewObject.Deviation)
    angle0=float(sphere.ViewObject.AngularDeflection.Value)
    prefs=preferences()
    prefs.SetBool("FineInspectionMesh",True)
    prefs.SetString("ReflectionImagePath","")
    indices0=sum(p.getChild(i).coordIndex.getNum() for p in parents for i in range(p.getNumChildren()) if _type(p.getChild(i))=="SoBrepFaceSet")
    # Verify native ray picking on the same BRep node before/after.
    root=coin.SoSeparator()
    cam=coin.SoOrthographicCamera();cam.position.setValue(0,0,40);cam.height.setValue(30)
    cam.nearDistance.setValue(1);cam.farDistance.setValue(100)
    root.addChild(cam);root.addChild(sphere.ViewObject.RootNode)
    def pick():
        a=coin.SoRayPickAction(coin.SbViewportRegion(512,512))
        a.setPoint(coin.SbVec2s(256,256));a.apply(root)
        p=a.getPickedPoint()
        assert p is not None
        return tuple(p.getPoint())
    first=pick()
    def assert_face_binding():
        assert c.effects.effect.getChild(1).value.getValue()==coin.SoMaterialBinding.PER_FACE
        palette=c.effects.material.rgb
        for parent in c.effects.parents.values():
            for i in range(parent.getNumChildren()):
                face=parent.getChild(i)
                if _type(face)=="SoBrepFaceSet":
                    assert palette.getNum()>=face.coordIndex.getNum()//4
        assert tuple(palette[0])==(1.,1.,1.)
        assert tuple(palette[palette.getNum()-1])==(1.,1.,1.)
    assert c.set_mode("Reflection View")==len(parents)
    assert_face_binding()
    assert sphere.ViewObject.Deviation <= FINE_DEVIATION+1e-6
    assert sphere.ViewObject.AngularDeflection.Value <= FINE_ANGLE+1e-6
    indices1=sum(p.getChild(i).coordIndex.getNum() for p in parents for i in range(p.getNumChildren()) if _type(p.getChild(i))=="SoBrepFaceSet")
    assert indices1>indices0
    for p in parents:
        assert p.getNumChildren()==original[_key(p)]+1
        assert p.findChild(c.effects.effect)>=0
    assert pick()==first
    assert c._tick()==len(parents)
    assert c.set_mode("Zebra View")==len(parents)
    assert_face_binding()
    for p in parents:assert p.getNumChildren()==original[_key(p)]+1
    assert pick()==first
    Gui.Selection.clearSelection();Gui.Selection.addSelection(sphere,"Face1")
    assert Gui.Selection.getSelectionEx()[0].SubElementNames==("Face1",)
    assert abs(sphere.Shape.Volume-volume)<1e-8
    assert sphere.ViewObject.DisplayMode=="Flat Lines" and tuple(sphere.ViewObject.ShapeColor)==color
    assert len(doc.Objects)==2
    sphere.ViewObject.DisplayMode="Shaded"
    sphere.ViewObject.Visibility=False
    assert c._tick()==0
    sphere.ViewObject.Visibility=True
    assert c._tick()==len(parents)
    # Recompute, add, hide, remove while the mode is live.
    sphere.Shape=Part.makeSphere(12);doc.recompute();assert c._tick()>=1
    new=doc.addObject("Part::Feature","NewSolid");new.Shape=Part.makeTorus(25,5);doc.recompute()
    # Multiple topological faces/objects share the palette, which must grow
    # to match an enlarged tessellation. No original material properties are changed.
    assert c._tick()>=2
    assert_face_binding()
    Gui.Selection.clearSelection()
    Gui.Selection.setPreselection(new,"Face1",25,0,5,1)
    assert Gui.Selection.getPreselection().Object==new
    assert_face_binding()
    Gui.Selection.clearPreselection()
    Gui.Selection.addSelection(new,"Face1")
    assert Gui.Selection.getSelectionEx()[0].SubElementNames==("Face1",)
    assert_face_binding()
    Gui.Selection.clearSelection()
    doc.removeObject(new.Name);doc.recompute();assert c._tick()>=1
    DisplayModeCommand("Standard View").Activated()
    assert c.mode=="Standard View" and c.effects is None
    assert abs(sphere.ViewObject.Deviation-dev0)<1e-6
    assert abs(sphere.ViewObject.AngularDeflection.Value-angle0)<1e-6
    settings=ViewSettingsDialog()
    assert "2048" in settings.details.text() and settings.fine.isChecked()
    settings.fine.setChecked(False)
    settings.apply_settings()
    assert prefs.GetBool("FineInspectionMesh",True)==False
    c.set_mode("Reflection View")
    assert abs(sphere.ViewObject.Deviation-dev0)<1e-6
    c.reset()
    prefs.SetBool("FineInspectionMesh",True)
    for p in _native_face_parents(sphere.ViewObject.RootNode):
        assert not any(str(p.getChild(i).getName())=="CampsmithSurfaceViewEffect" for i in range(p.getNumChildren()))
    DisplayModeCommand("Reflection View").Activated();assert c.mode=="Reflection View"
    DisplayModeCommand("Reflection View").Activated();assert c.mode=="Standard View"
    c.set_mode("Zebra View")
    App.closeDocument(doc.Name)
    assert c._tick()==0 and c.mode=="Standard View"
    print("Reflection/Zebra GUI graph, native ray picking, mode restoration and lifecycle smoke passed.")
finally:
    c.reset()
    if App.ActiveDocument:App.closeDocument(App.ActiveDocument.Name)

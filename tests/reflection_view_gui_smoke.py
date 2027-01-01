# SPDX-License-Identifier: LGPL-2.1-or-later
"""Run in FreeCAD Python with QT_QPA_PLATFORM=offscreen."""
import FreeCAD as App, FreeCADGui as Gui, Part
Gui.showMainWindow()
from pivy import coin
from campsmith_surface.reflection_view import _native_face_parents, _key, _type
from campsmith_surface.reflection_view_gui import controller, DisplayModeCommand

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
    assert c.set_mode("Reflection View")==len(parents)
    for p in parents:
        assert p.getNumChildren()==original[_key(p)]+1
        assert p.findChild(c.effects.effect)>=0
    assert pick()==first
    assert c._tick()==len(parents)
    assert c.set_mode("Zebra View")==len(parents)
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
    new=doc.addObject("Part::Feature","NewSolid");new.Shape=Part.makeBox(10,10,10);doc.recompute()
    assert c._tick()>=2
    doc.removeObject(new.Name);doc.recompute();assert c._tick()>=1
    DisplayModeCommand("Standard View").Activated()
    assert c.mode=="Standard View" and c.effects is None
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

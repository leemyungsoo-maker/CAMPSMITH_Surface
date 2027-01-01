# SPDX-License-Identifier: LGPL-2.1-or-later
"""Transient, non-pickable 3D overlays shared by chain-selection panels."""
import FreeCADGui as Gui
from .loft import _world_shape


def flatten_refs(refs):
    out=[]
    for o,names in refs:
        if not o:continue
        names=[n for n in names if n]
        if not names:names=["Edge"+str(i+1) for i in range(len(o.Shape.Edges))]
        for name in names:
            if name.startswith(("Edge","Wire")) and (o,name) not in out:out.append((o,name))
    return out


class ChainOverlay:
    def __init__(self):
        self.root=None;self.graph=None
        try:
            from pivy import coin
            self.coin=coin;self.graph=Gui.activeDocument().activeView().getSceneGraph()
            self.root=coin.SoAnnotation()
            pick=coin.SoPickStyle();pick.style.setValue(coin.SoPickStyle.UNPICKABLE);self.root.addChild(pick)
            self.s=coin.SoSeparator();self.h=coin.SoSeparator();self.root.addChild(self.s);self.root.addChild(self.h)
            self.graph.addChild(self.root)
        except Exception:self.root=None

    def draw(self,node,refs,color,width):
        if self.root is None:return
        try:
            node.removeAllChildren();c=self.coin
            for obj,name in refs:
                e=_world_shape(obj,name)
                for edge in e.Edges:
                    pts=[tuple(p) for p in edge.discretize(65)]
                    if len(pts)<2:continue
                    sep=c.SoSeparator();m=c.SoMaterial();m.diffuseColor.setValue(*color);m.emissiveColor.setValue(*color)
                    style=c.SoDrawStyle();style.lineWidth.setValue(width)
                    coords=c.SoCoordinate3();coords.point.setValues(0,len(pts),pts)
                    line=c.SoLineSet();line.numVertices.setValue(len(pts))
                    for child in (m,style,coords,line):sep.addChild(child)
                    node.addChild(sep)
        except Exception:pass

    def selected(self,refs):
        if self.root is not None:self.draw(self.s,refs,(.94,.12,.65),3.)
    def hover(self,refs):
        if self.root is not None:self.draw(self.h,refs,(.98,.7,.12),3.)
    def hover_from(self,panel,docname,objname,subname,resolver):
        from .gui import subobject_ref
        if panel.finished or not panel.chain.isChecked() or docname!=panel.doc.Name:self.hover([]);return
        try:
            source=panel.doc.getObject(objname);obj,sub=subobject_ref(source,subname)
            if obj==panel.obj or not sub.startswith("Edge"):self.hover([]);return
            self.hover([(obj,n) for n in resolver(obj,sub)])
        except Exception:self.hover([])
    def close(self):
        if self.root is not None and self.graph is not None:
            try:self.graph.removeChild(self.root)
            except Exception:pass
        self.root=None

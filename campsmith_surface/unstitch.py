# SPDX-License-Identifier: LGPL-2.1-or-later
"""Extract independent, source-linked regions or faces without altering geometry."""
import Part
from .loft import _world_shape

MODES=("By Region","By Face")


def _regions(shape):
    if shape.ShapeType=="Compound":
        out=[]
        for child in shape.childShapes():out.extend(_regions(child))
        return out
    if shape.ShapeType in ("Face","Shell"):return [shape]
    raise ValueError("By Region requires a compound of surface faces or shells. Use By Face for solids.")


def split_shapes(shape,mode):
    if mode not in MODES:raise ValueError("Unknown Unstitch mode.")
    if shape.isNull() or not shape.Faces:raise ValueError("Select a surface, shell, solid or surface compound.")
    if not shape.isValid():raise ValueError("The source geometry is invalid.")
    if mode=="By Region":
        if shape.ShapeType!="Compound":raise ValueError("By Region requires a compound. Use By Face for a shell or solid.")
        parts=_regions(shape)
    else:parts=shape.Faces
    if len(parts)<2:raise ValueError("The selected object contains fewer than two separable regions or faces.")
    if any(p.isNull() or not p.isValid() or p.Solids or not p.Faces for p in parts):
        raise ValueError("Unstitch could not obtain valid surface parts.")
    return parts


def default_mode(source):
    if source and hasattr(source,"Shape") and source.Shape.ShapeType=="Compound":
        try:
            split_shapes(source.Shape,"By Region")
            return "By Region"
        except ValueError:pass
    return "By Face"


def split_source(source,mode):
    if not source:raise ValueError("Select a source object.")
    return split_shapes(_world_shape(source,""),mode)


class UnstitchedSurface:
    """One linked output. Its index is fixed; never silently remap changed counts."""
    def __init__(self,obj,source,mode,index,count):
        obj.addProperty("App::PropertyLinkGlobal","Source","Unstitch","Original surface or solid.")
        obj.Source=source
        obj.addProperty("App::PropertyEnumeration","Mode","Unstitch")
        obj.Mode=list(MODES);obj.Mode=mode
        obj.addProperty("App::PropertyInteger","PartIndex","Unstitch","One-based region or face index.")
        obj.PartIndex=index
        obj.addProperty("App::PropertyInteger","SourceCount","Unstitch","Expected number of separable parts.")
        obj.SourceCount=count
        obj.addProperty("App::PropertyPlacement","BasePlacement","Unstitch","Last source-derived placement, before user movement.")
        obj.addProperty("App::PropertyString","StatusMessage","Unstitch")
        for name in ("Source","Mode","PartIndex","SourceCount","StatusMessage"):obj.setEditorMode(name,1)
        obj.setEditorMode("BasePlacement",2)
        obj.Proxy=self

    def execute(self,obj):
        current=obj.Placement
        try:
            parts=split_source(obj.Source,str(obj.Mode))
            if len(parts)!=obj.SourceCount:
                raise ValueError("Source region/face count changed. Run Unstitch again.")
            i=int(obj.PartIndex)-1
            if not 0<=i<len(parts):raise ValueError("The original region/face no longer exists.")
            part=parts[i].copy()
            # Preserve an independent rigid Placement edit across recomputes.
            # BasePlacement records the source-driven location, so changes
            # to the original placement also propagate to the output.
            offset=current.multiply(obj.BasePlacement.inverse())
            base=part.Placement
            obj.Shape=part
            obj.Placement=offset.multiply(base)
            obj.BasePlacement=base
            obj.StatusMessage="OK"
        except Exception as exc:
            obj.Shape=Part.Shape();obj.Placement=current;obj.StatusMessage=str(exc)
            raise RuntimeError("Campsmith Unstitch: "+str(exc)) from exc

    def dumps(self):return None
    def loads(self,state):pass


def create_unstitch(doc,source,mode=None):
    if not source or source.Document!=doc:raise ValueError("Select one source object in this document.")
    mode=mode or default_mode(source)
    parts=split_source(source,mode)
    kind="Region" if mode=="By Region" else "Face"
    out=[]
    try:
        for i in range(1,len(parts)+1):
            obj=doc.addObject("Part::FeaturePython","CampsmithUnstitch")
            out.append(obj)
            obj.Label="{} - {} {}".format(source.Label,kind,i)
            UnstitchedSurface(obj,source,mode,i,len(parts))
    except Exception:
        for obj in reversed(out):doc.removeObject(obj.Name)
        raise
    return out

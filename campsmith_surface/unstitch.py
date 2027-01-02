# SPDX-License-Identifier: LGPL-2.1-or-later
"""Extract independent, source-linked regions or faces without altering geometry."""
import re
import Part
from .loft import _world_shape

SELECTED_MODE="Selected Faces"
MODES=(SELECTED_MODE,"By Region","By Face")


def _regions(shape):
    if shape.ShapeType=="Compound":
        out=[]
        for child in shape.childShapes():out.extend(_regions(child))
        return out
    if shape.ShapeType in ("Face","Shell"):return [shape]
    raise ValueError("By Region requires a compound of surface faces or shells. Use By Face for solids.")


def face_indices(shape,names):
    """Validate explicit current face references. Never fall back to all faces."""
    indices=[];count=len(shape.Faces)
    for name in names:
        match=re.fullmatch(r"Face([1-9][0-9]*)",str(name))
        if not match or int(match.group(1))>count:
            raise ValueError("Invalid face selection: "+str(name))
        i=int(match.group(1))-1
        if i not in indices:indices.append(i)
    return indices


def _connected_parts(faces):
    """Group by existing shared topology, without re-sewing or refitting.

    A disconnected subset is one compound containing its connected shells
    and individual faces. A face touching only at a vertex stays separate.
    """
    adjacency=[set() for _ in faces]
    edge_owners={}
    for i,face in enumerate(faces):
        for edge in face.Edges:
            if edge.Degenerated:continue
            # A hash is only a lookup accelerator: verify topology identity.
            try:key=edge.hashCode()
            except (AttributeError,TypeError):
                # Fall back to an identity-tested bucket if the FreeCAD
                # version has removed the OCCT hashCode binding.
                key=0
            bucket=edge_owners.setdefault(key,[])
            match=next((item for item in bucket if edge.isSame(item[0])),None)
            if match is None:bucket.append((edge,{i}))
            else:
                owners=match[1]
                for j in owners-{i}:adjacency[i].add(j);adjacency[j].add(i)
                owners.add(i)
    todo=set(range(len(faces)));parts=[]
    while todo:
        i=min(todo);todo.remove(i);component=[i]
        for j in component:
            next_ids=sorted(adjacency[j]&todo)
            todo.difference_update(next_ids);component.extend(next_ids)
        group=[faces[j] for j in sorted(component)]
        # Part.Shell assembles the original edge identities; unlike
        # makeShell this does not sew, increase tolerances or merge gaps.
        part=group[0] if len(group)==1 else Part.Shell(group)
        if not part.isValid() or len(part.Faces)!=len(group):
            raise ValueError("Unstitch could not preserve a connected surface group.")
        parts.append(part)
    result=parts[0] if len(parts)==1 else Part.Compound(parts)
    if (not result.isValid() or len(result.Faces)!=len(faces)
            or abs(result.Area-sum(f.Area for f in faces))>max(1e-8,result.Area*1e-9)):
        raise ValueError("Unstitch changed or lost source faces.")
    return result


def split_shapes(shape,mode,selected_faces=()):
    if mode not in MODES:raise ValueError("Unknown Unstitch mode.")
    if shape.isNull() or not shape.Faces:raise ValueError("Select a surface, shell, solid or surface compound.")
    if not shape.isValid():raise ValueError("The source geometry is invalid.")
    if mode==SELECTED_MODE:
        faces=shape.Faces;indices=set(face_indices(shape,selected_faces))
        if not indices:raise ValueError("Select the face(s) to detach.")
        if len(indices)==len(faces):raise ValueError("Leave at least one face in the remaining surface.")
        parts=[_connected_parts([f for i,f in enumerate(faces) if i not in indices]),
               _connected_parts([f for i,f in enumerate(faces) if i in indices])]
    elif mode=="By Region":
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


def split_source(source,mode,selected_faces=()):
    if not source:raise ValueError("Select a source object.")
    return split_shapes(_world_shape(source,""),mode,selected_faces)


class UnstitchedSurface:
    """One linked output. Its index is fixed; never silently remap changed counts."""
    def __init__(self,obj,source,mode,index,count,selected_faces=()):
        obj.addProperty("App::PropertyLinkGlobal","Source","Unstitch","Original surface or solid.")
        obj.Source=source
        obj.addProperty("App::PropertyEnumeration","Mode","Unstitch")
        obj.Mode=list(MODES);obj.Mode=mode
        obj.addProperty("App::PropertyInteger","PartIndex","Unstitch","One-based part index; 1 = remaining and 2 = separated for Selected Faces.")
        obj.PartIndex=index
        obj.addProperty("App::PropertyInteger","SourceCount","Unstitch","Expected source face count for Selected Faces; otherwise expected part count.")
        obj.SourceCount=count
        if mode==SELECTED_MODE:
            obj.addProperty("App::PropertyLinkSubGlobal","SelectedFaces","Unstitch","Original faces to detach from the source.")
            obj.SelectedFaces=(source,list(selected_faces))
            obj.setEditorMode("SelectedFaces",1)
        obj.addProperty("App::PropertyPlacement","BasePlacement","Unstitch","Last source-derived placement, before user movement.")
        obj.addProperty("App::PropertyString","StatusMessage","Unstitch")
        for name in ("Source","Mode","PartIndex","SourceCount","StatusMessage"):obj.setEditorMode(name,1)
        obj.setEditorMode("BasePlacement",2)
        obj.Proxy=self

    def execute(self,obj):
        current=obj.Placement
        try:
            mode=str(obj.Mode)
            if mode==SELECTED_MODE:
                ref=obj.SelectedFaces
                if not ref or ref[0]!=obj.Source:raise ValueError("The detached face references no longer exist.")
                shape=_world_shape(obj.Source,"")
                if len(shape.Faces)!=obj.SourceCount:
                    raise ValueError("Source face count changed. Run Unstitch again.")
                parts=split_shapes(shape,mode,ref[1])
            else:
                parts=split_source(obj.Source,mode)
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


def create_unstitch(doc,source,mode=None,selected_faces=()):
    if not source or source.Document!=doc:raise ValueError("Select one source object in this document.")
    mode=mode or (SELECTED_MODE if selected_faces else default_mode(source))
    shape=_world_shape(source,"")
    parts=split_shapes(shape,mode,selected_faces)
    count=len(shape.Faces) if mode==SELECTED_MODE else len(parts)
    kind="Region" if mode=="By Region" else "Face"
    out=[]
    try:
        for i in range(1,len(parts)+1):
            obj=doc.addObject("Part::FeaturePython","CampsmithUnstitch")
            out.append(obj)
            obj.Label=("{} - {}".format(source.Label,("Remaining","Separated")[i-1])
                       if mode==SELECTED_MODE else "{} - {} {}".format(source.Label,kind,i))
            UnstitchedSurface(obj,source,mode,i,count,selected_faces)
    except Exception:
        for obj in reversed(out):doc.removeObject(obj.Name)
        raise
    return out

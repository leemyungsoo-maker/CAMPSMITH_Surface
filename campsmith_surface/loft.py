# SPDX-License-Identifier: LGPL-2.1-or-later
"""FreeCAD-native parametric surface loft. No external modelling engine."""
import FreeCAD as App
import Part
from .end_conditions import CONDITIONS, constrained_loft
from .segments import SPAN_MODES,mixed_loft


def _world_shape(obj, subname):
    shape = obj.getSubObject(subname or "")
    if shape is None or not hasattr(shape, "isNull") or shape.isNull():
        raise ValueError("Missing geometry: {} {}".format(obj.Label, subname))
    shape = shape.copy()
    # getSubObject includes the object's own placement but not its containing
    # Body/Part placement; transform into the document's global coordinates.
    if hasattr(obj, "getGlobalPlacement") and hasattr(obj, "Placement"):
        delta = obj.getGlobalPlacement().multiply(obj.Placement.inverse())
        shape.Placement = delta.multiply(shape.Placement)
    return shape


def profile_wire(obj, subnames=()):
    """One connected open/closed wire from a sketch, wire, or edge selection."""
    names = [name for name in subnames if name]
    shapes = [_world_shape(obj, name) for name in names or [""]]
    if len(shapes) == 1:
        shape = shapes[0]
        if shape.ShapeType == "Wire":
            return shape
        if shape.ShapeType == "Edge":
            return Part.Wire([shape])
        if shape.ShapeType in ("Face", "Shell", "Solid", "CompSolid"):
            raise ValueError("Select a wire or boundary edges, not a face or solid.")
        if len(shape.Wires) == 1 and len(shape.Wires[0].Edges) == len(shape.Edges):
            return shape.Wires[0]
    edges = []
    for shape in shapes:
        if shape.ShapeType not in ("Wire", "Edge", "Compound"):
            raise ValueError("Profile must contain curves only: " + obj.Label)
        if shape.Faces:
            raise ValueError("Select boundary edges rather than the whole solid.")
        edges.extend(shape.Edges)
    if not edges:
        raise ValueError("Profile has no usable edges: " + obj.Label)
    groups = Part.sortEdges(edges)
    if len(groups) != 1:
        raise ValueError("Each section must be a single connected wire: " + obj.Label)
    wire = Part.Wire(groups[0])
    if wire.isNull() or not wire.isValid() or len(wire.Edges) != len(edges):
        raise ValueError("Invalid or branched profile: " + obj.Label)
    return wire


def connected_edge_names(obj, seed, tolerance=1e-6):
    """Return one connected component of source edges, including the clicked edge.

    Connection is through endpoints only; crossings of curve interiors do not
    join chains. Disconnected sketch contours are deliberately not included.
    """
    if not seed.startswith("Edge") or not seed[4:].isdigit():
        return [seed]
    edges=obj.Shape.Edges
    index=int(seed[4:])-1
    if not 0<=index<len(edges):
        raise ValueError("Selected edge no longer exists.")
    points=[[v.Point for v in e.Vertexes] for e in edges]
    visited={index}; pending=[index]
    while pending:
        i=pending.pop()
        for j,ends in enumerate(points):
            if j in visited:continue
            if any((a-b).Length<=tolerance for a in points[i] for b in ends):
                visited.add(j);pending.append(j)
    # Retain the picked edge as the first reference; wire construction
    # itself uses OCC edge sorting.
    return [seed]+["Edge"+str(i+1) for i in sorted(visited) if i!=index]


def profile_edge_names(obj,seed):
    """Expand wire chains or only the selected naked loop of a surface."""
    if obj.Shape.Faces:
        from .patch import boundary_chain
        return boundary_chain(obj,seed)
    return connected_edge_names(obj,seed)


def _straight_g1_bridge(wires,profiles,start_spec,end_spec):
    """Use an exact extruded skin for matching translated end sections when
    both support tangent fields agree with the translation. This avoids
    unnecessary C0 NURBS knots on a gap in an otherwise continuous sweep."""
    import math
    from .end_conditions import EndCondition,unit,sample_wire,distance
    from .segments import translated_vector
    if len(wires)!=2 or wires[0].isClosed():return None
    if any(s[0] not in ("Free","Tangent to Face") or abs(s[1]-1.)>1e-10 for s in (start_spec,end_spec)):return None
    if not any(s[0]=="Tangent to Face" for s in (start_spec,end_spec)):return None
    try:
        v=translated_vector(wires[0],wires[1],1e-6)
        for k,spec in enumerate((start_spec,end_spec)):
            if spec[0]=="Free":continue
            condition=EndCondition(*spec,wires[k],wires[1-k],profiles[k][0])
            desired=unit(v if k==0 else -v)
            for e in wires[k].Edges:
                for i in range(1,32):
                    t=e.FirstParameter+(e.LastParameter-e.FirstParameter)*i/32
                    if condition.direction(e.valueAt(t),e.tangentAt(t)).dot(desired)<math.cos(math.radians(.05)):
                        return None
        shape=wires[0].extrude(v)
        if shape.isNull() or not shape.isValid() or not shape.Faces or shape.Solids:return None
        if max(distance(p,shape) for p in sample_wire(wires[1],33))>1e-6:return None
        if shape.check(True):return None
        return shape
    except Exception:
        return None


def build_surface(profiles, ruled=False, closed=False, max_degree=5,
                  start_spec=("Free",1.0,0.0,None), end_spec=("Free",1.0,0.0,None),
                  span_modes=(),g1_transitions=True,method_report=None,rails=()):
    """Return a non-solid loft in the order of the provided references."""
    if len(profiles) < 2:
        raise ValueError("Select at least two profiles.")
    if closed and len(profiles) < 3:
        raise ValueError("Closed loft requires at least three profiles.")
    if not 2 <= int(max_degree) <= 14:
        raise ValueError("Maximum degree must be between 2 and 14.")
    seen = {}
    wires = []
    for obj, names in profiles:
        if obj is None:
            raise ValueError("A source profile has been deleted.")
        refs=set(n for n in names if n) or {""}
        used=seen.setdefault(obj.Name,set())
        if used and ("" in used or "" in refs or used.intersection(refs)):
            raise ValueError("Profiles must not reuse the same source edge or whole object.")
        used.update(refs)
        wire = profile_wire(obj, names)
        if wire.isNull() or not wire.isValid():
            raise ValueError("Invalid profile: " + obj.Label)
        wires.append(wire)
    if len({wire.isClosed() for wire in wires}) != 1:
        raise ValueError("Do not mix open and closed profiles.")
    if rails and any(rails):
        from .rail_loft import guided_loft,rail_wire
        if len(rails)!=2 or not all(rails) or len(profiles)!=2:
            raise ValueError("Rail loft needs exactly two profiles and two rails.")
        if ruled or closed or "Ruled" in span_modes or start_spec[0]!="Free" or end_spec[0]!="Free":
            raise ValueError("Rail loft requires Smooth, open loft and Free start/end conditions.")
        if not 2<=int(max_degree)<=14:
            raise ValueError("Maximum degree must be between 2 and 14.")
        result=guided_loft(wires,
                           [rail_wire(r) for r in rails],max_degree)
        if method_report is not None:method_report.append("Two-rail guided loft (sampled boundary fit ≤ 0.00001 mm)")
        return result
    if (not ruled and not closed and "Ruled" not in span_modes and len(wires)==2
            and profiles[0][0]==profiles[1][0]):
        bridge=_straight_g1_bridge(wires,profiles,start_spec,end_spec)
        if bridge is not None:
            if method_report is not None:method_report.append("Exact tangent bridge")
            return bridge
    if method_report is not None:method_report.append("Native Loft")
    if not ruled and not closed:
        from .extension_skin import eligible as extension_eligible,matched_extension
        modes=list(span_modes) or ["Smooth"]*(len(wires)-1)
        if len(modes)==len(wires)-1 and all(m in SPAN_MODES for m in modes):
            if extension_eligible(wires,profiles,modes,start_spec,end_spec,max_degree,g1_transitions):
                try:
                    shape=matched_extension(wires,profiles,modes,start_spec,end_spec,int(max_degree))
                    if method_report is not None:method_report[0]="Matched extension (sampled section fit ≤ 0.00005 mm)"
                    return shape
                except NotImplementedError:
                    # A varying support field uses the existing native
                    # constrained loft, with its own verified G1 end test.
                    pass

    if not ruled and not closed and span_modes:
        if len(span_modes)!=len(wires)-1 or any(m not in SPAN_MODES for m in span_modes):
            raise ValueError("There must be one Smooth/Ruled setting for every profile pair.")
        if "Ruled" in span_modes:
            # Outer conditions are governed by the outer ruled spans. The
            # editable conditions remain active where the outer span is Smooth.
            from .smooth_skin import eligible
            if method_report is not None:
                method_report[0]=("Matched skin (sampled section fit ≤ 0.00005 mm)"
                                  if eligible(wires,span_modes,g1_transitions) else "Mixed native Loft")
            return mixed_loft(wires,profiles,span_modes,max_degree,start_spec,end_spec,g1_transitions)
    shape = Part.makeLoft(wires, False, bool(ruled), bool(closed), int(max_degree))
    if start_spec[0] != "Free" or end_spec[0] != "Free":
        if ruled or closed:
            raise ValueError("End conditions require a smooth, non-closed loft.")
        shape = constrained_loft(shape, wires, profiles, start_spec, end_spec, int(max_degree))
    if shape.isNull() or not shape.Faces or shape.Solids or not shape.isValid():
        raise ValueError("The loft failed to create a valid surface.")
    return shape


class SurfaceLoft:
    """Persistent FeaturePython proxy. Source references are saved in FCStd."""
    def __init__(self, obj):
        obj.addProperty("App::PropertyLinkSubList", "Profiles", "Loft",
                        "Ordered source wires or edge groups.")
        obj.addProperty("App::PropertyBool", "Ruled", "Loft",
                        "Use straight transitions between sections.")
        obj.addProperty("App::PropertyBool", "ClosedLoft", "Loft",
                        "Connect the last section back to the first.")
        obj.addProperty("App::PropertyIntegerConstraint", "MaxDegree", "Loft",
                        "Maximum approximation degree for the smooth loft.")
        obj.MaxDegree = (5, 2, 14, 1)
        obj.addProperty("App::PropertyString", "StatusMessage", "Loft",
                        "Last modelling result.")
        obj.setEditorMode("StatusMessage", 1)
        self.add_profile_group_property(obj)
        self.add_end_properties(obj)
        self.add_span_properties(obj)
        self.add_method_property(obj)
        self.add_rail_properties(obj)
        obj.Proxy = self

    @staticmethod
    def add_profile_group_property(obj):
        if "ProfileGroupSizes" not in obj.PropertiesList:
            obj.addProperty("App::PropertyIntegerList","ProfileGroupSizes","Loft",
                            "Number of linked subelements in each ordered profile (internal).")
            obj.ProfileGroupSizes=[]
            obj.setEditorMode("ProfileGroupSizes",2)

    @staticmethod
    def add_end_properties(obj):
        for prefix in ("Start", "End"):
            if prefix+"Condition" not in obj.PropertiesList:
                obj.addProperty("App::PropertyEnumeration", prefix+"Condition", "End Conditions",
                                "Boundary condition at this end.")
                setattr(obj, prefix+"Condition", list(CONDITIONS))
                setattr(obj, prefix+"Condition", "Free")
                obj.addProperty("App::PropertyFloatConstraint", prefix+"Magnitude", "End Conditions",
                                "Relative strength of endpoint derivative.")
                setattr(obj, prefix+"Magnitude", (1.0,0.01,100.0,0.1))
                obj.addProperty("App::PropertyFloatConstraint", prefix+"Angle", "End Conditions",
                                "Direction angle from the profile normal (degrees).")
                setattr(obj, prefix+"Angle", (0.0,-89.0,89.0,1.0))
                obj.addProperty("App::PropertyLinkSub", prefix+"Face", "End Conditions",
                                "Optional supporting face for tangent or perpendicular condition.")

    @staticmethod
    def add_span_properties(obj):
        if "SpanModes" not in obj.PropertiesList:
            obj.addProperty("App::PropertyStringList","SpanModes","Loft",
                            "One Smooth/Ruled setting per adjacent profile pair. Empty uses the original smooth loft.")
            obj.SpanModes=[]
        if "G1Transitions" not in obj.PropertiesList:
            obj.addProperty("App::PropertyBool","G1Transitions","Loft",
                            "Match tangent planes where a ruled span meets a smooth span.")
            obj.G1Transitions=True

    @staticmethod
    def add_method_property(obj):
        if "GeometryMethod" not in obj.PropertiesList:
            obj.addProperty("App::PropertyString","GeometryMethod","Loft","Geometry algorithm and nominal section fit tolerance.")
            obj.setEditorMode("GeometryMethod",1)

    @staticmethod
    def add_rail_properties(obj):
        for name in ("Rail1","Rail2"):
            if name not in obj.PropertiesList:
                obj.addProperty("App::PropertyLinkSubList",name,"Loft Rails",
                                "Open rail chain linking corresponding section endpoints.")
                setattr(obj,name,[])

    def onDocumentRestored(self, obj):
        self.add_profile_group_property(obj)
        self.add_end_properties(obj)
        self.add_span_properties(obj)
        self.add_method_property(obj)
        self.add_rail_properties(obj)

    def execute(self, obj):
        try:
            method=[]
            result = build_surface(get_profile_refs(obj), obj.Ruled, obj.ClosedLoft,
                                   obj.MaxDegree,
                                   (str(obj.StartCondition),obj.StartMagnitude,obj.StartAngle,obj.StartFace),
                                   (str(obj.EndCondition),obj.EndMagnitude,obj.EndAngle,obj.EndFace),
                                   obj.SpanModes,obj.G1Transitions,method,(obj.Rail1,obj.Rail2))
            obj.GeometryMethod=method[0]
            obj.Shape = result
            obj.StatusMessage = "OK"
        except Exception as exc:
            # Never leave a stale surface visible when a dependency is invalid.
            obj.Shape = Part.Shape()
            obj.GeometryMethod=""
            obj.StatusMessage = str(exc)
            raise RuntimeError("Campsmith Surface Loft: " + str(exc)) from exc

    def dumps(self):
        return None

    def loads(self, state):
        pass


def normalize_refs(profiles):
    """LinkSubList requires an empty-string subelement for whole objects."""
    return [(obj, list(names) or [""]) for obj, names in profiles]


def set_profile_refs(obj,profiles):
    """Preserve independent ordered sections even when FreeCAD merges adjacent
    LinkSubList entries with the same source. Keep actual subelement links for
    dependency tracking and topological name updates."""
    refs=normalize_refs(profiles)
    obj.Profiles=refs
    obj.ProfileGroupSizes=[len(names) for _,names in refs] if len({o.Name for o,_ in refs})<len(refs) else []


def get_profile_refs(obj):
    sizes=list(getattr(obj,"ProfileGroupSizes",[]))
    if not sizes:
        return [(o,list(names)) for o,names in obj.Profiles]
    flat=[(o,n) for o,names in obj.Profiles for n in (names or [""])]
    if any(n<1 for n in sizes) or sum(sizes)!=len(flat):
        raise ValueError("Profile links changed; reselect the loft profiles.")
    refs=[];offset=0
    for size in sizes:
        group=flat[offset:offset+size];offset+=size
        if any(o!=group[0][0] for o,n in group):
            raise ValueError("Profile links changed; reselect the loft profiles.")
        refs.append((group[0][0],[n for o,n in group]))
    return refs


def create_loft(doc, profiles=(), rails=()):
    obj = doc.addObject("Part::FeaturePython", "CampsmithLoft")
    obj.Label = "Surface Loft"
    SurfaceLoft(obj)
    set_profile_refs(obj,profiles)
    if rails:
        obj.Rail1=normalize_refs(rails[0]);obj.Rail2=normalize_refs(rails[1])
    return obj

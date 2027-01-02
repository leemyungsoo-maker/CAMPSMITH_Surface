# SPDX-License-Identifier: LGPL-2.1-or-later
"""Inspect BRep geometry and freeze verified surfaces or solids as unlinked Part::Features."""
import math
from dataclasses import dataclass
import Part

from .loft import _world_shape

G1_ANGLE = 0.5


@dataclass
class GeometryReport:
    kind: str
    solids: int
    shells: int
    faces: int
    free_edges: int
    nonmanifold_edges: int
    tangent_edges: int
    tangent_breaks: int
    unchecked_edges: int
    volume: float
    break_names: tuple = ()
    unchecked_names: tuple = ()

    @property
    def can_copy(self):
        return self.kind in ("Solid", "Multi-solid", "Surface")

    def summary(self):
        lines = [
            "Geometry check passed (BRep + BOPCheck).",
            "{} — {} face(s), {} shell(s), {} solid(s).".format(
                self.kind, self.faces, self.shells, self.solids),
            "Free edges: {} | Non-manifold edges: {}".format(
                self.free_edges, self.nonmanifold_edges),
        ]
        if self.kind == "Surface":
            lines.append("Shared edges (sampled): G1 within {:.1f}°: {} | "
                         "Tangent breaks: {} | Unchecked: {}".format(
                             G1_ANGLE, self.tangent_edges, self.tangent_breaks, self.unchecked_edges))
            for label, names in (("Tangent breaks", self.break_names), ("Unchecked", self.unchecked_names)):
                if names:
                    text = ", ".join(names[:12])
                    if len(names) > 12:
                        text += " (+{} more)".format(len(names)-12)
                    lines.append(label + ": " + text)
        if self.kind in ("Solid", "Multi-solid"):
            lines.append("Volume: {:.6g} mm³".format(self.volume))
        elif self.kind == "Surface":
            lines.append("Open surface boundaries are not errors.")
        return "\n".join(lines)


def _leaves(shape):
    if shape.ShapeType in ("Compound", "CompSolid"):
        for child in shape.childShapes():
            yield from _leaves(child)
    else:
        yield shape


def _normal(face, point):
    surface = face.Surface
    n = face.normalAt(*surface.parameter(point))
    if n.Length < 1e-12:
        raise ValueError("Undefined surface normal.")
    return n / n.Length


def _edge_angle(edge, faces):
    angle = 0.
    for f in (.1, .5, .9):
        p = edge.valueAt(edge.FirstParameter + f*(edge.LastParameter-edge.FirstParameter))
        a,b = [_normal(face,p) for face in faces]
        # G1 is tangent-plane agreement, not the orientation of the normal.
        cosine = min(1., max(0., abs(a.dot(b))))
        angle = max(angle, math.degrees(math.acos(cosine)))
    return angle


def inspect_geometry(shape):
    """Return a detailed OCCT check result and sampled topology diagnostics.

    Open edges on surfaces and sharp edges are informational. Geometry
    validity and non-manifold topology are checked without repairing the shape.
    """
    if shape.isNull() or not shape.Faces:
        raise ValueError("Select a solid or surface object, not an empty object or curve.")
    leaves = list(_leaves(shape))
    if not leaves:
        raise ValueError("The source contains no geometry.")
    pure_solid = all(s.ShapeType == "Solid" for s in leaves)
    pure_surface = all(s.ShapeType in ("Face", "Shell") for s in leaves)
    if not pure_solid and not pure_surface:
        raise ValueError("Select a solid or surface-only object without loose curves or mixed solid/surface geometry.")
    # Check both even when the basic validity test fails, to report the
    # native diagnostic where possible.
    valid = shape.isValid()
    try:
        details = shape.check(True)
        if details:
            raise ValueError(str(details))
    except Exception as exc:
        raise ValueError("Geometry check failed (BRep/BOPCheck): " + str(exc)) from exc
    if not valid:
        raise ValueError("Geometry check failed: invalid BRep.")
    free = nonmanifold = tangent = breaks = unchecked = 0
    break_names, unchecked_names = [], []
    for i, edge in enumerate(shape.Edges, 1):
        if edge.Degenerated:
            continue
        adjacent = shape.ancestorsOfType(edge, Part.Face)
        incidences = sum(2 if edge.isSeam(face) else 1 for face in adjacent)
        if incidences == 1:
            free += 1
        elif incidences != 2:
            nonmanifold += 1
        elif pure_surface and len(adjacent) == 2:
            try:
                if _edge_angle(edge, adjacent) <= G1_ANGLE:
                    tangent += 1
                else:
                    breaks += 1
                    break_names.append("Edge{}".format(i))
            except Exception:
                unchecked += 1
                unchecked_names.append("Edge{}".format(i))
    if nonmanifold:
        raise ValueError("Geometry check failed: {} non-manifold edge(s).".format(nonmanifold))
    if pure_solid:
        if free or not all(s.isClosed() and s.Volume>0 and math.isfinite(s.Volume) for s in leaves):
            raise ValueError("Geometry check failed: solid is open, has zero volume or has reversed orientation.")
        kind = "Solid" if len(leaves) == 1 else "Multi-solid"
    else:
        kind = "Surface"
    return GeometryReport(kind, len(shape.Solids), len(shape.Shells), len(shape.Faces),
                          free, nonmanifold, tangent, breaks, unchecked,
                          shape.Volume if pure_solid else 0., tuple(break_names), tuple(unchecked_names))


def check_source(doc, source):
    if not source or source.Document != doc or not hasattr(source,"Shape"):
        raise ValueError("Select one solid or surface object in this document.")
    doc.recompute()
    if not source.isValid():
        raise ValueError("Source feature has an error. " + str(source.getStatusString()))
    # Work on an actual deep copy in world coordinates. No healing,
    # refinement or other geometry changes are performed.
    shape = _world_shape(source, "").copy(True, False)
    report = inspect_geometry(shape)
    if report.kind == "Solid":
        # A compound containing a single solid is still one solid; extract
        # the native Solid so downstream Part commands see a true solid.
        shape = shape if shape.ShapeType == "Solid" else shape.Solids[0].copy(True, False)
    return shape, report


def create_checked_copy(doc, source):
    """Recheck the current source and create an independent BRep snapshot.

    All supported valid surface and solid geometry can be copied. The caller
    controls transactions and visibility; inspection alone uses check_source.
    """
    shape, report = check_source(doc, source)
    if not report.can_copy:
        raise ValueError("The geometry is not eligible for copying.")
    name = {"Solid": "CheckedSolid", "Multi-solid": "CheckedCompound",
            "Surface": "CheckedSurface"}[report.kind]
    obj = doc.addObject("Part::Feature", name)
    try:
        obj.Label = source.Label + " (Checked Copy)"
        obj.Shape = shape
        doc.recompute()
        if (obj.OutList or obj.InList or obj.Shape.ShapeType != shape.ShapeType or
            obj.Shape.isNull() or not obj.Shape.isValid() or not obj.isValid()):
            raise ValueError("The independent geometry copy could not be created.")
        return obj, report
    except Exception:
        doc.removeObject(obj.Name)
        raise

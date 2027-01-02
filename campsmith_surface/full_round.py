# SPDX-License-Identifier: LGPL-2.1-or-later
"""Constant-radius full rounds through FreeCAD's native OCCT bindings.

Three-face tangent-circle sizing is informed by MitCad's MIT-licensed
geometry/src/full_round.cpp; see THIRD_PARTY_NOTICES.md. The topology
construction and checks here are independent FreeCAD Python implementations.
"""
import math
import FreeCAD as App
import Part

V = App.Vector
RADIUS_TOL = 1e-5  # absolute mm; do not silently shrink a full round
CONTACT_TOL = 1e-6
G1_COS = math.cos(math.radians(0.5))


def _same(a, b):
    return a.isSame(b)


def _single_body(shape):
    bodies = shape.Solids or shape.Shells
    if len(bodies) != 1 or len(bodies[0].Faces) != len(shape.Faces) or len(bodies[0].Edges) != len(shape.Edges):
        raise ValueError("Full Round requires one solid or connected shell without separate geometry.")
    return bodies[0]


def _selected_faces(source, names):
    if source.isNull() or not source.isValid():
        raise ValueError("Select a valid solid or stitched surface shell.")
    _single_body(source)
    names = list(dict.fromkeys(names))
    if len(names) != 2:
        raise ValueError("Full Round: select the two opposite edges of the middle face.")
    edges = []
    adjacent = []
    for name in names:
        if not name.startswith("Edge") or not name[4:].isdigit():
            raise ValueError("Full Round requires edges, not faces or vertices.")
        i = int(name[4:]) - 1
        if not 0 <= i < len(source.Edges):
            raise ValueError("Missing Full Round edge: " + name)
        e = source.Edges[i]
        faces = source.ancestorsOfType(e, Part.Face)
        if len(faces) != 2 or any(e.isSeam(f) for f in faces):
            raise ValueError("Each Full Round edge must join two distinct faces.")
        edges.append(e)
        adjacent.append(faces)
    if any(_same(a, b) or (a.Point-b.Point).Length < CONTACT_TOL
           for a in edges[0].Vertexes for b in edges[1].Vertexes):
        raise ValueError("Select opposite edges of the middle face, not edges meeting at a corner.")
    common = [f for f in adjacent[0] if any(_same(f, g) for g in adjacent[1])]
    if len(common) != 1:
        raise ValueError("The two edges must share exactly one middle face.")
    middle = common[0]
    sides = [next(f for f in pair if not _same(f, middle)) for pair in adjacent]
    if _same(*sides):
        raise ValueError("Full Round requires three distinct adjoining faces.")
    return edges, middle, sides


def _unit(v):
    if v.Length < 1e-12:
        raise ValueError("Degenerate Full Round section.")
    return v / v.Length


def _det(rows):
    a, b, c = (V(*r) for r in rows)
    return a.dot(b.cross(c))


def _solve(rows, rhs):
    det = _det(rows)
    if abs(det) < 1e-12:
        raise ValueError("The three faces do not define a tangent circle.")
    cols = []
    for j in range(3):
        replaced = [tuple(rhs[i] if k == j else row[k] for k in range(3))
                    for i, row in enumerate(rows)]
        cols.append(_det(replaced) / det)
    return cols


def _tangent_plane(face, point):
    # Surface.parameter works on the untrimmed analytic or spline support;
    # the final contacts are independently checked against the trimmed face.
    uv = face.Surface.parameter(point)
    p = face.Surface.value(*uv)
    n = _unit(face.normalAt(*uv))
    return p, n


def _section_circle(at, tangent, faces, guesses):
    t = _unit(tangent)
    axis = min((V(1, 0, 0), V(0, 1, 0), V(0, 0, 1)), key=lambda a: abs(t.dot(a)))
    u = _unit(t.cross(axis))
    v = _unit(t.cross(u))
    for _ in range(60):
        planes = [_tangent_plane(f, p) for f, p in zip(faces, guesses)]
        # Outward-oriented face normals: signed radius is positive for a
        # convex removal and negative for a concave addition.
        rows = [(n.dot(u), n.dot(v), 1.) for p, n in planes]
        rhs = [n.dot(p-at) for p, n in planes]
        x, y, radius = _solve(rows, rhs)
        if not math.isfinite(radius) or abs(radius) < RADIUS_TOL:
            raise ValueError("No positive-sized Full Round fits the three faces.")
        center = at + u*x + v*y
        contacts = [center+n*radius for p, n in planes]
        if max((q-p).Length for q, (p, n) in zip(contacts, planes)) <= CONTACT_TOL:
            # Require a genuine circular section, not an oblique projection.
            if max(abs(t.dot(q-at)) for q in contacts) > RADIUS_TOL:
                raise ValueError("The three faces twist across the Full Round section.")
            return radius, contacts
        guesses = contacts
    raise ValueError("The three-face tangent circle did not converge.")


def _closest(point, edge):
    dist, pairs, _ = Part.Vertex(point).distToShape(edge)
    if not pairs:
        raise ValueError("Cannot locate the opposite Full Round edge.")
    return pairs[0][1]


def _size(edges, middle, sides):
    radii, middle_contacts = [], []
    for i, edge in enumerate(edges):
        for fraction in (.05, .25, .5, .75, .95):
            parameter = edge.FirstParameter + fraction*(edge.LastParameter-edge.FirstParameter)
            at = edge.valueAt(parameter)
            other = _closest(at, edges[1-i])
            radius, contacts = _section_circle(
                at, edge.tangentAt(parameter), [middle, sides[i], sides[1-i]],
                [at, at, other])
            radii.append(radius)
            if fraction == .5:
                middle_contacts.append(contacts[0])
                for side, q in zip((sides[i], sides[1-i]), contacts[1:]):
                    if not side.isInside(q, RADIUS_TOL, True):
                        raise ValueError("Full Round contact lies outside an adjoining face.")
    if max(radii)-min(radii) > RADIUS_TOL:
        raise ValueError("Full Round radius varies along the edges (%.6g to %.6g mm). "
                         "Tapered or twisting faces are not supported."
                         % (min(abs(r) for r in radii), max(abs(r) for r in radii)))
    for p in middle_contacts:
        if not middle.isInside(p, RADIUS_TOL, False):
            raise ValueError("The tangent circle does not touch the interior of the middle face.")
    radius = sum(radii) / len(radii)
    return abs(radius), radius > 0


def _area_overlap(a, b):
    if a.isSame(b):
        return a.Area
    return a.common(b).Area


def _area_tol(face):
    return max(1e-10, min(1e-6, face.Area*1e-9))


def _matching_faces(face, candidates):
    return [f for f in candidates if _area_overlap(face, f) > _area_tol(face)]


def _new_faces(source, result):
    return [f for f in result.Faces if not any(
        _area_overlap(o, f) > _area_tol(f) for o in source.Faces)]


def _g1(edge, a, b):
    for fraction in (.1, .3, .5, .7, .9):
        p = edge.valueAt(edge.FirstParameter + fraction*(edge.LastParameter-edge.FirstParameter))
        n1, n2 = (_tangent_plane(f, p)[1] for f in (a, b))
        if abs(n1.dot(n2)) < G1_COS:
            raise ValueError("Full Round failed the G1 tangency check.")


def _verify(source, result, middle, sides):
    if result.isNull() or not result.isValid() or len(result.Solids) != len(source.Solids):
        raise ValueError("Full Round did not create a valid shape of the original type.")
    result = _single_body(result)
    if not source.Solids:
        from .stitch import _inspect_shell
        if len(result.Shells) != 1:
            raise ValueError("Full Round did not preserve a connected shell.")
        _inspect_shell(result.Shells[0], len(result.Faces))
    if any(_area_overlap(middle, f) > _area_tol(middle) for f in result.Faces):
        raise ValueError("The middle face was not completely rounded away.")
    # Verify that the new rounding touches both supporting faces smoothly,
    # and that any seam between the new rounding faces is also tangent.
    new = _new_faces(source, result)
    side_faces = [_matching_faces(s, result.Faces) for s in sides]
    if not new or not all(side_faces):
        raise ValueError("Full Round did not preserve both adjoining faces.")
    touched = [False, False]
    graph = [set() for _ in new]
    for edge in result.Edges:
        adjacent = result.ancestorsOfType(edge, Part.Face)
        if len(adjacent) != 2:
            continue
        indices = [i for i, f in enumerate(new) if any(_same(f, a) for a in adjacent)]
        if len(indices) == 2:
            _g1(edge, *adjacent)
            i, j = indices
            graph[i].add(j)
            graph[j].add(i)
        elif len(indices) == 1:
            for i, fs in enumerate(side_faces):
                if any(_same(f, a) for f in fs for a in adjacent):
                    _g1(edge, *adjacent)
                    touched[i] = True
    if not all(touched):
        raise ValueError("The new rounding does not join both side faces.")
    seen = {0}
    pending = [0]
    while pending:
        for i in graph[pending.pop()] - seen:
            seen.add(i)
            pending.append(i)
    if len(seen) != len(new):
        raise ValueError("The rounding faces do not form a connected blend.")
    result.check(True)
    return result


def _shell_join(source, middle, sides, separate):
    from .stitch import stitch_shapes
    kept = []
    for face in source.Faces:
        if _same(face, middle):
            continue
        index = next((i for i, side in enumerate(sides) if _same(face, side)), None)
        if index is not None:
            faces = _matching_faces(face, separate[index].Faces)
            if not faces:
                raise ValueError("Cannot identify a trimmed side face.")
            kept.extend(faces)
        else:
            # Don't reinsert an unrelated face which the kernel trimmed.
            for partial in separate:
                if abs(sum(_area_overlap(face, f) for f in partial.Faces)-face.Area) > _area_tol(face):
                    raise ValueError("Full Round alters additional shell faces; cannot combine the two rounds.")
            kept.append(face)
    for partial in separate:
        kept.extend(_new_faces(source, partial))
    shape, _, _ = stitch_shapes(kept, RADIUS_TOL)
    return shape


def full_round_shape(source, names):
    """Return (shape, automatic radius in mm); preserve the exact radius."""
    edges, middle, sides = _selected_faces(source, names)
    radius, convex = _size(edges, middle, sides)
    try:
        result = source.makeFillet(radius, edges)
        return _verify(source, result, middle, sides), radius
    except Exception:
        if convex and source.Solids:
            try:
                from .full_round_rim import capsule_rim
                return capsule_rim(source, middle, radius), radius
            except Exception:
                pass  # Not a verified analytic rim; retain the general fallback.
        # OCCT can reject the simultaneous exact-limit fillets. Construct
        # each fillet individually at the exact same radius, then combine.
        # Never shrink the radius to leave a thin remnant of the middle face.
        try:
            separate = [source.makeFillet(radius, [edge]) for edge in edges]
            if not all(s.isValid() and len(s.Solids) == len(source.Solids) for s in separate):
                raise ValueError("An individual rounding is invalid.")
            if source.Solids:
                for partial in separate:
                    delta = source.Volume-partial.Volume
                    if (convex and delta <= 0) or (not convex and delta >= 0):
                        raise ValueError("Unexpected material side for Full Round.")
                    unexpected = partial.cut(source) if convex else source.cut(partial)
                    if abs(unexpected.Volume) > max(1e-8, source.Volume*1e-9):
                        raise ValueError("The fillet changes material on both sides of the source.")
                result = separate[0].common(separate[1]) if convex else separate[0].fuse(separate[1])
            else:
                result = _shell_join(source, middle, sides, separate)
            refined = result.removeSplitter()
            # Refinement may merge the two tangent quarters into one face.
            result = _verify(source, refined, middle, sides)
            return result, radius
        except Exception as exc:
            raise ValueError("Full Round could not replace the middle face at R%.6g mm. %s"
                             % (radius, exc)) from exc

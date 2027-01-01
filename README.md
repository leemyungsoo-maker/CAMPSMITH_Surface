# Campsmith Surface

Experimental FreeCAD-native parametric surface modelling workbench by CAMPSMITH LAB.

Version 0.3.0 — Mixed ruled/smooth Loft spans, G1 junctions and Chain Selection.

## Install

In Addon Manager preferences, add the custom repository
https://github.com/leemyungsoo-maker/CAMPSMITH_Surface with branch `main`.
Alternatively, download the ZIP from GitHub and extract the workbench folder into FreeCAD's user Mod folder (on Windows, normally
`%APPDATA%\FreeCAD\Mod\CAMPSMITH_Surface`). Keep InitGui.py, package.xml and
the campsmith_surface directory immediately inside that folder. Restart FreeCAD
and select **Campsmith Surface** from the workbench selector.

## Loft

1. Create two or more sketches or wire objects on separate planes.
2. Select them in the order the surface should pass through them (Ctrl-click).
3. In Campsmith Surface, click **Loft**.
4. Add or remove profiles, change their order, or choose Ruled surface.
5. Confirm the preview, click OK. The resulting open shell has no end caps.
6. Double-click Surface Loft in the tree to change its parameters, or edit the
   source sketches and recompute.

Closed planar profiles and open wire profiles are supported, but cannot be
mixed in one operation. Each profile must be one connected wire; select edges
from one source object for a section. Use a different source object per section.
Closed loft joins the final section back to the first; it needs at least three
sections. The input curves remain visible and can be hidden manually.

### Chain Selection

On by default. In the 3D view, click one edge of a sketch or wire; all
edges connected to the picked edge at their endpoints are used for the
profile. Disconnected loops in the same sketch are not included. With the
task panel open, clicking a new edge adds its connected profile directly.
With Chain Selection off, select individual edges and click Add selection.
The preference applies to new picks; existing profiles are not retroactively
changed. Solid/surface edges are not expanded automatically into branched
networks. For those, select the required edges manually.

### Mixed ruled/smooth spans

The **Span Type** table assigns a type to each consecutive profile pair.
Smooth runs share a single loft; Ruled intervals are built with straight
generators and then sewn to their neighbors. For example, for slot, slot,
circle, circle:

| Profiles | Type |
|---|---|
| 1 → 2 | Ruled |
| 2 → 3 | Smooth |
| 3 → 4 | Ruled |

Leave **G1 at ruled/smooth junctions** enabled (default). The transition
then matches the tangent planes on the neighboring ruled intervals.
Automatic G1 currently requires the two profiles of each adjacent ruled
interval to be identical up to a translation. This includes normal
extrusions and oblique translations; a tapered, scaled or twisted ruled
span is rejected when automatic G1 is requested. Switch G1 off to permit
such spans without a continuity guarantee. The end condition is governed
by the ruled span where the outermost span is Ruled. Global Ruled surface
and Closed loft controls use the original behavior and disable the Span
Type table.

### Start and End Conditions

Each end is independently configurable:

- **Free**: unchanged native FreeCAD loft.
- **Direction**: leave a planar profile along its normal, with an optional
  Angle (signed tilt in degrees) and Magnitude (relative derivative strength).
- **Tangent to Face**: leave a support face in its tangent plane (G1).
- **Perpendicular to Face**: leave its normal, or the profile-plane normal
  if there is no support face.

For a face condition, select the support face in the 3D view and click
**Use selected face** in the corresponding Start or End group. A unique
adjacent face may be selected automatically; if two faces touch the edge,
select the intended one explicitly. For model edges the condition must
refer to a face containing the complete endpoint profile.

The algorithm modifies the native loft's NURBS endpoint derivatives; for
three or more sections, it uses local control-row adjustment and checks
that the original sections stay on the output. The direction check and
face continuity check use additional sampled points, with 0.5° angular
tolerance. Complex support surfaces or incompatible seams may be rejected
rather than silently returning an unconstrained result. Requires the
NumPy module included with normal FreeCAD distributions for varying
derivative fields. Smooth (G2) loft-to-face constraints, guides, point
profiles and explicit seam/matching controls are not implemented yet.
Ruled/closed lofts require Free ends.

## Blend Curve

Click **Blend Curve** and pick two edges near the intended endpoints,
or Ctrl-select the edges before running the command. Each connection has
its own settings:

- Position (0–1) along the edge, plus Other endpoint shortcut.
- Continuity: G0 Position, G1 Tangent (default), G2 Curvature or G3 Curvature rate.
- Magnitude (relative tangent size) and Reverse tangent.
- Live preview and transient endpoint markers; edit by double-clicking
  the feature in the tree.

Uses FreeCAD's Surface.BlendPoint/BlendCurve engine, not an external
application. Can join edges on the same or different source objects and
3D edges on different planes. Select specific edges, or a single-edge
curve feature. An output Blend Curve can be used as a curve profile by Loft.

Guide-rail support in Loft is a future feature.

## Testing

19 automated geometry/regression tests pass with the installed Linux
FreeCAD 1.0.0 engine. They include tangent/perpendicular face tests,
endpoint curvature tests, intermediate profile preservation, magnitude
changes, chain-selection isolation, mixed slot-to-circle lofts with exact
straight spans and sampled G1 joints, save/reload and migration from v0.1. The Qt panel interactions
were tested offscreen with real FreeCAD document objects and a mocked GUI.
Actual interaction in Windows FreeCAD 26.3 (including 3D picking and
markers) still needs verification.

## License

LGPL-2.1-or-later, consistent with CAMPSMITH SheetMetal. See the included license.

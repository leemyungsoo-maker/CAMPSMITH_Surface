# Campsmith Surface

Experimental FreeCAD-native parametric surface modelling workbench by CAMPSMITH LAB.

Version 0.5.0 — Stitch surfaces into one shell or automatically create a solid when closed.

## Install

In Addon Manager preferences, add the custom repository
https://github.com/leemyungsoo-maker/CAMPSMITH_Surface with branch `main`.
Alternatively, download the ZIP from GitHub and extract the workbench folder into FreeCAD's user Mod folder (on Windows, normally
`%APPDATA%\FreeCAD\Mod\CAMPSMITH_Surface`). Keep InitGui.py, package.xml and
the campsmith_surface directory immediately inside that folder. Restart FreeCAD
and select **Campsmith Surface** from the workbench selector.

## Create Sketch

Use **Create Sketch** in the Campsmith Surface toolbar. It opens the native
FreeCAD Sketcher command, including the normal plane/attachment selection.

## Loft

1. Create two or more sketches or wire objects on separate planes.
2. Select them in the order the surface should pass through them (Ctrl-click).
3. In Campsmith Surface, click **Loft**.
4. Add or remove profiles, change their order, or choose Ruled surface.
   The profile list and transient numbers in the 3D view match the Span Type table;
   numbers update on reordering and disappear when the task panel closes.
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

### Matched G1 transition for slot-to-circle

With G1 enabled, the four-profile Ruled–Smooth–Ruled case with tangent-connected,
closed, parallel-plane line/arc contours of different edge counts and normal
translated outer spans uses a new common-parameter skin (maximum degree ≥ 5).
The outer sections are straight translations, and the intermediate skin shares
compatible quintic spline bases. All horizontal and longitudinal patch seams are
checked at sampled points within 0.05°. The source profiles are fitted to a
**sampled absolute tolerance of 0.00005 mm**, not preserved as exact analytic
edges; the current geometry method is visible in the preview and Properties.
Other Loft configurations retain the original algorithm. This is experimental,
not a universal guarantee of offsetability.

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

## Patch

1. Click **Patch** and select one closed boundary (or preselect its edges).
2. With Chain Selection on, clicking a naked shell edge selects only its
   connected free-boundary loop, not the other end or internal seams.
3. Choose **G0 Position**, **G1 Tangent** or **G2 Curvature** and inspect the
   preview. G0 planar loops use exact planar faces; nonplanar loops use native
   OCCT N-sided filling. G1/G2 require a unique adjacent supporting face for
   each selected edge and may fail for incompatible constraints. This version
   applies a single continuity setting to the loop; ambiguous support faces
   and inner holes are not yet supported.
4. For separate patches to combine using Stitch, leave **Join to source surface** off.
   Alternatively, to cap a Loft one end at a time, enable Join. The first Patch sews onto the Loft into an open shell; select
   the other end on that output and repeat Patch with Join enabled. The second
   Patch generates one solid when the shell is closed. Join hides the source
   on acceptance but retains its parametric reference.
5. Double-click the feature to edit. Select both cap faces of the closed solid
   and run FreeCAD's Part Thickness to create an open-ended hollow solid.

## Stitch

Select two or more existing surface or shell objects in the tree (Ctrl-click)
or click their faces in the 3D view, then run **Stitch**. Each pick represents
the **entire source object**, including every face of a Loft. For example,
select a Surface Loft and two independent Surface Patch features.

- The task panel lists editable sources and previews the result.
- An edge-connected, valid open result becomes a **Shell** and reports its
  remaining free edges. A completely closed, valid result automatically becomes
  a **Solid**. Disconnected, non-manifold or invalid joins are rejected.
- The default sewing tolerance is 0.0001 mm. Native sewing with existing
  tolerances is attempted first; the working tolerance is used only when it
  improves connectivity or closes remaining edges. The preview reports if a
  retry was used and the actual resulting maximum BRep tolerance. This is a
  kernel sewing tolerance, not a guaranteed dimensional gap limit.
- **Hide source surfaces after OK** is enabled by default. Sources remain
  parametric references; double-click Stitch to edit or recompute after a
  source changes. No source surfaces are deleted or moved.
- For Thickness, select both cap faces of the resulting solid and use the
  native **Part Thickness** operation. Stitch is a topological operation, not
  a G1/G2 surface-blending or arbitrary gap-filling tool.

### Check Thickness

The Loft task panel has a **Check Thickness** button and a signed thickness
field (default -1 mm). It creates temporary G0 patches, sews the ends into a
solid, removes both cap faces using the native Thickness operation, checks
for one valid solid, and separately runs the detailed BOP geometry check.
This does not add objects or alter the loft. A failure or detailed BOP error
is reported, not silently treated as a pass. It requires exactly two closed
end loops and is manually triggered to avoid expensive tests on every edit.

## Testing

29 automated geometry/regression tests pass with the installed Linux
FreeCAD 1.0.0 engine. They cover existing Loft and Blend Curve cases, exact
straight-span geometry within tolerance, source positions, G1 tangent planes,
Patch G0/G1/G2, save/reload, Stitch (separate caps, open/closed shells,
tolerance retries and invalid inputs) and Thickness. The release regression
for the reported slot–slot–circle–circle model requires the joined solid to
pass detailed BOP checking and checks native Thickness at -0.5, -1 and +1 mm.
All three offsets produce one valid solid by the basic OCCT check; the
detailed BOP check still reports GeomAbs_C0 errors on the generated offset
faces. This limitation is recorded, not a claim of manufacturing-ready
geometry. The ordinary cylindrical control passes both checks.

**Before every Loft release:** run all tests including
`tests/test_patch_thickness.py` and `tests/test_stitch.py`. If Thickness fails or a new detailed
BOP error appears, investigate before publishing and document any remaining
known limitation. For a custom model use Check Thickness in the Loft panel.

Run with FreeCAD Python and the workbench root on its import path:
```sh
python -m unittest discover -s tests -v
```
The Qt panel interactions and scene graph labels were tested offscreen
with real FreeCAD geometry and a mocked GUI. Actual toolbars, view picking,
and marker appearance in Windows FreeCAD 26.3 still need verification.

## License

LGPL-2.1-or-later, consistent with CAMPSMITH SheetMetal. See the included license.

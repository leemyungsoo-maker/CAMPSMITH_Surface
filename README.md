# Campsmith Surface

Experimental FreeCAD-native parametric surface modelling workbench by CAMPSMITH LAB.

Version 0.15.5 — Fairer all-G1 Boundary Surface fitting with strict boundary and BOP validation, inferred center guide for compatible symmetric loops, and a validated rounded-rectangle G1 Patch recovery. Improve feature editing by clearing viewport selection highlights without losing input references. Regression coverage includes stitched caps and subsequent positive/negative offsets and thickness.

Version 0.15.4 — Verified pcurve recovery for filled 3D Offset and open-shell Thickness, automatic Sweep direction from either open-path endpoint, exact multi-edge Patch preselection, and refined constrained graph fallback for compatible all-G1 Boundary Surface loops.

Version 0.15.3 — More accurate multi-edge G1 Boundary Surface filling, with independent geometry and BOP checks and bounded pcurve reconciliation after Stitch. Set continuity for selected boundary rows in one operation. Mirror multiple sources in one command into separate linked features. Includes tangent-chain Fillet selection and improved Full Round on eligible segmented circular rims.

Version 0.15.2 — Exact Full Round for verified constant-width capsule rims, including filled 3D Offset solids with spline/offset walls. Rebuild the complete lip with an analytic semicircular sweep at the computed radius and validate the solid and G1 seam continuity. Add exact concave plane/cylinder junction Fillet recovery and regression coverage for complex intersections.

Previous 0.15.1 — Center-normal Extrude from a closed nonplanar surface boundary, Fillet and Full Round normalization of reversed filled-offset solids, and an exact-radius, uniformly scaled numerical retry for Constant Radius Fillet. Recovered fillets must pass BRep and BOP checks at the original scale.

Previous 0.15.0 — Preselected geometry is registered automatically on command activation (Loft/Sweep preselection means profiles; path/rails are picked later). Curved-face center-normal Extrude with Reverse direction, partial Unstitch, automatic and manual Offset/Thickness previews with whole-source face display, projected-curve recovery across sewn face seams, Reflection/Zebra selection material handling, and red task-panel error messages.

Previous 0.14.0 — Exact Wrap Curve for cylindrical and normal straight-extruded surfaces, independently selectable Loft sections on the same source object, unified input selection, B-spline trimming and face/edge extrusion improvements, closed-path Sweep improvements, independent Offset and Thickness panels, separate Geometry Check and Copy actions, and refreshed command icons.

Previous 0.13.1 — higher-resolution Reflection and Zebra inspection (2048×2048 default maps, custom PNG/JPG maps up to 4096×4096, optional fine display mesh). Modeling commands remain unchanged.

Version 0.13.0 — directional extrusion of planar and nonplanar curves and surface edges, including trimmed/projected free boundaries; multiple independent projection curves and sketches, automatic sketch-normal direction fallback, and explicitly armed projection selection with separate curve/surface UI groups, a kept-regions-only Trim Surface preview, Unstitch for independently editable source-linked regions or faces, variable-section Surface Sweep, automatic-radius Full Round Fillet, Geometry Check & Copy, and Reflection / Zebra View.

Previous 0.12.0 — Internal Curves chain picking with live preview, multiple crossing tangent-connected full-chord profiles on circular or elliptic G0 rims, four-sided guided patches, Two-Rail Loft, Trim Surface and 3D Projected Curve. Retains the previous guided region solver, one-click G0/G1 controls, numbered boundaries and native Part Offset and Thickness.

## Install

In Addon Manager preferences, add the custom repository
https://github.com/leemyungsoo-maker/CAMPSMITH_Surface with branch `main`.
Alternatively, download the ZIP from GitHub and extract the workbench folder into FreeCAD's user Mod folder (on Windows, normally
`%APPDATA%\FreeCAD\Mod\CAMPSMITH_Surface`). Keep InitGui.py, package.xml and
the campsmith_surface directory immediately inside that folder. Restart FreeCAD
and select **Campsmith Surface** from the workbench selector.

## Unified input selection

The task panels for Trim Surface, Projected Curve, Loft, Extrude, Sweep,
Revolve, Boundary Surface, Patch, Stitch, Unstitch, Blend Curve, Mirror,
Fillet, Offset, Thickness and Wrap Curve use the same input-selection controls.

- Select compatible objects, edges, or faces before opening the command
  to register them automatically. All input buttons still start idle,
  including when there is no preselection. Existing features opened for
  editing keep their saved inputs and clear the tree/viewport selection highlight. After opening, select geometry and click
  the relevant input button, or click the button first to enter
  **Selecting...**, then pick the input.
- Loft and Sweep always interpret startup preselection as profiles. Rails,
  sweep path and optional guide are selected later with their own buttons.
  Boundary Surface startup picks are boundary inputs, not internal curves.
  Projection and Wrap distinguish compatible curves from faces; Trim
  registers an unambiguous source and explicitly selected datum cutter
  but leaves multiple possible source surfaces for explicit assignment.
- A normal successful click returns the button to its original label.
  Hold Ctrl while selecting to keep multi-input roles armed; click the
  active button again to finish. Selecting another input button cancels
  the previous role. Invalid or already registered inputs do not create
  duplicates or change another role.
- Multi-input lists append; single references (e.g. a direction, mirror
  plane, trim source, blend endpoint or one rail) are replaced. A rail,
  path or guide is one connected chain, which may have multiple edges.
  Only one input role is active at a time. Chain Selection expands picks
  and preserves the corresponding chain preview while that role is armed.
  The temporary result is unpickable during input selection so it does
  not intercept picks of overlapping source geometry; idle restores it.
- Trim keeps its separate region preview/list, and Projected Curve keeps
  its output-run Keep Point selection. Those output selections are active
  while input buttons are idle. Fillet keeps the source visible while
  its edge picker is armed; Clear edges starts a new selection.
- Task-panel status messages show unmet required inputs, incompatible
  conditions and calculation errors in red. Normal selection instructions,
  calculation progress and successful previews retain the theme text color.
- Geometry Check & Copy checks a preselected object immediately without
  copying, and offers a source picker when no suitable source is selected.
  Check can be repeated and Copy is an explicit separate action.
  FreeCAD Create Sketch retains its native UI.

## Create Sketch

Use **Create Sketch** in the Campsmith Surface toolbar. It uses the native Part Design New Sketch icon and runs FreeCAD’s native Part Design New Sketch command, including its
plane/attachment workflow. FreeCAD controls the actual dialog for the installed version.

## Loft

1. Create two or more sketches or wire objects on separate planes.
2. Select them in the order the surface should pass through them (Ctrl-click).
3. In Campsmith Surface, click **Loft** to register the selected profiles immediately. Rail Curves are selected separately after the command opens.
4. Add or remove profiles, change their order, or choose Ruled surface.
   The profile list and transient numbers in the 3D view match the Span Type table;
   numbers update on reordering and disappear when the task panel closes.
5. Confirm the preview, click OK. The resulting open shell has no end caps.
6. Double-click Surface Loft in the tree to change its parameters, or edit the
   source sketches and recompute.

Closed planar profiles and open wire profiles are supported, but cannot be
mixed in one operation. Each profile must be one connected wire; select edges
from one source object for a section. Disconnected edges of the same source
can be registered as distinct sections, including the two open ends of a
Surface Sweep. Turn Chain Selection off, register each end in order, then
set Start and End to Tangent to Face when a smooth bridge is needed. An
exact extrusion is used for compatible translated ends with matching
tangent fields; other cases use the existing Loft solver.
Closed loft joins the final section back to the first; it needs at least three
sections. The input curves remain visible and can be hidden manually.

### Chain Selection

On by default. In the 3D view, click one edge of a sketch or wire; all
edges connected to the picked edge at their endpoints are used for the
profile. Disconnected loops in the same sketch are not included. With the
task panel open, click Add selection to arm picking, then click an edge to add its connected profile.
With Chain Selection off, select individual edges and click Add selection, or Ctrl-click while armed.
The preference applies to new picks; existing profiles are not retroactively
changed. Clicking a naked edge of an existing surface selects only its
connected free-boundary loop, just as in Patch. Internal edges are not expanded
into branched networks; select such edges manually.

### Two-rail guided Loft

Use this for a groove or transition whose two end sections and both side
curves must be followed. Rail curves are optional; with both rails empty,
the existing Loft and its Start/End conditions work unchanged.

1. Add exactly **two open profiles** in the usual Profiles list.
2. In **Rail Curves**, click **Use selected Rail 1**, then select an edge
   with Chain Selection enabled, or select the connected edges first and
   click the button. Rail 2 has its own selection button.
3. Repeat with **Rail 2**. Rails can be sketch curves, independent curves
   or actual surface edges. Two different edges of the same surface object
   are supported. Each rail begins at a different endpoint of the first
   profile and ends at the corresponding endpoint of the second.
4. Profile labels are 1/2, rail labels are R1/R2. Both rails are blue in the
   view. The orientation and order of the rails are resolved automatically.
   Curve-chain selection stops at the profile endpoints or an ambiguous
   tangent branch. Clear both rails to return to ordinary Loft.

The first rail-loft implementation uses one smooth tensor-product Coons
surface, constrained by both sections and both rails. It verifies the four
source curves at sampled positions within **0.00001 mm** and runs a detailed
geometry check. Adjacent input endpoints must coincide within 0.000001 mm.
Multiple tangent-connected edges per rail (even across different sources
when manually selected) are supported; sharp-corner chains, closed profiles,
more than two sections, Ruled / Closed Loft, and non-Free end conditions are
not supported in this mode. Rail matching is positional (G0), not a
tangency constraint on the adjacent support faces. The original end
conditions are not silently ignored: change them to Free when using rails.
Rail curves are parametric LinkSubList references, stored separately in the
Loft Rails property group. Curves are fitted, not copied as exact analytic
edges; use Stitch's normal sewing tolerance for adjacent surfaces.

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
- **Tangent to Face**: leave each adjacent support face in its tangent plane
  (G1). When a sketch/planar wire is used without an actual support face, the
  profile plane is the support instead; a closed sketch behaves as a planar
  face and the tangent extension leaves its boundary.
- **Perpendicular to Face**: leave the support normal, or the profile-plane
  normal if there is no support face.

Leave Support face on **Automatic** when selecting an existing surface's
free boundary. Each profile edge independently resolves its adjacent face,
including a full slot loop shared by several faces. To override automatic
support, select one or more support faces from the same object in the 3D
view and click **Use selected face**. Every edge must touch its selected
support; ambiguous interior edges require an explicit choice. An unrelated
or ambiguous real surface is not silently replaced with a sketch plane.

### Continuing an existing Loft

1. Enable Chain Selection, click Add selection, then click one naked edge of the previous Loft.
2. Select the next section profiles and set the Span Types.
3. Set Start (or End) Condition to **Tangent to Face** with Automatic support.
4. Stitch both Loft features and the two remaining end patches. Apply Thickness.

A matched-basis extension path handles tangent-connected, closed,
parallel-planar contours of mismatched edge counts (including B-spline
boundaries from a previous Loft), with maximum degree at least 5 and
translated adjacent ruled profiles. It fits the section curves within
0.00005 mm at sampled positions, and checks longitudinal and inter-span G1
seams within 0.05° and actual supporting tangent planes within 0.5°.
The method is shown in the preview and GeometryMethod property. Varying
endpoint directions are fitted in the same basis with closed seam constraints.
Other configurations use the native endpoint-constrained loft and do not
have a general longitudinal G1 guarantee.

For the native path, the algorithm modifies the loft's NURBS endpoint derivatives; for
three or more sections, it uses local control-row adjustment and checks
that the original sections stay on the output. The direction check and
face continuity check use additional sampled points, with 0.5° angular
tolerance. Complex support surfaces or incompatible seams may be rejected
rather than silently returning an unconstrained result. Requires the
NumPy module included with normal FreeCAD distributions for varying
derivative fields. Smooth (G2) loft-to-face constraints, point
profiles and explicit seam/matching controls are not implemented yet.
Ruled/closed lofts require Free ends.

## Trim Surface

A dedicated parametric trim command in **Campsmith Edit Surface**. It splits
the source faces with OCCT general fuse, uses the split history to keep only
source-face fragments, and groups them across shared edges away from the
cutting tool. It does not invoke the stock FreeCAD trim command.

1. Run **Trim Surface** and register a surface or shell (not a solid) using **Use selected surface**.
2. Choose the trimming tool:
   - **Surface / Datum**: pick another surface, face, solid's faces or a
     Datum Plane (including a Body's origin planes) using **Use selection**.
   - **XY / XZ / YZ**: built-in world-coordinate planes. Plane offset moves
     the cutting plane in its normal direction (mm).
   - **Sketch curves**: sweep an open or closed curve chain both ways along
     the sketch normal or a selected direction.
   - **Curves on surface**: cut directly with a curve that lies on the
     source, including the output of Projected Curve. Smooth B-splines
     projected onto curved NURBS faces are supported; if the section
     solver returns a dense C0 approximation, projection retries with
     the smooth parallel-projection algorithm, checking the source and
     target tolerance and complete run coverage. For pre-update projects,
     open the Projected Curve for editing and recompute it, then verify
     the trimming edge references.
3. Enable **Extend trimming tool** (default) to extend planar and supported
   analytic cylindrical/conical/spherical cutting faces, or lengthen open
   curves toward the source boundaries.
4. Click a desired region on the preview or tick it in the region list.
   Once any region is selected, only kept regions are visible in the
   preview. Tick hidden regions in the list to add them back; click Clear
   keep selection to show all candidates again. OK creates only the kept
   surface regions; the source remains parametric and hidden by default.

The cutter is not included in the result. Region selection is saved as
points in the source's local coordinates. A tool that does not separate
the source is rejected. General freeform NURBS cutter faces are used at
their existing extent; seam-relocation retries are not implemented.
On-surface trimming normally requires the selected curve to lie on the
source within 0.00001 mm. If a complete linked directional Projected
Curve on that exact source crosses a tolerant sewn boundary, Trim can
retry with the original bounded projection sheet after verifying the
regenerated curves match the selected result. The retry does not apply
to selected subsets, Keep Point outputs or different targets, and never
adds sections from an unselected projection side. Open curves may be
extended tangentially in a face's parameter domain, but complex extensions
can still fail.

## Projected Curve

A standalone, editable 3D curve feature in **Campsmith Create Curve**,
not a projection into an existing sketch.

- **Curves**: select one or more sketches, independent open or closed
  chains or standalone curve features (including Blend Curve).
  Chain Selection expands and previews the connected chain while picking.
- **Faces / bodies**: select one or more actual target faces or objects.
- Both input groups start idle. Click **Use selected curves** or
  **Use selected faces** in either order. Existing valid preselection is
  added immediately; otherwise the button displays **Selecting...**.
  A normal click adds the geometry and returns the button to its original
  label. Ctrl-click continues picking; click the active button again
  to finish. Previously registered references are retained until Clear.
  Clicking unrelated geometry while idle does not register it.
- **Along Direction** (default): sweeps the source curve into a sheet and
  sections it against the bounded target faces. If OCCT section edges miss
  the tolerance, a kernel parallel-projection retry is checked against both
  the original swept sheet and target faces. When those paths fail at a
  sewn boundary, recover actual shared edges of the face and swept-sheet
  fragments using the same boolean operation as Trim. Keep the 0.00001 mm
  geometric tolerance on the underlying surface and direction; only the
  bounded-edge check may use the existing local BRep boundary/curve
  tolerances (capped at 0.1 mm). No blanket tolerance increase or input
  surface adjustment is made. Automatic uses each sketch's normal, trying the reverse only when a chain misses the targets. If both
  directions intersect, the normal direction takes priority. Standalone
  curve features need a direction. Choose X/Y/Z or
  select a straight edge, origin/Datum axis, planar face or Datum plane.
- **Both Sides** (default off): project in both directions. **Flip**
  reverses the one-sided direction (in Automatic, explicitly use the
  reverse sketch normal without another automatic retry). Multiple
  separate runs are retained unless a run is clicked as a Keep Point.
  A missed input chain reports an error instead of silently omitting it.
- **Normal to Faces**: uses nearest points of the bounded faces rather
  than a parallel projection direction. Planar polygon/straight-line
  cases use exact piecewise-linear nearest-point regions, including
  convex shared edges; other cases use adaptively fitted splines checked
  against new nearest-point samples within 0.000001 mm. Ambiguous,
  discontinuous, folded or off-boundary projections are rejected.
  Direction, Both Sides, Flip and Keep Point are hidden in this mode.

The output can be selected for Loft, Boundary Surface, Sweep, or Trim
Surface. The input references are editable and saved in FCStd. The
algorithms are adapted to FreeCAD's Python OCCT API after reviewing
MitCad's open-source implementation; they are not a binary port or a
guarantee of identical results for every geometry. See
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Wrap Curve

Use **Wrap Curve** in the Create Curve toolbar to map planar artwork onto
a developable face without the foreshortening of directional projection.

1. Register one or more coplanar sketch curves with **Use selected curves**.
2. Register one cylindrical or normal straight-extruded face with
   **Use selected face**. Input selection works in either order.
3. The center of the artwork is mapped to the face's parameter center by
   default. Use **Pick anchor on face** to place it elsewhere.
4. Set the horizontal (intrinsic arc-length) and vertical (axial) offsets,
   rotation in the original artwork plane, or horizontal flip.
5. Inspect the preview and reported maximum edge-length error, then click OK.

Full and partial cylinders, and developable straight extrusions of arcs,
ellipses and smooth planar splines are supported. Full periodic surfaces
permit wrapping across the seam. The output is an editable, source-linked
3D curve feature suitable for on-surface trimming. Closed curves may be
split into connected arcs to improve downstream trimming.

The cylinder mapping uses the analytic development; other supported
extrusions use arc-length inversion and adaptive curve fitting. The
result is checked at sampled points for placement on the bounded face,
and each input edge is checked against a 0.001 mm length tolerance.
Inputs exceeding the face, length tolerance, or supported surface types
are rejected. Cones, general doubly curved Boundary Surfaces and
approximate freeform wrapping are not supported in this version.

## Blend Curve

Click **Blend Curve** and register the two edges individually with the
corresponding **Pick curve** buttons, choosing near the intended endpoints. Each connection has
its own settings:

- Position (0–1) along the edge, plus Other endpoint shortcut.
- Continuity: G0 Position or G1 Tangent (default).
- Magnitude (relative tangent size) and Reverse tangent.
- Live preview and transient endpoint markers; edit by double-clicking
  the feature in the tree.

Uses FreeCAD's Surface.BlendPoint/BlendCurve engine, not an external
application. Can join edges on the same or different source objects and
3D edges on different planes. Select specific edges, or a single-edge
curve feature. An output Blend Curve can be used as a curve profile by Loft.

Loft interpolates between section profiles (with an optional two-rail mode). Sweep follows a single path with one or more section profiles and an optional auxiliary guide.

## Patch

1. Preselect the closed boundary and click **Patch**, or open Patch and use **Add selection** to pick the boundary. Multiple explicit picks before activation are registered exactly, without connected-edge expansion; Chain Selection is automatically unchecked for that task only. Single-edge preselection retains the normal chain behavior.
2. With Chain Selection on, clicking a naked shell edge selects only its
   connected free-boundary loop, not the other end or internal seams.
3. Choose **G0** or **G1** and inspect the
   preview. G0 planar loops use exact planar faces; nonplanar loops use native
   OCCT N-sided filling. G1 requires a unique adjacent supporting face for
   each selected edge. The filler receives the actual topological edge of
   that face, not a separately copied coincident edge. A normal-ended
   circular G1 loop uses a verified analytical hemisphere facing away
   from its supports. A segmented matched Loft circle is accepted only
   if its circular fit is within 0.00005 mm. A planar rounded rectangle
   with four equal-radius corners (including split straight sides) and
   uniform nonvertical G1 support slopes can use a dedicated single-face
   cap. Its boundary defining function fixes the original rim and tangent
   field while its interior is faired; a small verified polynomial
   averaging pass can raise the interior spline continuity from C1 to C2.
   The original 0.0001 mm boundary and 0.5 degree tangent limits remain
   unchanged. Dense endpoint-inclusive normal sampling, original 3-D
   edges, pcurve checks, and detailed BOP validation determine acceptance.
   Other G1 cases use constrained native filling with final BRep checks,
   and the precise graph fallback where applicable; incompatible cases
   report failure rather than returning a known invalid G1 result. Regression
   coverage includes the reported nine-edge Sweep cap, its joined shell,
   both signs of 1 mm native and independent 3D Offset, filled Offset and
   Thickness with unchanged command defaults, and rotated/reversed
   synthetic rounded-rectangle input without a native guide. This version
   applies a single continuity setting to the loop; ambiguous support faces
   and inner holes are not yet supported.
4. For separate patches to combine using Stitch, leave **Join to source surface** off.
   Alternatively, to cap a Loft one end at a time, enable Join. The first Patch sews onto the Loft into an open shell; select
   the other end on that output and repeat Patch with Join enabled. The second
   Patch generates one solid when the shell is closed. Join hides the source
   on acceptance but retains its parametric reference.
5. Double-click the feature to edit. Select both cap faces of the closed solid
   and run CAMPSMITH Thickness to create an open-ended hollow solid.

## Stitch

Open **Stitch** and register two or more surface or shell objects using Add selection.
Select the objects first (Ctrl-click) or arm the button and click their faces. Each pick represents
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
  CAMPSMITH **Thickness** command available in Edit Surface. Stitch is a topological operation, not
  a G1/G2 surface-blending or arbitrary gap-filling tool.

### Check Thickness

The Loft task panel has a **Check Thickness** button and a signed thickness
field (default -1 mm). It creates temporary G0 patches, sews the ends into a
solid, removes both cap faces using the native Thickness operation, checks
for one valid solid, and separately runs the detailed BOP geometry check.
This does not add objects or alter the loft. A failure or detailed BOP error
is reported, not silently treated as a pass. It requires exactly two closed
end loops and is manually triggered to avoid expensive tests on every edit.

## Unstitch

Select the faces to detach, then click **Unstitch** beside Stitch. The
default **Selected Faces** mode registers preselected faces automatically.
Select additional faces with **Use selected object / faces** and Ctrl;
remove unwanted picks with Remove or Clear. Selecting only the whole
object registers the source but does not automatically split it.

- **Selected Faces** (default): create exactly two linked surface outputs,
  Remaining and Separated, from the unselected and selected faces.
  Existing shared edges are preserved without re-sewing, refitting or
  changing the original source. Each connected group remains a shell
  (or a single face); disconnected groups are kept in one compound
  object per output. The result list shows both face counts before OK.
  At least one selected and one remaining face are required.
- **By Region** (explicit full split): separate a surface compound into its constituent faces or
  shells, preserving the individual trimmed regions. Nested compounds are
  traversed; compounds containing solid or non-surface parts require
  **By Face** instead.
- **By Face** (explicit full split): extract every individual trimmed face from a surface compound,
  shell or solid. A single-face object has nothing to separate.
- Each output is a separate, editable Part feature linked to the original
  object. **Hide source after OK** is on by default. The original remains
  available, and the separate results can be selected, moved independently
  or stitched again. Standard Placement edits are retained as the source
  recomputes or changes its location.
- Partial outputs retain explicit linked face references and the original
  face count. Legacy full-split outputs use the source's region or face
  order. If the count changes, a new Unstitch is required; if topology
  reorders but the count stays the same, verify the extracted regions
  after editing.


## Extrude

Select a sketch, standalone wire, connected edges, or a single face of an
existing surface, then click **Extrude** and Add selection. Direct face
selection extrudes the face's true boundary loops (including holes;
excluding periodic seams) into open walls without caps. On a curved face,
Normal uses the oriented surface normal at the closest point to the trimmed
face's area centroid. The whole boundary translates along this one direction
(useful for buttons on curved housings). Reverse direction flips that axis.
For a trimmed curved opening, select its complete inner boundary instead:
Normal temporarily reconstructs the bounded region on its single adjacent
support face and uses its center normal, without filling or modifying the
source. Chain Selection expands a complete inner loop even if nonplanar.
Only unambiguous complete boundary loops on one support face are accepted;
open spatial curves or loops crossing different support faces need X/Y/Z
or Selected direction. Taper and start fillet require a planar curve/edge
profile rather than direct face selection or a curved boundary normal.
Otherwise, in **Normal** mode Chain Selection expands only connected edges
on the picked profile plane (and only free boundary edges of a surface). An open curved end of a surface selects that planar end,
not its longitudinal edges or the opposite end. Closed planar slot loops
still select all their connected edges. If a straight pick has several
equally plausible planes, only its collinear chain is selected instead of
guessing a plane. Set the axial **Length** and optional
**Reverse direction**. The sketch normal supplies the starting direction;
for other planar wires a deterministic plane normal is used. A lone straight
surface edge needs a unique planar adjacent face to determine a plane.

- **Direction**: Normal (default) retains the original planar behavior and
  supports the center normal of a trimmed curved face or its complete curved
  opening boundary.
  X, Y and Z use world axes; Selected uses a straight edge, axis, planar
  face or datum plane. Click Pick direction, then select the support.
  Explicit directions allow nonplanar profiles and expand the connected
  free boundary chain when Chain Selection is enabled. Reverse direction
  flips the vector. Taper and Start fillet are disabled in these modes;
  directional extrusion preserves the original curve and its translated
  end without enforcing G1 against adjacent source surfaces. Use Patch
  or Boundary Surface for an independently constructed nonplanar cap.

- **Taper angle**: zero is a straight normal extrusion. Positive expands
  a closed section, negative shrinks it. For an open curve the positive
  side follows the ordered curve tangent crossed with the profile-plane
  normal. Taper supports smooth line/arc/spline chains and closed
  sharp-cornered profiles when the native offset retains their topology.
- **Start fillet**: available for nonzero taper; set a radius in mm. The
  circular transition begins at the original profile and becomes tangent
  to the requested taper. For a sketch it starts along the sketch normal.
  For actual surface edges it derives a common starting slope from the
  unique adjacent support faces, including already-tapered and planar
  supports. The entire fillet and straight tapered segment fit into Length.
  Sampled G1 to the source surface is verified within 0.5 degrees; rounded
  internal seams are checked within 0.1 degrees.
- Lines and circular arcs use analytic geometry (planes, cylinders, cones,
  circular transition surfaces). Smooth NURBS edges retain their exact
  rational base curve with fitted unit planar normal vectors; the fitting
  is checked at sampled points to a vector error no greater than 0.000005,
  tightened for longer offsets. The resulting radius/offset for general
  splines is consequently approximate, not a mathematically exact offset.
  The Geometry Method and Start Continuity properties report the method.

Start fillet requires tangent-connected profile edges, a consistent adjacent
support slope if using a surface edge, a radius that fits the length, and no
offset collapse. Sharp joints, ambiguous supports and varying support slopes
are rejected rather than losing G1 silently. Sharp-cornered open profiles
can be extruded at zero taper; their tapered form is not supported in this
version. Extrude does not cap or merge surfaces. Use Patch and Stitch for a
solid, then Thickness as needed. The sources stay available for editing.

## Boundary Surface

Select curves and/or actual surface edges forming **one closed loop**.
Click **Boundary Surface** and use Add selection to fill the two lists:
Boundary Curves (sketches, standalone curves and 3D curves) and Boundary
Edges (actual edges of existing faces). Chain Selection is optional and
off by default so that individual edge constraints are easy to select.

Each Boundary Edge has its own **G0 or G1** setting. G1 follows
the unique adjacent face, with sampled tangent-angle verification to 0.5°.
Ambiguous interior edges are rejected. The existing boundary solver tolerance
is 0.0001 mm; native trimmed BRep tolerance can be larger, so a successful
preview is not a guarantee of machining precision or Thickness. For
multi-edge G1 boundaries without internal guides (all G1 edges, or G1
standalone curves), a high-accuracy graph-surface fallback is available
when the native filling approximation fails final geometry verification.
It retains the original 3-D boundary curves, independently verifies
the final surface, sampled G1, the 0.0001 mm tolerance and BOPCheck.
Incompatible constraints or non-graph geometry may still fail; G1 is
never silently reduced to G0. Stitch reconciles measured pcurve
tolerances on copies only, within the existing sewing tolerance.
The fallback may take longer than native filling. A second, denser graph fit can follow the trimmed native interior more closely when both positional and tangent constraints are difficult to satisfy.
For difficult all-G1 loops requiring that dense fit, an additional fairing
pass tries an in-plane principal-axis spline lattice, penalizes mixed
bending and variation of bending, and adaptively reinforces boundary
samples that exceed the fitting targets. It is accepted only when the
sampled third-height-difference RMS is at least 20% lower than the original
dense graph, without an increase in the sampled 99th percentile or peak,
and the original boundary, tangent, pcurve, tolerance and BOP checks all
pass. The native approximation is a weak interior guide, not an additional
user constraint. When fairing cannot improve safely, the prior verified
graph remains the fallback. The sampled variation metric detects numerical
ripples but does not certify G2/G3 or guarantee a perfect reflection pattern
for every geometry.

Boundary Curves and Boundary Edges have equal-height lists. Row numbers
show selection order within each list, with curves numbered first and edges
continuing from the last curve number. The 3D view displays only the matching
row numbers, not object names or topology indices. Selecting a row highlights
its edge. Numbers update when selections change and disappear when the panel
closes. Selection order is retained when reopening the feature.

Each Boundary Curve and Boundary Edge has a **G0/G1** toggle button.
Click once to change continuity; Calc... is shown while the solver runs.
Failed ordinary toggles restore the previous setting and show the error.
Select multiple rows in the boundary tables and click **Set selected G1**
or **Set selected G0** to solve all their continuity changes at once.
Legacy G2 rows can explicitly change to G0 before editing. G1 on a curve constrains the face
against a virtual extrusion normal to the curve plane; the support is not a
document feature. Select G0 to reset.
The separate **Internal Curves** group has its own Add selection, Remove,
Clear and Chain Selection controls. When its Add selection button is armed
and Chain Selection is on, hovering over a guide previews its connected chain.
Click to add the chain. Chains stay in the selected source object and stop
at branches; crossing guides are selected separately. Only one pick role
(Boundary or Internal Curves) is active, while both chain checkboxes can
be configured independently. Internal picks never remove existing boundary curves. Selected internal edges remain highlighted until the
panel closes. These are independent shape constraints, not part of the
closed boundary. The common spoon
case (a circular/elliptic rim and symmetric diametric circular arc) uses an
exact surface of revolution or its affine transform. Compatible full-chord
networks aligned with the axes of a circular or elliptic rim, with G0 outer
boundary, can also use a single smooth B-spline height-field surface. Arc
and B-spline guides are allowed, including multiple guides in each direction.
For that network path each guide must be monotonic in its section direction, end on the rim and
meet crossing guides within 0.0001 mm. Use B-Spline From Knots to constrain
the actual spline intersections instead of its control poles. This solver
uses NumPy when available and verifies the resulting trimmed face and all
input curves. It is not a general arbitrary 3D curve-network solver. A separate parametric disk solver
handles a single diametric B-spline or tangent-connected chain of arcs on a
circular/elliptic G0 rim, including guides that bend back in their projection.
Its sampled input deviation is at most 0.0001 mm and the face must pass detailed BOP.
Two tangent-connected diametric profile chains along the circular/elliptic
rim's perpendicular axes now use a full-vector parametric disk blend,
including nonmonotone projections and three-arc chains. Their actual
crossing must agree within 0.0001 mm; mismatched profiles report the gap.
A separate guided-region solver handles a seven-edge boundary with two
longitudinal edges, a two-edge end profile and a three-edge opposite
profile, plus one straight guide connecting the first profile joint to
the center edge of the second. It fits one regular trimmed B-spline face
with the input boundaries and guide verified within 0.0001 mm and
selected G1 supports verified within 0.5 degrees. If the guide defines
an extreme plane and all boundary points lie on one side, sampled
upper-plane constraints suppress the unwanted bulge. The independent
anti-bulge sampling check is 0.001 mm; this is not a relaxed guide or
boundary tolerance and is not a global curvature bound.
For a symmetric seven-edge loop consisting of two longitudinal Boundary
Curves and five Boundary Edges, this solver can infer that straight
center guide even when Internal Curves is empty. It checks mirror symmetry,
the ridge plane and the constrained endpoint tangent planes before use.
The inferred guide is not a document object; explicit Internal Curves
take precedence. Asymmetric or incompatible loops retain the normal
boundary solver rather than receiving an arbitrary straight ridge.
For three or more full-chord profiles in the two orthogonal families of a circular
or elliptic rim, a vector Gordon interpolation also supports tangent-connected
arc or spline chains and offset sections, including sections with nonmonotone
planar projections. The actual intersections must agree within 0.0001 mm.
The solver requires G0 at the rim and verifies the trimmed face, its boundary,
and the guide curves; arbitrary branched or nonorthogonal networks are not supported
by this path.
A separate four-sided G0 patch solver interpolates one internal guide
between opposite boundary edges (for example, a straight crown between
two semicircular end sections and two curved sides). A corrected Coons
patch matches all five curves with one regular B-spline face. If the
straight guide lies on an extreme plane and the boundary stays on one
side, the fitted face is also sampled to reject overshoot above the plane.
These checks retain the original 0.0001 mm geometric tolerance.
Other configurations continue through native non-boundary filling; an unsolved
network is reported, not silently approximated outside tolerance.

A regularized exact-line support ribbon is tried for straight edges on
previous trimmed B-spline surfaces if direct native G1 filling fails. The
new result is checked against the *original* adjacent face, not merely the
ribbon. No G0 downgrade or larger solver tolerance is used.

The result is one editable uncapped surface. Holes and multiple outer loops
are not supported. Existing saved Boundary Surface G1 properties are retained.

## Sweep and Revolve

**Surface Sweep:** select one or more profile sections, one connected
path and, optionally, a guide rail. Preselected curves are assigned to
Profiles; assign Path and Guide explicitly in the task. The Profiles
button appends selected sections, and Remove removes selected source rows.
For an open path, one profile must be at either endpoint. Sweep automatically
orients the path (and optional guide) from the compatible profile endpoint,
without changing the source geometry. Reverse path remains a direction
preference when both directions are possible. Open straight
sketch sections use the sketch plane, not an intersection with the line
itself. A standalone offset straight section is also supported when its
transverse station is unique. A single section on a closed path uses its
unique contact or closest section-plane crossing as the internal sweep
start, including inside a path edge; the original path geometry is not
modified. Multiple profiles must each have a unique, distinct path station,
with one at the start; all must be open or all closed. The native pipe-shell builder orders them along the
path, independent of the profile selection order. If no profile is placed
at the end, the native solver extends the last section to the path end.
Unless section alignment is enabled, every input profile is checked
against the output to 0.0001 mm.

Minimum twist / Frenet orientation, corner transition, section alignment
and reverse-path controls are retained. The guide may control orientation
or contact the surface boundary; guide contact is checked to 0.0001 mm.
Parallel straight rails use an exact translation shortcut only for a
single profile. General guide geometry is subject to the native pipe-shell
solver. Multiple auxiliary rails, guide surfaces, taper and twist are not supported.

**Surface Revolve:** rotate a profile around X/Y/Z, a selected straight edge
or a datum axis. Set an angle up to 360°, reverse direction, or use a
symmetric angle. In symmetric mode the value is **per side** (90° means
90° in each direction, 180° total); maximum input 180°. Existing symmetric
Revolve features migrate their old total-angle value to preserve geometry. A profile may touch the axis at an endpoint, but an entire
edge lying on the axis is not a valid surface-generating segment.

Both commands create linked uncapped surfaces with live previews and
editable parameters. Use Patch and Stitch when a closed solid is desired.

### Chain selection preview

For commands with Chain Selection, while the corresponding input button is armed, hovering a source edge shows the whole
expanded chain in yellow; accepted edges are highlighted in magenta until
the task panel closes. Existing command-specific selection rules are
preserved. Patch defaults to Chain Selection on and still previews
immediately after clicking a free boundary with Add selection armed.

## Mirror and Fillet

**Mirror** accepts one or more surfaces or solids in a single command,
with preselection or explicit picking. Each input produces its own
independent parametric Mirror feature, using the shared XY/XZ/YZ,
selected planar face, or datum plane and normal offset. Remove or clear
sources before accepting; Cancel removes all previews.
The sources remain at the same tree level, and each Mirror remains
linked to its own source and can be edited independently.

**Fillet** rounds shared edges of one existing solid or stitched open surface
shell. In **Constant Radius** mode, select edges, set the radius, and inspect the
live preview. **Tangent Chain** (on for new fillets) automatically adds
unambiguous tangent continuations at shared vertices, including straight
segments with different support pairs. Automatically added edges are listed
separately and shown in orange in the task preview. The original pick list is
unchanged. Disable the option to send only explicitly picked edges to the
native fillet kernel (which can still propagate tangent fillets internally).
Existing saved fillets retain their prior selection behavior. In **Full Round**
mode, the chain option is disabled: Ctrl-select the two opposite edges of the
middle face (one source, three distinct adjoining faces) and click Use selected
edges. The radius is calculated automatically from tangent-circle sections and
displayed read-only. The entire middle face must disappear, with sampled G1
tangency to both adjacent faces. The result can have more than one tangent
rounding face (for example, the two toroidal sections at a round tube lip).
If the native simultaneous fillet fails precisely at the full radius, the
solver tries exact geometric reconstruction of a verified segmented circular
or capsule rim (concentric circular arcs, or two straight sides and
semicircular ends, with a constant-width planar band and straight extruded
walls). It also supports consecutive Full Rounds on both lips of a solid. It replaces the band
with an analytic semicircular sweep and sews it to the unchanged lower faces.
Every original wall must match the analytic extrusion within 0.00001 mm;
the new seams must be G1, and the result must be one valid solid passing
BOPCheck. For other geometries the solver tries the two individual exact-radius
fillets and combines them. It never reduces the radius to leave a narrow flat
strip. Use Show source for
selection to change selected edges after a successful preview. The source can
be hidden on acceptance and is retained as a linked feature.

Both Fillet modes normalize a valid, reversed single-shell solid wrapper
when necessary (for example, a filled 3D Offset). The existing shell faces
and selected edges are retained by topological identity; the original
feature, geometry, and requested radius remain unchanged. A 2 mm constant
thickness circular or capsule-shaped offset rim can be fully rounded at
R1 mm when the adjacent faces permit it.

Constant Radius Fillet retries native numerical failures by uniformly
enlarging a temporary copy and its requested radius, then restoring the
original size. Recovered results must pass both BRep and BOP checks and
preserve the shell/solid type and modeling tolerance. Neither the source
feature nor the requested radius is altered.

When native constant-radius construction fails at a single concave circular
junction between an exterior cylinder and a perpendicular plane, the
analytic fallback builds an exact-radius torus and trims it to the selected
arc and planar support. It also handles a connected shell whose planar
openings can be temporarily capped, provided every cap and original opening
can be restored unchanged. Both tangent contacts and the final BOP check
must pass; other unsupported junctions are not approximated.

Initial Full Round support is for a single pair of opposite edges with a
constant radius along them. Narrowing/twisting faces and unsupported complex
topology are rejected; segmented opposite edge chains, variable-radius and
pointed-vertex fillets are not implemented. Native failures are reported
without modifying source geometry. See THIRD_PARTY_NOTICES.md for the MitCad
tangent-circle sizing reference.

## Geometry Check & Copy

Select a solid or surface at any modelling stage, then run **Geometry Check
& Copy** from Edit Surface. If no object was preselected, use **Use selected
object** to choose one. The source is checked when registered; click **Check**
to repeat the check at any time. The native BRep validity and detailed BOPCheck
analyses run on a deep geometry copy, without repairing or modifying the source.
The result reports the face/solid counts, free and non-manifold edges, and
solid volume. For surfaces, shared-edge tangency is sampled at three positions
(G1 within 0.5°, tangent breaks, or unchecked); sharp G0 junctions and intentional
open boundaries are informational, not errors. This is a geometry/topology
diagnostic, not a guarantee of global G1 or future Thickness/Fillet success.

Checking never creates any objects. Click **Copy** explicitly when ready:
valid surfaces, shells, surface compounds, single solids and multi-solid
compounds can all be copied. The current source is checked again before copying.
The resulting top-level plain `Part::Feature` has the suffix **(Checked Copy)**,
its own deep-copied BRep in document/world coordinates, no source links, no
FeaturePython proxy and no modelling dependencies. The source is retained;
**Hide source after copy** controls visibility (on by default). A failed check
never creates a copy. The task panel remains open for further checks or copies
until closed, and each copy is individually undoable.

## Reflection View and Zebra View

The **Campsmith View** toolbar provides Standard View, Reflection View and
Zebra View, and View Settings. The viewing modes affect visible native shaded faces of surfaces and solids
in the active document (Flat Lines or Shaded display mode); curves, sketches
and native face/edge picking geometry are retained. Click the active
environment button again, or Standard View, to restore ordinary shading.
Switching documents or leaving the workbench restores standard shading.
Newly created/recomputed visible faces are detected while the mode is active.

Reflection View uses an original, bundled 2048×2048 neutral silver/charcoal
studio sphere map with broad softbox and strip-light reflections. Zebra View
uses an original 2048×2048 high-contrast angled stripe sphere map. Both maps
are generated by `tools/generate_view_maps.py` and no external HDRI or photo,
renderer or texture download is needed. The native Coin3D environment
coordinates follow the view and surface normals in real time. The maps are
decoded using Qt and loaded into Coin using the binary Inventor image format,
without depending on simage. View Settings accepts a custom Reflection PNG
or JPEG (up to 4096 pixels on either side) and can restore the bundled map.

Fine inspection mesh is enabled by default. It temporarily tightens the
visible shape display tessellation (Deviation at most 0.025%, Angular
Deflection at most 5°); existing finer values are retained. Standard View
restores the prior view settings. Disable this option if complex models
redraw slowly. Switch to Standard View before saving if you want to keep
the original display settings. No feature, shape, material or model geometry
is changed; Wireframe/Points continue to show their native display.

Use reflected highlights and zebra bands to look for bulges, ripples and
tangent breaks across patches; the result depends on display tessellation
(FreeCAD Deviation / Angular Deflection), and is a qualitative inspection,
not proof of G1/G2. Standard View is always available for normal selection
feedback and material colors.

Inspection uses a white per-triangle material binding to avoid the native whole-face-set texture-disable path during subelement highlighting. The native face-selection overlays keep the user’s FreeCAD highlight and selection colors; input selection and display properties remain unchanged.

## Offset Surface and Thickness

The Edit Surface toolbar now uses independent CAMPSMITH **3D Offset** and
**Thickness** Python features and task panels, with CAMPSMITH icons.
They no longer invoke the native Part commands or create native Part
Offset/Thickness feature objects. The geometry still uses FreeCAD's shared
OCCT offset and thickness kernel via the Python shape API, so the
workbench can independently improve or replace its modelling logic.
No Part Design Body or BaseFeature is required.

- **3D Offset:** select a surface, connected faces or a solid. Set the
  signed Distance; enable **Fill offset** for a surface to produce a solid wall. Whole-object selection lists every face explicitly while retaining the original shell or solid as the calculation input. Remove faces from the list to offset a subset.
- **Thickness:** select a solid's opening faces to remove, or select an open
  surface to thicken directly into a solid wall.
- Both use the same explicit picking controls as other CAMPSMITH commands,
  including preselection and Ctrl multi-selection of faces.
- Both expose signed distance (default +1 mm), Skin/Pipe/RectoVerso mode,
  Arc/Tangent/Intersection join, optional intersection/self-intersection,
  tolerance (the native Part Offset default of 0.0000001 mm for new 3D Offset features, 0.0001 mm for Thickness) and optional Refine (off by default). Existing features retain their saved tolerance.
  For open Skin/Arc offsets with detected curve-on-surface errors on spline
  offset faces, a targeted repair reconstructs inaccurate trim boundaries
  on the same support surfaces, without changing the specified distance.
  Repaired results must preserve their topology and pass BOPCheck within
  a 0.0001 mm repair budget (or the explicitly specified larger tolerance).
  Complex repaired offsets can take longer. Other geometries retain the
  native calculation path. Kernel support depends on the source geometry
  and FreeCAD/OCCT version.
- **Auto preview** is enabled by default: selection and parameter changes
  recalculate after a short pause, once input picking is finished. Disable
  it for expensive models and use **Update preview** or OK to calculate.
  The source object is retained
  as a parametric reference; **Hide source on OK** controls its visibility.
  Double-click the new feature to edit it. Basic result validity is checked;
  use Geometry Check & Copy for more detailed validation.

Existing native Part features and the earlier experimental 0.10.0 Python
features remain unchanged; no automatic migration is performed.

The G2/G3 choices have been removed from the Patch, Boundary and Blend
Curve modelling dialogs for stability. Legacy files retain their saved
continuity values and algorithms; opening a legacy feature for editing
requires explicitly choosing a supported G0/G1 setting before rebuilding
through the panel. No silent continuity downgrade is performed.

Toolbars are separated into Create Curve, Create Surface, Edit Surface, and View.

## Testing

The 0.9.0 baseline had 56 automated geometry/regression tests passing with the installed Linux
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

The five-edge slot extension regression builds a second independent Loft
from the first Loft boundary and two circles, with both Smooth–Ruled and
Smooth–Smooth spans. It verifies actual support-face G1, all longitudinal
seams, separate Patch features, Stitch to a BOP-valid solid, and Thickness
at -0.5, -1 and +1 mm. These six offsets all produce valid solids by the
basic check; the same GeomAbs_C0 findings remain. A perpendicular-to-
planar-tangent slot/circle Loft passes the G1 and closed-solid checks and
+1 mm Thickness, but -0.5 and -1 mm inward Thickness failed in this test.

New Extrude and Boundary Surface regression tests cover exact circle
taper/fillet radius and reverse direction, a rotated open-line sketch,
G1 from both a normal and a tapered source surface, a five-edge matched
Loft boundary, a smooth elliptical profile, rejected collapse/unsupported
conditions, individually selected mixed G0/G1 boundary edges, and file
save/reopen. The round Extrude plus Patch and Stitch passes both basic and
detailed BOP Thickness checks at -1 and +1 mm; the filleted slot also passes
the -1 mm Thickness check.

Version 0.7.1 adds regression coverage for the reported five-edge Loft
G1 cap (including its exact edge references, verified tangency, and
Stitch to a BOP-valid solid), three quarter-cylinders with three Blend
Curve-like boundary connections (all G0, then G1 on one, two and three
edges; Stitch to an open shell), and open arc versus closed slot coplanar
Extrude chains. A circular tube with two G1 domes closes into a BOP-valid
solid, but the installed native Thickness engine cannot reliably remove
those tangent dome faces: the tested ±1 mm two-dome removal produces
invalid solids. Keeping the G1 dome and removing a flat G0 end instead
passes both basic and detailed Thickness checks at ±1 mm. This is an
explicit known limitation, not a successful two-dome Thickness test.
The general noncircular constrained G1 cap still depends on OCCT's filling
solver. Actual Windows FreeCAD 26.3 geometry and the Attachment dialog
need verification on the user's installation.

**Display:** New Loft, Extrude, Boundary Surface, Patch and Stitch features
share the same default surface and line colors. Existing saved appearance
and user-edited colors are preserved.

**Before every Loft release:** run all tests including
`tests/test_patch_thickness.py`, `tests/test_stitch.py` and `tests/test_surface_extension.py`. If Thickness fails or a new detailed
BOP error appears, investigate before publishing and document any remaining
known limitation. For a custom model use Check Thickness in the Loft panel.

Run with FreeCAD Python and the workbench root on its import path:
```sh
python -m unittest discover -s tests -v
```
The Qt panel interactions (including both new commands) and scene graph labels were tested offscreen
with real FreeCAD geometry and a mocked GUI. Actual toolbars, view picking,
and marker appearance in Windows FreeCAD 26.3 still need verification.

### 0.8.0 additional validation

The four new regression tests cover a spoon-shaped elliptical rim and internal
arc with save/reopen, circular G2 cap and stitched solid, virtual curve support
and regularized line support, Mirror on solids and shells, and native edge
Fillet on a solid and an open shell. The affine elliptical bowl is valid by
the basic kernel check, with sampled curves matching within 0.0001 mm; detailed
BOP can report GeomAbs_C0 on its rational spline conversion. General internal
curve networks and complex G2 remain dependent on native solver convergence.

The user's privately supplied chained Boundary Surface example was reproduced
from saved source geometry: three and four G1 edge constraints generate valid
faces with sampled tangent errors below 0.5°, using a regularized ribbon.
Both results Stitch into a valid open shell with 22 free edges, but detailed
BOP reports InvalidCurveOnSurface. Native maximum BRep tolerance remains
about 0.0023 mm (shown in the task panel). The source is incomplete, so final
Thickness cannot be certified. The G2 tubular cap stitched solid passes
detailed BOP; ±1 mm Thickness removing the flat end produces basic-valid
solids but detailed BOP reports InvalidCurveOnSurface. No private model was
added to the public repository.

## License

LGPL-2.1-or-later, consistent with CAMPSMITH SheetMetal. See the included license.

### 0.9.0 additional validation

Crossing unequal circular arcs with an elliptic rim, an arc with a NURBS
section, four crossing B-spline sections, and rejection of mismatched
intersection heights are tested, with sampled 0.0001 mm verification.
Sweep and Revolve tests include curved/open sections, a parallel contact
rail, reversed path, partial/symmetric angles, selected straight axis,
saved/reloaded sweep, and exact cylindrical Thickness at ±1 mm.
Datum-plane Mirror is tested after a plane-placement change. Qt/Coin
task-panel and chain-highlight smoke checks use a simulated scene graph;
Windows FreeCAD 26.3 interactive testing is still needed.

### 0.10.0 additional validation (historical experimental commands)

Tests cover the exact plane and complete cylinder operations, direct
Thickness on a stitched two-face curved shell in all three directions,
closed-shell normal reversal, solid opening selection, feature persistence,
and Campsmith Fillet R0.5/R1.0 on the 2 mm cylindrical wall. The new
diametric solver is tested on a backtracking spline and a
tangent-connected three-arc profile. Separate private spoon tests
passed the 0.0001 mm sampled curve check and detailed BOP check for
the spline and the individual three-arc chains. A general mixed
Boundary Surface with arbitrary internal guides remains unsupported if
the native solver cannot satisfy the constraints.

For the representative multi-patch slot-to-circle Loft, direct Offset
Surface at both ±1 mm passed detailed BOP checking. Direct Thickness
and temporary cap/hollow at ±1 mm did not pass the strict detailed check;
manually sewing the offset skin and side faces also did not resolve the
BOP failures. No invalid solid is returned by the new Thickness command.
Complex end treatments and nonanalytic surfaces still require further
testing, including Windows FreeCAD 26.3. Part Design Fillet/Thickness
compatibility is not a release criterion for the standalone commands.

### 0.10.1 native command integration

The toolbar uses the actual PartGui command IDs, without invoking the
experimental FeaturePython solver or applying extra BOP rejection.
Legacy modules and their tests are retained for file compatibility. The
native solver's limitations are unchanged. The actual native dialogs were
opened offscreen with Linux FreeCAD 1.0.0, and accepting Fill offset for
a plane and Thickness for a box produced valid solids and preserved the
source objects. 3D rendering and Windows interaction still require
verification on the installed FreeCAD version.

### 0.11.0 additional validation

Synthetic tests verify two unequal tangent three-arc profiles on an
ellipse, explicit rejection of inconsistent guide crossings, and the
seven-edge straight-guide region with G0 and selected G1 edges. GUI smoke
tests verify the Calc... state, one-click toggling and rollback on failure.
The previously supplied spoon file has a measured 0.017278 mm crossing
gap and is correctly rejected rather than modifying the input.

The new privately supplied eye-shaped model with a straight guide was
reproduced using the actual source edge references. With all seven
boundary constraints G1, the new standalone face passed detailed BOP
checking; sampled guide deviation was below 0.00001 mm. The G0 face's
maximum sampled rise above the centerline plane was below 0.0005 mm.
With a 0.00005 mm working Stitch tolerance, the full-G1 face and the
existing surfaces, their mirrored shell, and the final capped solid
passed detailed BOP. Native inward Thickness 2 mm on that solid and a
separate -2 mm Fill offset on the open mirrored shell also passed basic
and detailed BOP checks. The unchanged Stitch default can be sensitive
to native sewing; use the measured actual BRep tolerance and verify the
result. Models, private files, and test-produced geometry are not included
in the repository. Actual Windows FreeCAD 26.3 still needs validation.

### 0.13.0 Full Round validation

Linux FreeCAD 1.0.0 / OCCT 7.8.1 tests cover a 4 mm rectangular wall
(R2), concentric cylindrical tube lip (R2), open planar and tube-lip shells, concave slot,
inclined and transformed planar sides, rejection of incompatible
edge pairs and varying widths, and parametric save/reload (including legacy Fillet features). The box
and tube intentionally exercise the exact-limit case where the native
two-edge operation fails; the reconstructed result passes detailed
BOP checks and has no remaining middle face. Offscreen Qt task-panel
tests cover mode switching, computed radius display, reselecting source
edges and accepting the feature; actual Windows FreeCAD 26.3 rendering
and interaction remain to be verified.

### 0.13.0 Geometry Check & Copy validation

Linux FreeCAD 1.0.0 tests verify BRep/BOPCheck rejection of a
self-intersecting face, free-edge and sampled G1/tangent-break reporting
on sewn surfaces, selection of a true solid from a single-solid compound,
inspection-only multi-solid results, and refusal of mixed/curve inputs.
The copied solid remains valid, unchanged and dependency-free after source
parameter changes, deletion of the complete source feature history, and
save/reload. Nested-container placement is preserved in world coordinates.
Offscreen Qt GUI tests verify selection of the new solid, hiding the source,
Undo, surface inspection and empty-selection feedback. Actual Windows
FreeCAD 26.3 interaction and rendering remain to be tested.

### Independent Geometry Check & Copy

Linux FreeCAD tests verify that inspection alone creates no objects,
valid faces/shells/surface compounds and multi-solid compounds are copied
without dependencies, and a source changed to invalid geometry after a
passing check is rejected at copy time. Offscreen GUI tests verify repeated
checks, explicit copying, visibility control, Close and Undo. Windows
FreeCAD 26.3 still requires real-environment validation.

### 0.13.0 Reflection and Zebra validation

Native Coin3D texturing was verified on the FreeCAD BRep sphere face set
using Mesa software OpenGL (EGL pbuffer), with actual rendered silver
studio highlights and high-contrast zebra stripes. Offscreen GUI tests verify
native ray picking, unchanged original feature geometry/display properties,
switching and restoring modes, visibility changes, recomputing, creating
and deleting features, and closing the document. No model or test render
is included in the repository. The actual on-screen selection highlight and
performance in Windows FreeCAD 26.3 still require real-device validation.

### 0.13.1 high-resolution inspection validation

Tests cover both bundled 2048-pixel maps, custom PNG/JPEG, odd-width
images, 4096-pixel input, and lossless Coin texture round-trips. The GUI
smoke test verifies temporary mesh refinement and restoration; actual
OpenGL rendering of both modes was also tested using Mesa EGL. Windows
FreeCAD 26.3 GPU performance remains to be verified on the target device.

### 0.14.0 Wrap Curve and same-source Loft validation

Regression cases cover full/partial cylinders, seam crossing, offset,
rotation, closed artwork trimming, straight-extruded ellipses and splines,
unsupported/out-of-bounds targets, and saved/reopened source links. The
same-source Loft test uses disconnected end edges of an open rounded
rectangle Sweep and checks a tangent bridge and saved/reopened section
order. Windows FreeCAD 26.3 still requires real-device validation.

# Campsmith Surface

Experimental FreeCAD-native parametric surface modelling workbench by CAMPSMITH LAB.

Version 0.1.0 — Surface Loft.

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

Guide rails, explicit tangent/curvature constraints, seam control, multiple
loops per profile, and edge-to-edge matching controls are not implemented yet.
The loft calls FreeCAD's Part.makeLoft (Open CASCADE) and does not require MITCAD.

Test target: FreeCAD 26.3 on Windows. Geometry tests passed with the installed Linux FreeCAD 1.0.0
engine (six tests; see tests/test_loft.py); actual Windows GUI testing is still required.

## License

LGPL-2.1-or-later, consistent with CAMPSMITH SheetMetal. See the included license.

# SPDX-License-Identifier: LGPL-2.1-or-later
import FreeCADGui as Gui

class CampsmithSurfaceWorkbench(Workbench):
    MenuText = "Campsmith Surface"
    ToolTip = "Parametric surface modelling tools"
    from campsmith_surface import icon_path
    Icon = icon_path("workbench.svg")

    def Initialize(self):
        # Importing PartGui registers the genuine native commands before the toolbar is built.
        # Do not switch workbenches or wrap the native geometry result.
        import PartGui
        from campsmith_surface import gui
        gui.register_commands()
        curves = ["CampsmithSurface_Sketch", "CampsmithSurface_BlendCurve", "CampsmithSurface_ProjectedCurve"]
        create = ["CampsmithSurface_Loft", "CampsmithSurface_Extrude", "CampsmithSurface_Sweep", "CampsmithSurface_Revolve", "CampsmithSurface_Patch", "CampsmithSurface_Boundary"]
        edit = ["CampsmithSurface_Stitch", "CampsmithSurface_Trim", "Part_Offset", "Part_Thickness", "CampsmithSurface_Mirror", "CampsmithSurface_Fillet"]
        self.appendToolbar("Campsmith Create Curve", curves)
        self.appendToolbar("Campsmith Create Surface", create)
        self.appendToolbar("Campsmith Edit Surface", edit)
        self.appendMenu("Campsmith Surface", curves + create + edit)

    def GetClassName(self):
        return "Gui::PythonWorkbench"

Gui.addWorkbench(CampsmithSurfaceWorkbench())

# SPDX-License-Identifier: LGPL-2.1-or-later
import FreeCADGui as Gui

class CampsmithSurfaceWorkbench(Workbench):
    MenuText = "Campsmith Surface"
    ToolTip = "Parametric surface modelling tools"
    from campsmith_surface import icon_path
    Icon = icon_path("workbench.svg")

    def Initialize(self):
        from campsmith_surface import gui
        gui.register_commands()
        commands = ["CampsmithSurface_Sketch", "CampsmithSurface_Loft", "CampsmithSurface_Extrude", "CampsmithSurface_BlendCurve", "CampsmithSurface_Patch", "CampsmithSurface_Boundary", "CampsmithSurface_Stitch"]
        self.appendToolbar("Campsmith Surface", commands)
        self.appendMenu("Campsmith Surface", commands)

    def GetClassName(self):
        return "Gui::PythonWorkbench"

Gui.addWorkbench(CampsmithSurfaceWorkbench())

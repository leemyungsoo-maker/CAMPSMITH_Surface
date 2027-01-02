# SPDX-License-Identifier: LGPL-2.1-or-later
"""No real GUI required: ensure the two commands in our workbench are independent."""
import runpy,sys,types,unittest
from pathlib import Path
from unittest.mock import patch

class IndependentWallToolbar(unittest.TestCase):
    def test_independent_wall_commands(self):
        toolbars={};menus={};workbenches=[];events=[]
        class Workbench:
            def appendToolbar(self,name,commands):toolbars[name]=commands
            def appendMenu(self,name,commands):menus[name]=commands
        class PartGui(types.ModuleType):
            pass
        gui=types.ModuleType("FreeCADGui")
        gui.addWorkbench=lambda wb:workbenches.append(wb)
        native=PartGui("PartGui")
        command_module=types.ModuleType("campsmith_surface.gui")
        command_module.register_commands=lambda:events.append("registered")
        import campsmith_surface
        with patch.dict(sys.modules,{"FreeCADGui":gui,"PartGui":native,"campsmith_surface.gui":command_module}), patch.object(campsmith_surface,"gui",command_module,create=True):
            runpy.run_path(str(Path(__file__).resolve().parents[1]/"InitGui.py"),init_globals={"Workbench":Workbench})
            workbenches[0].Initialize()
        self.assertEqual(events,["registered"])
        edit=toolbars["Campsmith Edit Surface"]
        self.assertIn("CampsmithSurface_Trim",edit)
        self.assertIn("CampsmithSurface_GeometryCheck",edit)
        self.assertEqual(toolbars["Campsmith View"],["CampsmithSurface_StandardView","CampsmithSurface_ReflectionView","CampsmithSurface_ZebraView","CampsmithSurface_ViewSettings"])
        self.assertIn("CampsmithSurface_GeometryCheck",menus["Campsmith Surface"])
        self.assertEqual(edit.index("CampsmithSurface_Unstitch"),edit.index("CampsmithSurface_Stitch")+1)
        self.assertIn("CampsmithSurface_ProjectedCurve",toolbars["Campsmith Create Curve"])
        self.assertIn("CampsmithSurface_Offset",edit)
        self.assertIn("CampsmithSurface_Thickness",edit)
        self.assertIn("CampsmithSurface_Offset",menus["Campsmith Surface"])
        self.assertIn("CampsmithSurface_Thickness",menus["Campsmith Surface"])
        self.assertNotIn("Part_Offset",edit)
        self.assertNotIn("Part_Thickness",edit)
if __name__=="__main__":unittest.main()

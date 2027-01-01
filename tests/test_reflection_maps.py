# SPDX-License-Identifier: LGPL-2.1-or-later
import unittest
from campsmith_surface.reflection_view import _texture_ascii, make_effect
import FreeCAD
from pivy import coin


class ReflectionMaps(unittest.TestCase):
    def test_inline_texture_maps(self):
        for mode in ("Reflection View","Zebra View"):
            data=_texture_ascii(mode)
            self.assertIn("image 512 512 3",data)
            self.assertEqual(data.count("0x"),512*512)
            effect=make_effect(mode)
            self.assertEqual(effect.getNumChildren(),5)
            self.assertEqual(str(effect.getChild(3).getTypeId().getName()),"Texture2")
            self.assertEqual(str(effect.getChild(4).getTypeId().getName()),"TextureCoordinateEnvironment")
        self.assertNotEqual(_texture_ascii("Reflection View"),_texture_ascii("Zebra View"))
        self.assertIn("0x0d0d0d",_texture_ascii("Zebra View"))
        self.assertIn("0xfcfcfc",_texture_ascii("Zebra View"))

if __name__=="__main__":unittest.main()

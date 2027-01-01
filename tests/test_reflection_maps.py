# SPDX-License-Identifier: LGPL-2.1-or-later
import struct
import tempfile
import unittest
from pathlib import Path
import FreeCAD
from pivy import coin
from campsmith_surface.reflection_view import (
    make_effect, texture_path, read_environment_image, _binary_texture_data,
    _parse_texture, _qt_gui, _image_pixels
)


def image_field(texture, path):
    output=coin.SoOutput()
    assert output.openFile(str(path))
    output.setBinary(True)
    writer=coin.SoWriteAction(output)
    writer.apply(texture)
    output.closeFile()
    data=Path(path).read_bytes()
    tag=struct.pack(">I",5)+b"image\0\0\0"
    offset=data.index(tag)+len(tag)
    w,h,c=struct.unpack_from(">III",data,offset)
    return w,h,c,data[offset+12:offset+12+w*h*c]


class ReflectionMaps(unittest.TestCase):
    def test_bundled_2048_maps(self):
        with tempfile.TemporaryDirectory() as tmp:
            image_values=[]
            for mode in ("Reflection View","Zebra View"):
                image=read_environment_image(texture_path(mode))
                self.assertEqual((image.width(),image.height()),(2048,2048))
                effect=make_effect(mode)
                self.assertEqual(effect.getNumChildren(),5)
                self.assertEqual(str(effect.getChild(3).getTypeId().getName()),"Texture2")
                self.assertEqual(str(effect.getChild(4).getTypeId().getName()),"TextureCoordinateEnvironment")
                w,h,c,pixels=image_field(effect.getChild(3),Path(tmp)/"image.iv")
                self.assertEqual((w,h,c),(2048,2048,3))
                self.assertEqual(pixels,_image_pixels(image))
                image_values.append(pixels[:4096])
            self.assertNotEqual(*image_values)

    def test_real_custom_png_and_jpg_odd_width(self):
        QtGui=_qt_gui()
        image=QtGui.QImage(5,3,QtGui.QImage.Format_RGB32)
        for y in range(3):
            for x in range(5):
                image.setPixelColor(x,y,QtGui.QColor(25*x,80*y,200-10*x))
        with tempfile.TemporaryDirectory() as tmp:
            for suffix in (".png",".jpg"):
                path=Path(tmp)/("ordinary"+suffix)
                self.assertTrue(image.save(str(path)))
                decoded=read_environment_image(path)
                tex=make_effect("Reflection View",str(path)).getChild(3)
                w,h,c,pixels=image_field(tex,Path(tmp)/"out.iv")
                self.assertEqual((w,h,c),(5,3,3))
                self.assertEqual(pixels,_image_pixels(decoded))
                if suffix==".png":
                    # bottom-left pixel, then bottom row; padding removed
                    self.assertEqual(pixels[:3],bytes((0,160,200)))

    def test_full_4096_and_size_rejection(self):
        QtGui=_qt_gui()
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"4096.png"
            image=QtGui.QImage(4096,4096,QtGui.QImage.Format_RGB32)
            image.fill(QtGui.QColor(35,177,242))
            self.assertTrue(image.save(str(path)))
            decoded=read_environment_image(path)
            data=_binary_texture_data(decoded)
            self.assertLess(len(data),51_000_000)
            texture=_parse_texture(data)
            w,h,c,pixels=image_field(texture,Path(tmp)/"large.iv")
            self.assertEqual((w,h,c),(4096,4096,3))
            self.assertEqual(pixels[:3],bytes((35,177,242)))
            self.assertEqual(pixels[-3:],bytes((35,177,242)))
            path=Path(tmp)/"too_wide.png"
            image=QtGui.QImage(4097,3,QtGui.QImage.Format_RGB32)
            image.fill(QtGui.QColor(0,0,0))
            self.assertTrue(image.save(str(path)))
            with self.assertRaisesRegex(ValueError,"4096"):
                read_environment_image(path)


if __name__=="__main__":unittest.main()

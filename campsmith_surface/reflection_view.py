# SPDX-License-Identifier: LGPL-2.1-or-later
"""Transient reflection/zebra shading of native FreeCAD BRep face nodes.

The existing face nodes, topology, picking, edge rendering
and document features are not replaced. The texture state is scoped to the
native face separator. Standard View removes only our inserted nodes.
"""
from pathlib import Path
import struct
import tempfile
import os

MODES = ("Standard View", "Reflection View", "Zebra View")
TEXTURES = {"Reflection View": "studio.png", "Zebra View": "zebra.png"}
_NODE_NAME = "CampsmithSurfaceViewEffect"


def texture_path(mode):
    return str(Path(__file__).resolve().parent / "textures" / TEXTURES[mode])


MAX_TEXTURE_SIZE = 4096


def _qt_gui():
    # Match FreeCAD's PySide version; do not require Pillow or simage.
    try:
        from PySide import QtGui
    except ImportError:
        try:
            from PySide6 import QtGui
        except ImportError:
            from PySide2 import QtGui
    return QtGui


def read_environment_image(filename):
    """Read arbitrary PNG or JPEG using FreeCAD's Qt image codecs."""
    QtGui = _qt_gui()
    path = Path(filename)
    if not path.is_file():
        raise ValueError("Environment image not found: " + str(path))
    if path.suffix.lower() not in (".png", ".jpg", ".jpeg"):
        raise ValueError("Choose a PNG or JPG environment image.")
    reader = QtGui.QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and max(size.width(), size.height()) > MAX_TEXTURE_SIZE:
        raise ValueError("Environment image must be at most 4096 × 4096 pixels.")
    image = reader.read()
    if image.isNull():
        raise ValueError("Cannot read environment image: " + reader.errorString())
    if not (0 < image.width() <= MAX_TEXTURE_SIZE and 0 < image.height() <= MAX_TEXTURE_SIZE):
        raise ValueError("Environment image must be at most 4096 × 4096 pixels.")
    return image


def _uints(*values):
    return struct.pack(">" + "I"*len(values), *values)


def _coin_string(value):
    return _uints(len(value)) + value + b"\0"*((-len(value))%4)


def _image_pixels(image):
    QtGui = _qt_gui()
    fmt = getattr(QtGui.QImage, "Format_RGB888", None)
    if fmt is None:
        fmt = QtGui.QImage.Format.Format_RGB888
    rgb = image.convertToFormat(fmt)
    width,height = rgb.width(),rgb.height()
    stride = rgb.bytesPerLine()
    bits = rgb.constBits()
    if hasattr(bits, "setsize"):
        bits.setsize(stride*height)
    raw = memoryview(bits)
    # Inventor SFImage stores packed scanlines bottom-up. Qt may pad each
    # row to 32-bit alignment for non-power-of-two custom image widths.
    return b"".join(raw[j*stride:j*stride+width*3]
                    for j in reversed(range(height)))


def _binary_texture_data(image):
    """Native Inventor 2.1 binary Texture2/SFImage, not an ASCII pixel dump.

    The binary encoding is 32-bit big-endian dimensions/component count,
    followed by packed RGB bytes and 4-byte alignment. This avoids hundreds
    of MB of hex strings for a 4096 texture, and needs no Coin image codec.
    """
    w,h = image.width(),image.height()
    pixels = _image_pixels(image)
    if len(pixels) != w*h*3:
        raise ValueError("Could not read environment pixels.")
    return (b"#Inventor V2.1 binary  \n" + _coin_string(b"Texture2") +
            _uints(0, 1) + _coin_string(b"image") + _uints(w, h, 3) +
            pixels + b"\0"*((-len(pixels))%4) + _uints(0))


def _parse_texture(data):
    from pivy import coin
    # Recent Pivy accepts an arbitrary binary buffer directly. Older
    # bindings may only accept text; let the native Coin file reader
    # consume the same binary data from a temporary file in that case.
    parsed = None
    try:
        inp = coin.SoInput()
        inp.setBuffer(data)
        parsed = coin.SoDB.readAll(inp)
    except (TypeError, ValueError, UnicodeError, RuntimeError):
        pass
    if parsed is None or parsed.getNumChildren()!=1:
        path = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".iv", delete=False) as output:
                output.write(data)
                path = output.name
            inp = coin.SoInput()
            if not inp.openFile(path):
                raise ValueError("Could not load environment texture data.")
            try:
                parsed = coin.SoDB.readAll(inp)
            finally:
                inp.closeFile()
        finally:
            if path:
                try: os.remove(path)
                except OSError: pass
    if parsed is None or parsed.getNumChildren()!=1:
        raise ValueError("Could not create the environment texture.")
    texture = parsed.getChild(0)
    if _type(texture)!="Texture2":
        raise ValueError("Could not create the environment texture.")
    texture.model.setValue(coin.SoTexture2.MODULATE)
    texture.wrapS.setValue(coin.SoTexture2.CLAMP)
    texture.wrapT.setValue(coin.SoTexture2.CLAMP)
    return texture


def _texture_node(mode, custom_path=None):
    filename = custom_path if mode == "Reflection View" and custom_path else texture_path(mode)
    return _parse_texture(_binary_texture_data(read_environment_image(filename)))


def _key(node):
    # SWIG can return different Python wrappers for the same native Coin node.
    return int(node.this)


def _type(node):
    return str(node.getTypeId().getName())


def _native_face_parents(root):
    """Find the separator immediately containing a native BRep face set.

    Don't texture edge/point sets, sketches, selection overlays, or arbitrary
    user Coin objects. Follow all display-mode switches (including Shaded
    and Flat Lines), but visit shared DAG nodes only once.
    """
    pending = [root]
    seen = set()
    while pending:
        group = pending.pop()
        if not hasattr(group, "getNumChildren") or _key(group) in seen:
            continue
        seen.add(_key(group))
        if str(group.getName()) == _NODE_NAME:
            continue
        children = [group.getChild(i) for i in range(group.getNumChildren())]
        if _type(group) == "Separator" and any(
                _type(n)=="SoBrepFaceSet" and
                (not hasattr(n,"coordIndex") or n.coordIndex.getNum()>0) for n in children):
            yield group
            # This is the native scoped face render group; no need to scan
            # its material/texture branches.
            continue
        pending.extend(children)


def make_effect(mode, custom_path=None):
    from pivy import coin
    if mode not in TEXTURES:
        raise ValueError("Unknown environment view mode.")
    filename = Path(custom_path if mode == "Reflection View" and custom_path else texture_path(mode))
    if not filename.is_file():
        raise ValueError("Missing environment texture: " + filename.name)
    effect = coin.SoGroup()
    effect.setName(_NODE_NAME)
    # BASE_COLOR lets the baked environment supply the apparent lighting.
    # The original material/lighting are restored implicitly at the end of
    # the native SoSeparator. PER_FACE intentionally avoids the native BRep
    # selection material-remapping path for OVERALL/PER_PART that disables
    # the texture on the entire face set. The native explicit overlay path
    # then renders the selected face with its configured highlight color.
    # FaceEffects supplies a white material entry for each mesh triangle.
    light = coin.SoLightModel()
    light.model.setValue(coin.SoLightModel.BASE_COLOR)
    material = coin.SoBaseColor()
    material.rgb.setValue(1.,1.,1.)
    binding = coin.SoMaterialBinding()
    binding.value.setValue(coin.SoMaterialBinding.PER_FACE)
    texture = _texture_node(mode, custom_path)
    # Sphere mapping follows the current viewing direction and normals,
    # unlike a texture projected on fixed world coordinates.
    coordinates = coin.SoTextureCoordinateEnvironment()
    for node in (light, binding, material, texture, coordinates):
        effect.addChild(node)
    return effect


class FaceEffects:
    """Own and remove inserted state groups; retain native face-set nodes."""
    def __init__(self, mode, custom_path=None):
        self.effect = make_effect(mode, custom_path)
        self.parents = {}
        self.material = self.effect.getChild(2)
        self._material_count = 1

    def _resize_materials(self, targets):
        # The binding counts tessellation triangles, not topological faces.
        # The same immutable white palette can be shared by every face group.
        # Grow before inserting it or rendering a rebuilt, finer mesh; never
        # shrink during inspection, avoiding per-frame material invalidation.
        count = 1
        for parent in targets.values():
            for i in range(parent.getNumChildren()):
                face = parent.getChild(i)
                if _type(face) == "SoBrepFaceSet":
                    count = max(count, face.coordIndex.getNum() // 4)
        if count > self._material_count:
            # Native BRep faces have three coordinate indices and a -1
            # separator per triangle. White per-face entries avoid missing
            # material indices when Coin renders the original mesh.
            for start in range(self._material_count, count, 65536):
                n = min(65536, count-start)
                self.material.rgb.setValues(start, [(1.,1.,1.)]*n)
            self._material_count = count

    def synchronize(self, roots):
        targets = {}
        for root in roots:
            if root is None:
                continue
            for parent in _native_face_parents(root):
                targets[_key(parent)] = parent
        self._resize_materials(targets)
        for key, parent in list(self.parents.items()):
            if key not in targets:
                self._release(parent)
                del self.parents[key]
        for key, parent in targets.items():
            if parent.findChild(self.effect) < 0:
                # Insert immediately before the original face node, below
                # native draw-style, material and explicit normal binding.
                for i in range(parent.getNumChildren()):
                    if _type(parent.getChild(i)) == "SoBrepFaceSet":
                        parent.insertChild(self.effect, i)
                        break
            if key not in self.parents:
                # getChild() wrappers do not own native references. Retain
                # the node until cleanup even if the ViewProvider is deleted
                # or rebuilds its graph between timer ticks.
                parent.ref()
                self.parents[key] = parent
        return len(self.parents)

    def _remove(self, parent):
        try:
            index = parent.findChild(self.effect)
            if index >= 0:
                parent.removeChild(index)
        except Exception:
            # The GUI may already have disposed the document.
            pass

    def _release(self, parent):
        try:
            self._remove(parent)
        finally:
            parent.unref()

    def clear(self):
        for parent in self.parents.values():
            self._release(parent)
        self.parents.clear()

# SPDX-License-Identifier: LGPL-2.1-or-later
"""Transient reflection/zebra shading of native FreeCAD BRep face nodes.

The existing face nodes, topology, picking, edge rendering, view properties
and document features are not replaced. The texture state is scoped to the
native face separator. Standard View removes only our inserted nodes.
"""
from pathlib import Path
from functools import lru_cache
import struct
import zlib

MODES = ("Standard View", "Reflection View", "Zebra View")
TEXTURES = {"Reflection View": "studio.png", "Zebra View": "zebra.png"}
_NODE_NAME = "CampsmithSurfaceViewEffect"


def texture_path(mode):
    return str(Path(__file__).resolve().parent / "textures" / TEXTURES[mode])


@lru_cache(maxsize=2)
def _texture_ascii(mode):
    """Decode our generated RGB PNG as an Inventor image.

    Coin builds without simage (including some FreeCAD distributions) cannot
    load PNG filenames. Use its native inline SFImage parser instead. The
    bundled generator writes RGB8, non-interlaced, filter-0 PNGs only.
    """
    data = Path(texture_path(mode)).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Invalid bundled sphere map.")
    offset = 8
    width = height = 0
    blocks = []
    while offset+12 <= len(data):
        size = struct.unpack_from(">I",data,offset)[0]
        kind = data[offset+4:offset+8]
        payload = data[offset+8:offset+8+size]
        offset += 12+size
        if kind == b"IHDR":
            width,height,depth,color,compression,filter_method,interlace = struct.unpack(">IIBBBBB",payload)
            if (depth,color,compression,filter_method,interlace)!=(8,2,0,0,0):
                raise ValueError("Unsupported bundled map format.")
        elif kind == b"IDAT":
            blocks.append(payload)
        elif kind == b"IEND":
            break
    if not (0<width<=1024 and 0<height<=1024):
        raise ValueError("Invalid bundled map dimensions.")
    stride = width*3+1
    raw = zlib.decompress(b"".join(blocks))
    if len(raw)!=height*stride or any(raw[j*stride]!=0 for j in range(height)):
        raise ValueError("Unexpected bundled map pixel format.")
    # SFImage is bottom-up, while PNG scanlines are top-down.
    rows = []
    for j in reversed(range(height)):
        row = raw[j*stride+1:(j+1)*stride]
        rows.append(" ".join("0x"+row[i:i+3].hex() for i in range(0,len(row),3)))
    return ("#Inventor V2.1 ascii\nTexture2 { model MODULATE wrapS CLAMP wrapT CLAMP "
            "image %d %d 3\n%s\n}\n" % (width,height,"\n".join(rows)))


def _texture_node(mode):
    from pivy import coin
    inp = coin.SoInput()
    inp.setBuffer(_texture_ascii(mode))
    parsed = coin.SoDB.readAll(inp)
    if parsed is None or parsed.getNumChildren()!=1:
        raise ValueError("Could not load the bundled environment map.")
    texture = parsed.getChild(0)
    if _type(texture)!="Texture2":
        raise ValueError("Could not create the environment texture.")
    return texture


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


def make_effect(mode):
    from pivy import coin
    if mode not in TEXTURES:
        raise ValueError("Unknown environment view mode.")
    filename = Path(texture_path(mode))
    if not filename.is_file():
        raise ValueError("Missing environment texture: " + filename.name)
    effect = coin.SoGroup()
    effect.setName(_NODE_NAME)
    # BASE_COLOR lets the baked environment supply the apparent lighting.
    # The original material/lighting are restored implicitly at the end of
    # the native SoSeparator. Use MODULATE, not DECAL, so FreeCAD's native
    # per-face highlight colors can still modulate the texture.
    light = coin.SoLightModel()
    light.model.setValue(coin.SoLightModel.BASE_COLOR)
    material = coin.SoBaseColor()
    material.rgb.setValue(1.,1.,1.)
    binding = coin.SoMaterialBinding()
    binding.value.setValue(coin.SoMaterialBinding.OVERALL)
    texture = _texture_node(mode)
    # Sphere mapping follows the current viewing direction and normals,
    # unlike a texture projected on fixed world coordinates.
    coordinates = coin.SoTextureCoordinateEnvironment()
    for node in (light, binding, material, texture, coordinates):
        effect.addChild(node)
    return effect


class FaceEffects:
    """Own and remove inserted state groups; retain native face-set nodes."""
    def __init__(self, mode):
        self.effect = make_effect(mode)
        self.parents = {}

    def synchronize(self, roots):
        targets = {}
        for root in roots:
            if root is None:
                continue
            for parent in _native_face_parents(root):
                targets[_key(parent)] = parent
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

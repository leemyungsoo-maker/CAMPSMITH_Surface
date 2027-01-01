# SPDX-License-Identifier: LGPL-2.1-or-later
"""Generate original, license-free-to-use CAMPSMITH reflection textures.

No photos, HDRIs, fonts or third party assets are used. Images are 2D
environment sphere maps intended for Coin's SoTextureCoordinateEnvironment.
"""
from math import exp, sin, pi, sqrt
from pathlib import Path
import struct
import zlib

SIZE = 2048
OUT = Path(__file__).resolve().parents[1] / "campsmith_surface" / "textures"


def clamp(value, low=0., high=1.):
    return max(low, min(high, value))


def smooth(edge0, edge1, value):
    t = clamp((value-edge0)/(edge1-edge0))
    return t*t*(3-2*t)


def rect(x,y,cx,cy,hw,hh,soft):
    return (1-smooth(hw-soft,hw+soft,abs(x-cx))) * (1-smooth(hh-soft,hh+soft,abs(y-cy)))


def studio(x, y):
    # Smooth charcoal horizon and pale ceiling. The bright, elongated
    # rectangular panels provide clear highlights without noisy scenery.
    radial = sqrt(x*x+y*y)
    tilt = y + .19*x
    base = .13 + .28*smooth(-.65,.68,tilt)
    base += .09*exp(-((tilt+.30)/.24)**2)
    ceiling = .30*smooth(.15,.85,tilt)
    # Broad softbox above; narrow strip light + secondary rim reflection.
    upper = rect(x, tilt, -.10, .39, .80, .20, .045)
    strip = rect(x, tilt, .03, -.13, .92, .049, .012)
    rim = rect(x, tilt, .43, -.60, .58, .095, .025)
    vertical = rect(x+.28*y, y, -.73, .04, .045, .68, .015)
    level = clamp(base+ceiling+.52*upper+.60*strip+.43*rim+.25*vertical)
    # Avoid a hard edge at the unused corners of the sphere-map disk.
    fade = smooth(.96,1.08,radial)
    level = level*(1-fade)+.18*fade
    return (round(255*level*.965), round(255*level*.985), round(255*level))


def zebra(x, y):
    # The sphere map has twelve alternating bright/dark bands across its
    # diameter. A small transition antialiases the stripe edges.
    tilt = y + .23*x
    wave = sin(2*pi*3*tilt)
    amount = smooth(-.075,.075,wave)
    level = round(13 + 239*amount)
    return (level,level,level)


def write_png(path, fn):
    rows=[]
    for j in range(SIZE):
        y=1-2*(j+.5)/SIZE
        row=bytearray([0])
        for i in range(SIZE):
            x=2*(i+.5)/SIZE-1
            row.extend(fn(x,y))
        rows.append(row)
    def chunk(kind, data):
        return struct.pack(">I",len(data))+kind+data+struct.pack(">I",zlib.crc32(kind+data)&0xffffffff)
    png=b"\x89PNG\r\n\x1a\n"
    png+=chunk(b"IHDR",struct.pack(">IIBBBBB",SIZE,SIZE,8,2,0,0,0))
    png+=chunk(b"IDAT",zlib.compress(b"".join(rows),9))
    png+=chunk(b"IEND",b"")
    path.write_bytes(png)


if __name__=="__main__":
    OUT.mkdir(parents=True,exist_ok=True)
    write_png(OUT/"studio.png",studio)
    write_png(OUT/"zebra.png",zebra)

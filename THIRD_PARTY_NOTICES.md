# Third-party references

Trim Surface and Projected Curve are independent Python implementations for
FreeCAD's OCCT bindings, informed by the following MitCad source and
documentation (MIT-licensed):

- https://github.com/mitcad/Mitcad/blob/main/geometry/src/surface_edits.cpp
- https://github.com/mitcad/Mitcad/blob/main/geometry/src/tool.cpp
- https://github.com/mitcad/Mitcad/blob/main/geometry/src/nearest_curve.cpp
- https://github.com/mitcad/Mitcad/blob/main/core/model-api/src/reference/sketch-3d.md
- https://github.com/mitcad/Mitcad/blob/main/core/model-api/src/reference/sweeps-surfaces.md
- https://github.com/mitcad/Mitcad/blob/main/app/commands/SweepCommands.cpp

Full Round Fillet sizing is also informed by the three-face tangent-circle
algorithm in the following MIT-licensed MitCad files:

- https://github.com/mitcad/Mitcad/blob/main/geometry/src/full_round.cpp
- https://github.com/mitcad/Mitcad/blob/main/geometry/src/dressup.cpp

MitCad is not bundled or required to run this workbench. The CAMPSMITH
Surface workbench retains its LGPL-2.1-or-later license.

## MitCad upstream license

MIT License

Copyright (c) 2026 MitCad contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

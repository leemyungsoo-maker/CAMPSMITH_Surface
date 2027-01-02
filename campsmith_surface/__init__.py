# SPDX-License-Identifier: LGPL-2.1-or-later
from pathlib import Path

__version__ = "0.15.0"

# Same shading for all surface modelling commands.
SURFACE_COLOR = (0.25, 0.68, 0.77)
SURFACE_LINE_COLOR = (0.12, 0.25, 0.29)

def icon_path(name):
    return str(Path(__file__).resolve().parent / "icons" / name)

# SPDX-License-Identifier: LGPL-2.1-or-later
from pathlib import Path

__version__ = "0.5.0"

def icon_path(name):
    return str(Path(__file__).resolve().parent / "icons" / name)

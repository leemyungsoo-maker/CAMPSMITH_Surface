# SPDX-License-Identifier: LGPL-2.1-or-later
"""Theme-aware task-panel status messages; ordinary instructions stay normal."""
try:
    from PySide import QtWidgets, QtGui
except ImportError:
    try:
        from PySide6 import QtWidgets, QtGui
    except ImportError:
        from PySide2 import QtWidgets, QtGui


class StatusLabel(QtWidgets.QLabel):
    """Reset error color on each normal message, without changing the theme."""

    def __init__(self, text=""):
        super().__init__(text)
        self.is_error = False
        self.revision = 0

    def setText(self, text, *, error=False):
        self.is_error = bool(error)
        self.revision += 1
        if self.is_error:
            background = self.palette().color(QtGui.QPalette.Window)
            color = "#ff7474" if background.lightness() < 128 else "#c62828"
            self.setStyleSheet("color: " + color + ";")
        else:
            self.setStyleSheet("")
        super().setText(text)

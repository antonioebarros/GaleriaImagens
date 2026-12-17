"""Exclusive tool palette for the image editor."""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QButtonGroup, QFrame, QToolButton, QVBoxLayout

# Paths on a 24 x 24 grid, painted with the active theme.
TOOLS = {
    "pan": ("Navegar", "M12 2v20M2 12h20M9 5l3-3 3 3M9 19l3 3 3-3M5 9l-3 3 3 3M19 9l3 3-3 3"),
    "select": ("Seleção", "M3 7V3h4M10 3h4M17 3h4v4M21 10v4M21 17v4h-4M14 21h-4M7 21H3v-4M3 14v-4"),
    "crop": ("Recortar", "M6 2v16h16M2 6h16v16M10 14L22 2"),
    "brush": ("Pincel", "M9 14Q6 11 4 16L2 21Q10 22 10 16ZM9 13L19 2Q23 1 22 5L11 16"),
    "eraser": ("Borracha", "M9 20L2 13 13 2 21 10 11 20ZM7 8l8 8M10 20h12"),
    "text": ("Texto", "M4 7V4h16v3M12 4v16M8 20h8"),
}


def tool_icon(path, theme):
    icon = QIcon()
    for state, color in ((QIcon.Off, theme.text_secondary), (QIcon.On, theme.accent_blue)):
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
               f'<path fill="none" stroke="{color}" stroke-width="1.8" '
               f'stroke-linecap="round" stroke-linejoin="round" d="{path}"/></svg>')
        pixmap = QPixmap(48, 48)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        QSvgRenderer(svg.encode()).render(painter)
        painter.end()
        icon.addPixmap(pixmap, QIcon.Normal, state)
    return icon


class ToolPalette(QFrame):
    changed = Signal()

    def __init__(self, theme):
        super().__init__()
        self.setObjectName("EditorPanel")
        layout = QVBoxLayout(self)
        layout.setSpacing(6)
        self.group = QButtonGroup(self)
        self.buttons = {}
        for mode, (name, path) in TOOLS.items():
            button = QToolButton()
            button.setText(name)
            button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            button.setIcon(tool_icon(path, theme))
            button.setIconSize(QSize(24, 24))
            button.setFixedSize(84, 64)
            button.setCheckable(True)
            button.setProperty("mode", mode)
            self.group.addButton(button)
            self.buttons[mode] = button
            layout.addWidget(button)
        layout.addStretch()
        self.buttons["pan"].setChecked(True)
        self.group.buttonClicked.connect(lambda _: self.changed.emit())

    @property
    def mode(self):
        return self.group.checkedButton().property("mode")

"""Live appearance controls."""

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractButton, QApplication, QButtonGroup, QComboBox, QDialog, QGridLayout, QLabel, QPushButton, QSlider,
)

from galeria.themes import THEMES
from galeria.themes.appearance import Appearance, COLORS


class AppearanceDialog(QDialog):
    changed = Signal(object)

    def __init__(self, parent, current: Appearance):
        super().__init__(parent)
        self.setWindowTitle("Aparência")
        grid = QGridLayout(self)
        grid.setContentsMargins(24, 24, 24, 24)
        grid.setSpacing(12)
        grid.addWidget(QLabel("Tema"), 0, 0, 1, 4)
        self.palette_box = QComboBox()
        self.palette_box.setAccessibleName("Tema")
        self.palette_box.addItems(["Fósforo", *THEMES])
        self.palette_box.setCurrentText(current.palette)
        grid.addWidget(self.palette_box, 1, 0, 1, 4)
        self.caption = QLabel()
        grid.addWidget(self.caption, 2, 0, 1, 4)
        self.colors = QButtonGroup(self)
        for i, (name, color) in enumerate(COLORS.items()):
            button = QPushButton()
            button.setAutoDefault(False)
            button.setAccessibleName(name)
            button.setToolTip(name)
            button.setCheckable(True)
            button.setFixedSize(56, 36)
            button.setStyleSheet(f"""
                QPushButton {{ background: {color}; color: #111315; font-weight: bold;
                               border: 2px solid transparent; padding: 0; }}
                QPushButton:hover, QPushButton[keyboardFocus="true"]:focus {{ border-color: #777980; }}
            """)
            self.colors.addButton(button, i)
            button.setChecked(name == current.color)
            grid.addWidget(button, 3 + i // 4, i % 4)
        self.level = QLabel()
        grid.addWidget(self.level, 5, 0, 1, 4)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setAccessibleName("Brilho ambiente")
        self.slider.setRange(0, 100)
        self.slider.setValue(current.brightness)
        grid.addWidget(self.slider, 6, 0, 1, 4)
        self._update()
        self.palette_box.currentTextChanged.connect(self._update)
        self.colors.buttonClicked.connect(self._update)
        self.slider.valueChanged.connect(self._update)

    def _update(self):
        palette = self.palette_box.currentText()
        color = self.colors.checkedButton().accessibleName()
        brightness = self.slider.value()
        self.caption.setText(f"Cor de destaque · {color}")
        self.level.setText(f"Brilho ambiente · {brightness}%")
        for button in self.colors.buttons():
            button.setText("✓" if button.isChecked() else "")
        for widget in (*self.colors.buttons(), self.caption, self.level, self.slider):
            widget.setVisible(palette == "Fósforo")
        self.adjustSize()
        self.changed.emit(Appearance(palette, color, brightness))


class ButtonFocus(QObject):
    """Show a focus ring only when navigating buttons by keyboard."""

    @classmethod
    def install(cls):
        app = QApplication.instance()
        if app.findChild(cls) is None:
            app.installEventFilter(cls(app))

    def eventFilter(self, widget, event):
        kind = event.type()
        if kind in (QEvent.FocusIn, QEvent.MouseButtonPress) and isinstance(widget, QAbstractButton):
            keyboard = kind == QEvent.FocusIn and event.reason() in (
                Qt.TabFocusReason, Qt.BacktabFocusReason, Qt.ShortcutFocusReason,
            )
            if bool(widget.property("keyboardFocus")) != keyboard:
                widget.setProperty("keyboardFocus", keyboard)
                widget.style().unpolish(widget)
                widget.style().polish(widget)
                widget.update()
        return False

"""Inline text controls and the raster used by both preview and editing."""

from math import ceil, cos, radians, sin

from PIL import Image
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QImage, QPainter
from PySide6.QtWidgets import (
    QFontComboBox, QFormLayout, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from galeria.core.image_document import validate_size


class TextTool(QWidget):
    changed = Signal()
    applied = Signal()
    canceled = Signal()

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._content = QPlainTextEdit()
        self._content.setAccessibleName("Texto da imagem")
        self._content.setPlaceholderText("Digite o texto da imagem")
        self._content.setMaximumHeight(70)
        self._content.setLineWrapMode(QPlainTextEdit.NoWrap)
        self._content.textChanged.connect(self.changed)
        layout.addWidget(self._content)

        form = QFormLayout()
        self._font = QFontComboBox()
        self._font.setAccessibleName("Fonte")
        self._font.currentFontChanged.connect(lambda _font: self.changed.emit())
        layout.addWidget(QLabel("Fonte"))
        layout.addWidget(self._font)
        self._size, self._angle = QSpinBox(), QSpinBox()
        self._size.setAccessibleName("Tamanho do texto")
        self._size.setRange(8, 512)
        self._size.setValue(48)
        self._size.setSuffix(" px")
        self._angle.setAccessibleName("Ângulo do texto")
        self._angle.setRange(-180, 180)
        self._angle.setSuffix("°")
        for label, control in (("Tamanho", self._size), ("Ângulo", self._angle)):
            control.valueChanged.connect(lambda _value: self.changed.emit())
            form.addRow(label, control)
        layout.addLayout(form)
        row = QHBoxLayout()
        cancel = QPushButton("Cancelar")
        cancel.clicked.connect(self.canceled)
        row.addWidget(cancel)
        self._apply = QPushButton("Aplicar texto")
        self._apply.setProperty("accent", "primary")
        self._apply.setEnabled(False)
        self._apply.clicked.connect(self.applied)
        row.addWidget(self._apply)
        layout.addLayout(row)

    def focus_input(self) -> None:
        self._content.setFocus()

    def has_draft(self) -> bool:
        return bool(self._content.toPlainText().strip())

    def clear(self) -> None:
        self._content.clear()

    def set_applicable(self, applicable: bool) -> None:
        self._apply.setEnabled(applicable)

    def rasterize(self, color: QColor) -> Image.Image | None:
        content = self._content.toPlainText().strip()
        if not content or not color.isValid():
            return None
        if len(content) > 600:
            raise ValueError("Use até 600 caracteres em cada caixa de texto.")

        font = self._font.currentFont()
        font.setPixelSize(self._size.value())
        metrics = QFontMetrics(font)
        lines = content.splitlines()
        boxes = [metrics.boundingRect(line) for line in lines]
        padding = max(3, metrics.height() // 4)
        left = min(0, *(box.left() for box in boxes))
        right = max(box.right() + 1 for box in boxes)
        width = right - left + 2 * padding
        height = metrics.lineSpacing() * len(lines) + 2 * padding
        validate_size(width, height)

        raster = QImage(width, height, QImage.Format_RGBA8888)
        if raster.isNull():
            raise MemoryError("Não foi possível criar a prévia do texto.")
        raster.fill(Qt.transparent)
        painter = QPainter(raster)
        try:
            painter.setRenderHint(QPainter.TextAntialiasing)
            painter.setFont(font)
            painter.setPen(color)
            for index, line in enumerate(lines):
                baseline = padding + metrics.ascent() + index * metrics.lineSpacing()
                painter.drawText(padding - left, baseline, line)
        finally:
            painter.end()

        pixels = Image.frombytes("RGBA", (width, height), bytes(raster.constBits()))
        bounds = pixels.getbbox()
        if bounds is None:
            return None
        pixels = pixels.crop(bounds)
        angle = self._angle.value()
        if angle:
            theta = radians(angle)
            horizontal, vertical = abs(cos(theta)), abs(sin(theta))
            validate_size(
                ceil(pixels.width * horizontal + pixels.height * vertical) + 2,
                ceil(pixels.width * vertical + pixels.height * horizontal) + 2,
            )
            pixels = pixels.rotate(-angle, expand=True, resample=Image.Resampling.BICUBIC)
            bounds = pixels.getbbox()
            if bounds is not None:
                pixels = pixels.crop(bounds)
        return pixels

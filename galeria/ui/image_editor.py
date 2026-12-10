"""Non-destructive image editor with copy-only export."""

from __future__ import annotations

import os
from collections.abc import Callable

from PIL import Image
from PySide6.QtCore import QRegularExpression, Qt, Signal
from PySide6.QtGui import (
    QColor, QImage, QKeySequence, QPixmap, QRegularExpressionValidator, QShortcut,
)
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox,
    QPushButton, QSlider, QSpinBox, QToolButton, QVBoxLayout, QWidget,
)

from galeria.core.image_document import (
    EXPORT_FORMATS, FORMAT_SUFFIXES, ImageDocument, adjust_image, paint_stroke, place_text,
    resize_image,
)
from galeria.core.scanner import ImageEntry
from galeria.core.volume_paths import volume_relative
from galeria.core.volumes import VolumeInfo, read_mount_ids
from galeria.ui.editor_canvas import EditorCanvas
from galeria.ui.text_tool import TextTool

TOOLS = {
    "Navegar": "pan", "Recortar": "crop", "Pincel": "brush",
    "Borracha": "eraser", "Texto": "text",
}
TOOLS_HELP = {
    "pan": "Gire a roda para ampliar. Segure o botão do meio e arraste para mover a imagem.",
    "crop": "Arraste sobre a área que deseja manter.",
    "brush": "Arraste para pintar.",
    "eraser": "Arraste para tornar a área transparente.",
    "text": "Digite o texto ou clique na imagem para escolher o ponto inicial.",
}
EXPORT_FILTERS = {
    f"{'JPG' if name == 'JPEG' else name} ({' '.join('*' + ext for ext in FORMAT_SUFFIXES[name])})": name
    for name in EXPORT_FORMATS
}


class ImageEditor(QDialog):
    exported = Signal(str)
    trash_requested = Signal()

    def __init__(self, entry: ImageEntry, volume: VolumeInfo, parent: QWidget) -> None:
        super().__init__(parent)
        self.entry = entry
        self.volume = volume
        self._mount_ids = read_mount_ids().get(volume.mountpoint, ())
        volume_relative(volume.mountpoint, entry.path)
        self._document: ImageDocument | None = ImageDocument(entry.path)
        self._text_preview: Image.Image | None = None
        self._validate_mount()
        self.setWindowModality(Qt.WindowModal)
        self.setWindowTitle(f"Editar imagem — {entry.name}")
        self.resize(980, 720)
        self._setup()
        self._render()

    def _setup(self) -> None:
        layout = QVBoxLayout(self)
        toolbar = QHBoxLayout()
        self._undo = QPushButton("Desfazer")
        self._redo = QPushButton("Refazer")
        self._undo.clicked.connect(self._undo_edit)
        self._redo.clicked.connect(self._redo_edit)
        toolbar.addWidget(self._undo)
        toolbar.addWidget(self._redo)
        QShortcut(QKeySequence.Undo, self, activated=self._undo_edit)
        QShortcut(QKeySequence.Redo, self, activated=self._redo_edit)

        transform = QToolButton()
        transform.setText("Transformar")
        transform.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(transform)
        operations = {
            "Girar 90° à esquerda": Image.Transpose.ROTATE_90,
            "Girar 90° à direita": Image.Transpose.ROTATE_270,
            "Espelhar horizontalmente": Image.Transpose.FLIP_LEFT_RIGHT,
            "Espelhar verticalmente": Image.Transpose.FLIP_TOP_BOTTOM,
        }
        for title, operation in operations.items():
            menu.addAction(title, lambda operation=operation: self._apply(lambda img: img.transpose(operation)))
        menu.addSeparator()
        menu.addAction("Redimensionar…", self._resize_image)
        transform.setMenu(menu)
        toolbar.addWidget(transform)

        adjust = QPushButton("Ajustes…")
        adjust.clicked.connect(self._adjust)
        toolbar.addWidget(adjust)
        fit = QPushButton("Ajustar à janela")
        fit.clicked.connect(lambda: self._canvas.fit_image())
        toolbar.addWidget(fit)
        toolbar.addStretch()
        trash = QPushButton("Enviar original à lixeira…")
        trash.clicked.connect(self._confirm_trash)
        toolbar.addWidget(trash)
        layout.addLayout(toolbar)

        tools = QHBoxLayout()
        self._mode = QComboBox()
        self._mode.setAccessibleName("Ferramenta")
        for title, mode in TOOLS.items():
            self._mode.addItem(title, mode)
        self._mode.currentIndexChanged.connect(self._update_tool)
        tools.addWidget(self._mode)
        self._size_label = QLabel("Ponta")
        self._size = QSpinBox()
        self._size.setRange(1, 512)
        self._size.setValue(16)
        self._size.setSuffix(" px")
        self._size.setAccessibleName("Tamanho da ponta")
        self._size.valueChanged.connect(self._update_tool)
        tools.addWidget(self._size_label)
        tools.addWidget(self._size)
        self._color_picker = QPushButton("Cor…")
        self._color_picker.clicked.connect(self._choose_color)
        tools.addWidget(self._color_picker)
        self._hex = QLineEdit("#FFFFFF")
        self._hex.setAccessibleName("Cor hexadecimal")
        self._hex.setPlaceholderText("#RRGGBB")
        self._hex.setMaxLength(7)
        self._hex.setMaximumWidth(108)
        self._hex.setValidator(QRegularExpressionValidator(QRegularExpression("#[0-9A-Fa-f]{6}"), self))
        self._hex.textChanged.connect(self._update_tool)
        tools.addWidget(self._hex)
        tools.addStretch()
        layout.addLayout(tools)

        self._text_tool = TextTool()
        self._text_tool.changed.connect(self._refresh_text_preview)
        self._text_tool.applied.connect(self._commit_text)
        self._text_tool.canceled.connect(self._cancel_text)
        layout.addWidget(self._text_tool)

        self._canvas = EditorCanvas()
        self._canvas.cropped.connect(lambda box: self._apply(lambda img: img.crop(box)))
        self._canvas.stroked.connect(self._paint)
        self._canvas.text_position.connect(self._position_text)
        layout.addWidget(self._canvas, 1)

        footer = QHBoxLayout()
        self._help = QLabel()
        self._help.setObjectName("MutedText")
        self._help.setWordWrap(True)
        footer.addWidget(self._help, 1)
        self._dimensions = QLabel()
        footer.addWidget(self._dimensions)
        self._include_exif = QCheckBox("Manter EXIF")
        self._include_exif.setToolTip("Os metadados podem incluir localização GPS e data da foto.")
        footer.addWidget(self._include_exif)
        export = QPushButton("Salvar cópia…")
        export.setProperty("accent", "primary")
        export.clicked.connect(self._export)
        footer.addWidget(export)
        layout.addLayout(footer)

        if self._document.first_frame_only:
            label = QLabel("A edição e a exportação usam o primeiro quadro da imagem.")
            label.setObjectName("MutedText")
            layout.addWidget(label)
        self._update_tool()

    def _update_tool(self) -> None:
        mode = self._mode.currentData()
        color = QColor(self._hex.text()) if self._hex.hasAcceptableInput() else QColor()
        self._size.setVisible(mode in ("brush", "eraser"))
        self._size_label.setVisible(mode in ("brush", "eraser"))
        self._hex.setVisible(mode in ("brush", "text"))
        self._color_picker.setVisible(mode in ("brush", "text"))
        self._text_tool.setVisible(mode == "text")
        self._canvas.set_tool(mode, self._size.value(), color)
        if mode == "text":
            self._refresh_text_preview()
            return
        self._help.setText(
            "Digite uma cor completa em #RRGGBB." if mode == "brush" and not color.isValid()
            else TOOLS_HELP[mode]
        )

    def _choose_color(self) -> None:
        initial = QColor(self._hex.text()) if self._hex.hasAcceptableInput() else QColor("#FFFFFF")
        picker = QColorDialog(initial, self)
        picker.setOption(QColorDialog.DontUseNativeDialog)
        if picker.exec() == QDialog.Accepted and self._document is not None:
            self._hex.setText(picker.selectedColor().name().upper())

    def _render(self) -> None:
        document = self._document
        if document is None:
            return
        self._canvas.set_image(document.image)
        self._dimensions.setText(f"{document.image.width} × {document.image.height} px")
        self._undo.setEnabled(document.can_undo)
        self._redo.setEnabled(document.can_redo)

    def _apply(self, operation: Callable[[Image.Image], Image.Image]) -> bool:
        if self._document is None:
            return False
        try:
            self._document.apply(operation)
        except (ValueError, OSError, MemoryError) as exc:
            QMessageBox.warning(self, "Edição interrompida", str(exc))
            return False
        self._render()
        return True

    def _undo_edit(self) -> None:
        if self._document is not None:
            self._document.undo()
            self._render()

    def _redo_edit(self) -> None:
        if self._document is not None:
            self._document.redo()
            self._render()

    def _form_dialog(self, title: str) -> tuple[QDialog, QFormLayout, QDialogButtonBox]:
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        layout = QFormLayout(dialog)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Aplicar")
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        return dialog, layout, buttons

    def _resize_image(self) -> None:
        document = self._document
        if document is None:
            return
        dialog, form, buttons = self._form_dialog("Redimensionar")
        ratio = document.image.width / document.image.height
        width, height = QSpinBox(), QSpinBox()
        for field, value in ((width, document.image.width), (height, document.image.height)):
            field.setRange(1, 20_000_000)
            field.setValue(value)
            field.setSuffix(" px")
        lock = QCheckBox("Manter proporção")
        lock.setChecked(True)

        def update(field: QSpinBox, value: float) -> None:
            if lock.isChecked():
                field.blockSignals(True)
                field.setValue(round(value))
                field.blockSignals(False)

        width.valueChanged.connect(lambda value: update(height, value / ratio))
        height.valueChanged.connect(lambda value: update(width, value * ratio))
        form.addRow("Largura", width)
        form.addRow("Altura", height)
        form.addRow(lock)
        form.addRow(buttons)
        if dialog.exec() == QDialog.Accepted:
            self._apply(lambda image: resize_image(image, width.value(), height.value()))
        dialog.deleteLater()

    def _adjust(self) -> None:
        document = self._document
        if document is None:
            return
        dialog, form, buttons = self._form_dialog("Brilho, contraste e saturação")
        preview_image = document.image.copy()
        preview_image.thumbnail((360, 250), Image.Resampling.LANCZOS)
        preview = QLabel()
        preview.setAlignment(Qt.AlignCenter)
        form.addRow(preview)
        controls = []
        for name in ("Brilho", "Contraste", "Saturação"):
            slider = QSlider(Qt.Horizontal)
            slider.setRange(0, 200)
            slider.setValue(100)
            controls.append(slider)
            form.addRow(name, slider)

        def factors() -> tuple[float, ...]:
            return tuple(control.value() / 100 for control in controls)

        def refresh() -> None:
            image = adjust_image(preview_image, *factors())
            pixels = QImage(image.tobytes(), image.width, image.height, image.width * 4, QImage.Format_RGBA8888)
            preview.setPixmap(QPixmap.fromImage(pixels))

        for control in controls:
            control.valueChanged.connect(refresh)
        refresh()
        form.addRow(buttons)
        if dialog.exec() == QDialog.Accepted and factors() != (1, 1, 1):
            self._apply(lambda image: adjust_image(image, *factors()))
        preview.clear()
        dialog.deleteLater()

    def _paint(self, points: list[tuple[int, int]]) -> None:
        erasing = self._mode.currentData() == "eraser"
        if erasing or self._hex.hasAcceptableInput():
            color = (0, 0, 0, 0) if erasing else self._hex.text()
            self._apply(lambda image: paint_stroke(image, points, self._size.value(), color))

    def _position_text(self, position: tuple[int, int]) -> None:
        self._canvas.set_text_position(position)
        if self._text_preview is None:
            self._text_tool.focus_input()

    def _refresh_text_preview(self) -> None:
        if self._document is None:
            return
        color = QColor(self._hex.text()) if self._hex.hasAcceptableInput() else QColor()
        help_text = TOOLS_HELP["text"] if color.isValid() else "Digite uma cor completa em #RRGGBB."
        try:
            preview = self._text_tool.rasterize(color)
        except (ValueError, MemoryError) as exc:
            preview = None
            help_text = str(exc)
        self._text_preview = preview
        self._canvas.set_text_preview(preview)
        self._text_tool.set_applicable(preview is not None)
        self._help.setText(
            "Arraste a caixa para encaixar o texto e clique em Aplicar texto." if preview is not None
            else help_text
        )

    def _commit_text(self) -> bool:
        preview, position = self._text_preview, self._canvas.text_anchor
        if preview is None or position is None:
            return False
        if not self._apply(lambda image: place_text(image, preview, position)):
            return False
        self._cancel_text()
        return True

    def _cancel_text(self) -> None:
        self._text_tool.clear()
        self._canvas.clear_text()
        self._text_preview = None

    def _validate_mount(self) -> None:
        if read_mount_ids().get(self.volume.mountpoint, ()) != self._mount_ids:
            raise ValueError("O volume da imagem foi desmontado ou substituído.")

    def _confirm_trash(self) -> None:
        accepted = QMessageBox.question(
            self, "Enviar original à lixeira",
            "Mover a imagem original para a lixeira deste volume? O editor será fechado "
            "e as alterações que estiverem só em memória serão descartadas.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if accepted == QMessageBox.Yes and self._document is not None:
            self.trash_requested.emit()

    def _export(self) -> None:
        document = self._document
        if document is None:
            return
        stem, _ = os.path.splitext(self.entry.path)
        proposed = stem + " - editada.png"
        index = 2
        while os.path.lexists(proposed):
            proposed = f"{stem} - editada ({index}).png"
            index += 1
        dialog = QFileDialog(self, "Salvar cópia", os.path.dirname(self.entry.path))
        dialog.setOptions(QFileDialog.DontUseNativeDialog | QFileDialog.DontConfirmOverwrite)
        dialog.setAcceptMode(QFileDialog.AcceptSave)
        dialog.setNameFilters(list(EXPORT_FILTERS))
        dialog.selectFile(os.path.basename(proposed))
        accepted = dialog.exec() == QDialog.Accepted
        selected = dialog.selectedFiles()
        format_name = EXPORT_FILTERS.get(dialog.selectedNameFilter(), "PNG")
        dialog.deleteLater()
        if not accepted or not selected or self._document is None:
            return
        destination = selected[0]
        base, extension = os.path.splitext(destination)
        if extension.lower() not in FORMAT_SUFFIXES[format_name]:
            image_suffixes = {suffix for suffixes in FORMAT_SUFFIXES.values() for suffix in suffixes}
            destination = (base if extension.lower() in image_suffixes else destination) + EXPORT_FORMATS[format_name]

        inside_volume = False
        try:
            volume_relative(self.volume.mountpoint, destination, allow_missing=True)
            inside_volume = True
        except (OSError, ValueError):
            if self.volume.is_encrypted:
                answer = QMessageBox.question(
                    self, "Destino fora do volume",
                    "A cópia pode ficar em um disco sem criptografia. Salvar nesse destino?",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
                )
                if answer != QMessageBox.Yes or self._document is None:
                    return

        if self._mode.currentData() == "text" and self._text_preview is not None:
            if not self._commit_text():
                return

        def validate() -> None:
            self._validate_mount()
            if inside_volume:
                volume_relative(self.volume.mountpoint, destination, allow_missing=True)

        try:
            document.export(destination, format_name, include_exif=self._include_exif.isChecked(),
                            validate_destination=validate)
        except (ValueError, OSError, MemoryError) as exc:
            QMessageBox.warning(self, "Não foi possível salvar a cópia", str(exc))
            return
        self.exported.emit(destination)
        self._help.setText(f"Cópia salva em {os.path.basename(destination)}")

    def done(self, result: int) -> None:
        self._document = None
        self._cancel_text()
        self._canvas.discard()
        for child in self.findChildren(QDialog):
            if child.isVisible():
                child.reject()
        super().done(result)

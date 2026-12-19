"""Non-destructive image editor with copy-only export."""

from __future__ import annotations

import os
from collections.abc import Callable

from PIL import Image
from PySide6.QtCore import QRegularExpression, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor, QIcon, QImage, QKeySequence, QPixmap, QRegularExpressionValidator, QShortcut,
)
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QFrame, QGridLayout, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QScrollArea, QMessageBox, QTabWidget,
    QPushButton, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from galeria.core.image_document import (
    EXPORT_FORMATS, FORMAT_SUFFIXES, ImageDocument, adjust_image, paint_stroke, place_text,
    resize_image,
)
from galeria.core.scanner import ImageEntry
from galeria.core.volume_paths import volume_relative
from galeria.core.volumes import VolumeInfo, read_mount_ids
from galeria.themes import Theme
from galeria.ui.editor_canvas import EditorCanvas
from galeria.ui.text_tool import TextTool
from galeria.ui.editor_tools import TOOLS, ToolPalette

TOOLS_HELP = {
    "pan": "Arraste para mover a imagem. Use a roda do mouse para ajustar o zoom.",
    "select": "Arraste um retângulo. Pincel, borracha, texto e ajustes respeitam a seleção.",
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

    def __init__(self, entry: ImageEntry, volume: VolumeInfo, parent: QWidget, theme: Theme) -> None:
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
        self.setWindowFlag(Qt.WindowMaximizeButtonHint)
        self.resize(1160, 760)
        self._setup(theme)
        self._render()

    def _setup(self, theme: Theme) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        toolbar = QHBoxLayout()
        title = QLabel("Editar imagem")
        title.setObjectName("HeaderTitle")
        toolbar.addWidget(title)
        toolbar.addStretch()
        self._undo = QPushButton("↶ Desfazer")
        self._redo = QPushButton("↷ Refazer")
        self._undo.clicked.connect(self._undo_edit)
        self._redo.clicked.connect(self._redo_edit)
        toolbar.addWidget(self._undo)
        toolbar.addWidget(self._redo)
        QShortcut(QKeySequence.Undo, self, activated=self._undo_edit)
        QShortcut(QKeySequence.Redo, self, activated=self._redo_edit)
        self._clean_copy = QCheckBox("Limpar metadados")
        self._clean_copy.setChecked(True)
        self._clean_copy.setToolTip(
            "Remove da cópia EXIF, GPS, comentários, XMP e perfil de cor. "
            "O original permanece intacto. Desmarque para manter EXIF em formatos compatíveis."
        )
        toolbar.addWidget(self._clean_copy)
        export = QPushButton("Salvar cópia…")
        export.setProperty("accent", "primary")
        export.clicked.connect(self._export)
        toolbar.addWidget(export)
        layout.addLayout(toolbar)

        workspace = QHBoxLayout()
        layout.addLayout(workspace, 1)
        self._tools = ToolPalette(theme)
        self._tools.changed.connect(self._update_tool)
        self._tools.changed.connect(lambda: self._tabs.setCurrentIndex(0))
        workspace.addWidget(self._tools)
        self._canvas = EditorCanvas()
        self._canvas.cropped.connect(self._crop)
        self._canvas.selected.connect(self._set_selection)
        self._canvas.stroked.connect(self._paint)
        self._canvas.text_position.connect(self._position_text)
        workspace.addWidget(self._canvas, 1)

        panel = QFrame()
        panel.setObjectName("EditorPanel")
        panel.setMinimumWidth(264)
        properties = QVBoxLayout(panel)
        properties.setContentsMargins(12, 16, 12, 16)
        properties.setSpacing(12)
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(panel)
        self._setup_panels(workspace, scroll)
        self._tool_title = QLabel()
        self._tool_title.setObjectName("HeaderTitle")
        properties.addWidget(self._tool_title)
        self._help = QLabel()
        self._help.setObjectName("MutedText")
        self._help.setWordWrap(True)
        properties.addWidget(self._help)
        self._selection_actions = QWidget()
        selection = QVBoxLayout(self._selection_actions)
        selection.setContentsMargins(0, 0, 0, 0)
        self._selection_size = QLabel()
        selection.addWidget(self._selection_size)
        for name, action in (
            ("Copiar para nova camada", lambda: self._layer_action("extract")),
            ("Recortar todas as camadas", lambda: self._crop(self._document.selection)),
            ("Desmarcar", lambda: self._set_selection(None)),
        ):
            button = QPushButton(name)
            button.clicked.connect(action)
            selection.addWidget(button)
        properties.addWidget(self._selection_actions)
        QShortcut("Ctrl+D", self, activated=lambda: self._set_selection(None))
        tip = QHBoxLayout()
        self._size_label = QLabel("Ponta")
        self._size = QSpinBox()
        self._size.setRange(1, 512)
        self._size.setValue(16)
        self._size.setSuffix(" px")
        self._size.setAccessibleName("Tamanho da ponta")
        self._size.valueChanged.connect(self._update_tool)
        tip.addWidget(self._size_label)
        tip.addWidget(self._size, 1)
        properties.addLayout(tip)
        color = QHBoxLayout()
        self._color_picker = QPushButton("Cor…")
        self._color_picker.clicked.connect(self._choose_color)
        color.addWidget(self._color_picker)
        self._hex = QLineEdit("#FFFFFF")
        self._hex.setAccessibleName("Cor hexadecimal")
        self._hex.setMaxLength(7)
        self._hex.setValidator(QRegularExpressionValidator(QRegularExpression("#[0-9A-Fa-f]{6}"), self))
        self._hex.textChanged.connect(self._update_tool)
        color.addWidget(self._hex)
        properties.addLayout(color)
        self._text_tool = TextTool()
        self._text_tool.changed.connect(self._refresh_text_preview)
        self._text_tool.applied.connect(self._commit_text)
        self._text_tool.canceled.connect(self._cancel_text)
        properties.addWidget(self._text_tool)
        properties.addSpacing(8)
        section = QLabel("Imagem")
        section.setObjectName("SectionTitle")
        properties.addWidget(section)
        adjust = QPushButton("Brilho e cores…")
        adjust.clicked.connect(self._adjust)
        properties.addWidget(adjust)
        resize = QPushButton("Redimensionar…")
        resize.clicked.connect(self._resize_image)
        properties.addWidget(resize)
        actions = QGridLayout()
        for index, (title, operation) in enumerate((
            ("↶ 90°", Image.Transpose.ROTATE_90),
            ("↷ 90°", Image.Transpose.ROTATE_270),
            ("↔ Inverter", Image.Transpose.FLIP_LEFT_RIGHT),
            ("↕ Inverter", Image.Transpose.FLIP_TOP_BOTTOM),
        )):
            button = QPushButton(title)
            button.clicked.connect(lambda _, op=operation, name=title: self._apply(
                lambda img: img.transpose(op), name, whole=True
            ))
            actions.addWidget(button, index // 2, index % 2)
        properties.addLayout(actions)
        properties.addStretch()
        trash = QPushButton("Enviar original à lixeira…")
        trash.setProperty("accent", "danger")
        trash.clicked.connect(self._confirm_trash)
        properties.addWidget(trash)

        footer = QHBoxLayout()
        self._dimensions = QLabel()
        self._dimensions.setObjectName("QuietText")
        footer.addWidget(self._dimensions)
        self._active_layer = QPushButton()
        self._active_layer.setToolTip("Abrir camadas")
        self._active_layer.clicked.connect(lambda: self._tabs.setCurrentIndex(1))
        footer.addWidget(self._active_layer)
        footer.addStretch()
        self._zoom = QLabel()
        self._zoom.setObjectName("ZoomValue")
        self._canvas.zoom_changed.connect(lambda value: self._zoom.setText(f"{value:.0%}"))
        for title, action, hint in (
            ("−", lambda: self._canvas.zoom(0.8), "Reduzir"),
            ("+", lambda: self._canvas.zoom(1.25), "Ampliar"),
            ("100%", self._canvas.actual_size, "Tamanho real"),
            ("Encaixar", self._canvas.fit_image, "Ajustar à janela"),
        ):
            button = QPushButton(title)
            button.setAccessibleName(hint)
            button.setToolTip(hint)
            button.clicked.connect(action)
            footer.addWidget(button)
            if title == "−":
                footer.addWidget(self._zoom)
        layout.addLayout(footer)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)

        if self._document.first_frame_only:
            label = QLabel("A edição e a exportação usam o primeiro quadro da imagem.")
            label.setObjectName("MutedText")
            layout.addWidget(label)
        self._update_tool()

    def _setup_panels(self, workspace, scroll):
        self._tabs = QTabWidget()
        self._tabs.setFixedWidth(292)
        self._tabs.addTab(scroll, "Opções")
        workspace.addWidget(self._tabs)
        layers = QWidget()
        layout = QVBoxLayout(layers)
        self._layers = QListWidget()
        self._layers.setAccessibleName("Camadas de cima para baixo")
        self._layers.currentRowChanged.connect(self._select_layer)
        layout.addWidget(self._layers)
        grid = QGridLayout()
        self._actions = {}
        for i, (key, title) in enumerate((
            ("new", "+ Nova"), ("duplicate", "Duplicar"),
            ("up", "↑ Subir"), ("down", "↓ Descer"),
            ("toggle", "Ocultar"), ("delete", "Excluir"),
        )):
            button = QPushButton(title)
            button.clicked.connect(lambda _, action=key: self._layer_action(action))
            grid.addWidget(button, i // 2, i % 2)
            self._actions[key] = button
        layout.addLayout(grid)
        note = QLabel("A cópia salva combina as camadas visíveis. As camadas separadas ficam nesta sessão.")
        note.setWordWrap(True)
        note.setObjectName("MutedText")
        layout.addWidget(note)
        self._tabs.addTab(layers, "Camadas")
        self._history = QListWidget()
        self._history.setAccessibleName("Histórico de edições")
        self._history.setIconSize(QSize(64, 48))
        self._history.currentRowChanged.connect(self._jump)
        self._tabs.addTab(self._history, "Histórico")

    def _sync_layers(self):
        state = self._document.current
        i = state.active
        active = state.layers[i]
        self._active_layer.setText(active.name + ("" if active.visible else " · oculta"))
        self._actions["toggle"].setText("Ocultar" if active.visible else "Mostrar")
        self._actions["up"].setEnabled(i < len(state.layers) - 1)
        self._actions["down"].setEnabled(i > 0)
        self._actions["delete"].setEnabled(len(state.layers) > 1)
        with QSignalBlocker(self._layers):
            self._layers.clear()
            for layer in reversed(state.layers):
                self._layers.addItem(("●  " if layer.visible else "○  ") + layer.name)
            self._layers.setCurrentRow(len(state.layers) - 1 - i)

    def _select_layer(self, row):
        if row >= 0 and self._document:
            self._document.select_layer(len(self._document.current.layers) - row - 1)
            self._sync_layers()

    def _layer_action(self, action):
        try:
            self._document.layer_action(action)
        except (ValueError, MemoryError) as exc:
            QMessageBox.warning(self, "Camadas", str(exc))
            return
        self._render()
        self._tabs.setCurrentIndex(1)

    def _jump(self, index):
        if self._document and index >= 0:
            self._document.jump(index)
            self._render()

    def _set_selection(self, box):
        self._document.selection = box
        self._canvas.set_selection(box)
        self._selection_actions.setVisible(box is not None)
        if box:
            x, y, right, bottom = box
            self._selection_size.setText(f"Seleção · {right - x} × {bottom - y} px")

    def _crop(self, box):
        self._apply(lambda img: img.crop(box), "Recorte", whole=True)

    def _update_tool(self) -> None:
        mode = self._tools.mode
        self._tool_title.setText(TOOLS[mode][0])
        color = QColor(self._hex.text()) if self._hex.hasAcceptableInput() else QColor()
        swatch = QPixmap(16, 16)
        swatch.fill(color if color.isValid() else Qt.transparent)
        self._color_picker.setIcon(QIcon(swatch))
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
        self._set_selection(document.selection)
        self._sync_layers()
        with QSignalBlocker(self._history):
            self._history.clear()
            for revision in document.history:
                thumb = revision.thumbnail
                image = QImage(thumb.tobytes(), thumb.width, thumb.height, thumb.width * 4, QImage.Format_RGBA8888)
                self._history.addItem(QListWidgetItem(QIcon(QPixmap.fromImage(image)), revision.label))
            self._history.setCurrentRow(document.index)

    def _apply(self, operation: Callable[[Image.Image], Image.Image], label: str, *, whole=False) -> bool:
        if self._document is None:
            return False
        try:
            self._document.apply(operation, label, whole=whole)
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
            self._apply(lambda image: resize_image(image, width.value(), height.value()),
                        "Redimensionar", whole=True)
        dialog.deleteLater()

    def _adjust(self) -> None:
        document = self._document
        if document is None:
            return
        dialog, form, buttons = self._form_dialog("Brilho, contraste e saturação")
        preview_image = document.current.layers[document.current.active].pixels.copy()
        if document.selection:
            preview_image = preview_image.crop(document.selection)
        preview_image.thumbnail((560, 320), Image.Resampling.LANCZOS)
        preview = QLabel()
        preview.setAlignment(Qt.AlignCenter)
        preview.setMinimumWidth(360)
        form.addRow(preview)
        controls = []
        for name in ("Brilho", "Contraste", "Saturação"):
            slider = QSlider(Qt.Horizontal)
            slider.setRange(0, 200)
            slider.setValue(100)
            slider.setAccessibleName(name)
            value = QLabel("100%")
            value.setMinimumWidth(50)
            slider.valueChanged.connect(lambda level, label=value: label.setText(f"{level}%"))
            row = QHBoxLayout()
            row.addWidget(slider)
            row.addWidget(value)
            controls.append(slider)
            form.addRow(name, row)

        compare = QPushButton("Segure para ver o antes")
        compare.setAutoDefault(False)
        reset = QPushButton("Redefinir")
        reset.setAutoDefault(False)
        actions = QHBoxLayout()
        actions.addWidget(compare)
        actions.addWidget(reset)
        form.addRow(actions)

        def reset_levels():
            for control in controls:
                control.setValue(100)

        reset.clicked.connect(reset_levels)

        def factors() -> tuple[float, ...]:
            return tuple(control.value() / 100 for control in controls)

        def refresh() -> None:
            image = preview_image if compare.isDown() else adjust_image(preview_image, *factors())
            pixels = QImage(image.tobytes(), image.width, image.height, image.width * 4, QImage.Format_RGBA8888)
            preview.setPixmap(QPixmap.fromImage(pixels))

        compare.pressed.connect(refresh)
        compare.released.connect(refresh)
        for control in controls:
            control.valueChanged.connect(refresh)
        refresh()
        form.addRow(buttons)
        if dialog.exec() == QDialog.Accepted and factors() != (1, 1, 1):
            self._apply(lambda image: adjust_image(image, *factors()), "Brilho e cores")
        preview.clear()
        dialog.deleteLater()

    def _paint(self, points: list[tuple[int, int]]) -> None:
        erasing = self._tools.mode == "eraser"
        if erasing or self._hex.hasAcceptableInput():
            color = (0, 0, 0, 0) if erasing else self._hex.text()
            self._apply(lambda image: paint_stroke(image, points, self._size.value(), color),
                        "Borracha" if erasing else "Pincel")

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
        if not self._apply(lambda image: place_text(image, preview, position), "Texto"):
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

    def _export(self) -> bool:
        document = self._document
        if document is None:
            return False
        if self._text_tool.has_draft() and (self._tools.mode != "text" or self._text_preview is None):
            self._tools.buttons["text"].click()
            QMessageBox.information(self, "Texto pendente", "Aplique ou cancele o texto antes de salvar.")
            return False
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
            return False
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
                    return False

        if self._tools.mode == "text" and self._text_preview is not None:
            if not self._commit_text():
                return False

        def validate() -> None:
            self._validate_mount()
            if inside_volume:
                volume_relative(self.volume.mountpoint, destination, allow_missing=True)

        try:
            document.export(destination, format_name, include_exif=not self._clean_copy.isChecked(),
                            validate_destination=validate)
        except (ValueError, OSError, MemoryError) as exc:
            QMessageBox.warning(self, "Não foi possível salvar a cópia", str(exc))
            return False
        self.exported.emit(destination)
        status = "Cópia com metadados removidos" if self._clean_copy.isChecked() else "Cópia salva"
        self._help.setText(f"{status} · {os.path.basename(destination)}")
        return True

    def discard(self) -> None:
        """Forced invalidation, e.g. a removed mount or a confirmed trash operation."""
        super().reject()

    def reject(self) -> None:
        if self._document is None:
            return
        if self._document.dirty or self._text_tool.has_draft():
            prompt = QMessageBox(self)
            prompt.setWindowTitle("Alterações não salvas")
            prompt.setText("Salvar uma cópia antes de sair?")
            prompt.setInformativeText(
                "A cópia reúne as camadas visíveis. Ao sair, as camadas separadas e o histórico serão perdidos."
            )
            save = prompt.addButton("Salvar cópia…", QMessageBox.AcceptRole)
            discard = prompt.addButton("Descartar", QMessageBox.DestructiveRole)
            cancel = prompt.addButton("Continuar editando", QMessageBox.RejectRole)
            prompt.setDefaultButton(cancel)
            prompt.setEscapeButton(cancel)
            prompt.exec()
            choice = prompt.clickedButton()
            prompt.deleteLater()
            if self._document is None or choice not in (save, discard):
                return
            if choice == save and not self._export():
                return
        super().reject()

    def done(self, result: int) -> None:
        self._document = None
        self._cancel_text()
        self._canvas.discard()
        for child in self.findChildren(QDialog):
            if child.isVisible():
                child.reject()
        super().done(result)

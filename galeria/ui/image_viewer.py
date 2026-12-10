"""Adjustable ~70% image viewer with scroll-wheel zoom and middle-click pan."""

from __future__ import annotations

import os
from PySide6.QtCore import QPoint, Qt, QUrl, Signal
from PySide6.QtGui import (
    QDesktopServices,
    QImageReader,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from galeria.core.scanner import ImageEntry
from galeria.core.volume_paths import volume_relative
from galeria.core.volumes import format_bytes


class _ZoomPanGraphicsView(QGraphicsView):
    """QGraphicsView supporting scroll-wheel zoom and middle-button (plus left-button) pan."""

    zoom_changed = Signal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._pixmap_item = QGraphicsPixmapItem()
        self._pixmap_item.setTransformationMode(Qt.SmoothTransformation)
        self._scene.addItem(self._pixmap_item)

        self.setRenderHint(QPainter.Antialiasing, True)
        self.setRenderHint(QPainter.SmoothPixmapTransform, True)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setFrameShape(QFrame.NoFrame)
        self.setBackgroundBrush(Qt.transparent)

        self._panning = False
        self._pan_start = QPoint()
        self._user_zoomed = False
        self._scale_factor = 1.0

    def set_pixmap(self, pixmap: QPixmap) -> None:
        self._pixmap_item.setPixmap(pixmap)
        if pixmap.isNull():
            self._scene.setSceneRect(0, 0, 0, 0)
            self._scale_factor = 1.0
            self.zoom_changed.emit(1.0)
            return
        self._scene.setSceneRect(pixmap.rect())
        self.fit_to_view()

    def fit_to_view(self) -> None:
        if self._pixmap_item.pixmap().isNull():
            return
        self._user_zoomed = False
        self.resetTransform()
        self.fitInView(self._pixmap_item, Qt.KeepAspectRatio)
        self._scale_factor = self.transform().m11()
        self.zoom_changed.emit(self._scale_factor)

    def reset_actual_size(self) -> None:
        if self._pixmap_item.pixmap().isNull():
            return
        self._user_zoomed = True
        self.resetTransform()
        self._scale_factor = 1.0
        self.zoom_changed.emit(1.0)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self._pixmap_item.pixmap().isNull():
            return
        delta = event.angleDelta().y()
        if delta == 0:
            return
        factor = 1.15 if delta > 0 else 1.0 / 1.15
        new_scale = self._scale_factor * factor
        if new_scale < 0.05 or new_scale > 30.0:
            return
        self._user_zoomed = True
        self.scale(factor, factor)
        self._scale_factor = self.transform().m11()
        self.zoom_changed.emit(self._scale_factor)
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() in (Qt.MiddleButton, Qt.LeftButton):
            self._panning = True
            self._pan_start = event.pos()
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._panning:
            delta = event.pos() - self._pan_start
            self._pan_start = event.pos()
            h_bar = self.horizontalScrollBar()
            v_bar = self.verticalScrollBar()
            h_bar.setValue(h_bar.value() - delta.x())
            v_bar.setValue(v_bar.value() - delta.y())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._panning and event.button() in (Qt.MiddleButton, Qt.LeftButton):
            self._panning = False
            self.setCursor(Qt.ArrowCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if not self._user_zoomed and not self._pixmap_item.pixmap().isNull():
            self.fit_to_view()


class ImageViewer(QWidget):
    """Interactive image viewer panel (default ~70% width, adjustable via splitter)."""

    closed = Signal()
    edit_requested = Signal(object, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._images: list[ImageEntry] = []
        self._index: int = -1
        self._current_mountpoint: str | None = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        self.setFocusPolicy(Qt.StrongFocus)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Top toolbar
        top_bar = QFrame()
        top_bar.setObjectName("ViewerToolbar")
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(12, 8, 12, 8)
        top_layout.setSpacing(6)

        self._title_lbl = QLabel("—")
        self._title_lbl.setObjectName("ViewerTitle")
        self._title_lbl.setTextFormat(Qt.PlainText)
        self._title_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        top_layout.addWidget(self._title_lbl, 1)

        self._panel_btn = QPushButton()
        self._panel_btn.setCheckable(True)
        self._panel_btn.clicked.connect(self._activate_panel)
        self._panel_btn.hide()
        top_layout.addWidget(self._panel_btn)

        self._zoom_lbl = QLabel("100%")
        self._zoom_lbl.setObjectName("ZoomValue")
        top_layout.addWidget(self._zoom_lbl)

        self._fit_btn = QPushButton("Ajustar")
        self._fit_btn.clicked.connect(lambda: self._view.fit_to_view())
        top_layout.addWidget(self._fit_btn)

        self._actual_btn = QPushButton("1:1")
        self._actual_btn.clicked.connect(lambda: self._view.reset_actual_size())
        top_layout.addWidget(self._actual_btn)

        self._prev_btn = QPushButton("◀")
        self._prev_btn.setFixedWidth(34)
        self._prev_btn.clicked.connect(self.show_prev)
        top_layout.addWidget(self._prev_btn)

        self._next_btn = QPushButton("▶")
        self._next_btn.setFixedWidth(34)
        self._next_btn.clicked.connect(self.show_next)
        top_layout.addWidget(self._next_btn)

        self._close_btn = QPushButton("✕")
        self._close_btn.setAccessibleName("Fechar painel")
        self._close_btn.clicked.connect(self.close_viewer)
        top_layout.addWidget(self._close_btn)

        layout.addWidget(top_bar)

        # Canvas
        self._view = _ZoomPanGraphicsView()
        self._view.zoom_changed.connect(self._on_zoom_changed)
        layout.addWidget(self._view, 1)

        # Discrete bottom path & metadata bar
        bottom_bar = QFrame()
        bottom_bar.setObjectName("ViewerFooter")
        bottom_layout = QHBoxLayout(bottom_bar)
        bottom_layout.setContentsMargins(12, 6, 12, 6)
        bottom_layout.setSpacing(12)

        self._path_lbl = QLabel("")
        self._path_lbl.setObjectName("QuietText")
        self._path_lbl.setTextFormat(Qt.PlainText)
        self._path_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._path_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        bottom_layout.addWidget(self._path_lbl, 1)

        self._open_dir_btn = QPushButton("Abrir pasta")
        self._open_dir_btn.setToolTip("Abrir diretório desta imagem no gerenciador de arquivos")
        self._open_dir_btn.clicked.connect(self._on_open_dir)
        bottom_layout.addWidget(self._open_dir_btn)

        self._edit_btn = QPushButton("Editar")
        self._edit_btn.clicked.connect(self._on_edit)
        bottom_layout.addWidget(self._edit_btn)

        self._meta_lbl = QLabel("")
        self._meta_lbl.setObjectName("ViewerDetails")
        self._meta_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        bottom_layout.addWidget(self._meta_lbl)

        layout.addWidget(bottom_bar)

    def open_image(self, entry: ImageEntry, siblings: list[ImageEntry], mountpoint: str) -> None:
        self._images = list(siblings)
        self._current_mountpoint = mountpoint
        try:
            self._index = self._images.index(entry)
        except ValueError:
            self._images = [entry]
            self._index = 0
        self._load_current()

    def _load_current(self) -> None:
        if not (0 <= self._index < len(self._images)):
            return
        entry = self._images[self._index]
        self._path_lbl.setText("")
        self._path_lbl.setToolTip("")
        self._meta_lbl.setText("")
        self._update_navigation(entry)
        try:
            volume_relative(self._current_mountpoint, entry.path)
        except (OSError, ValueError):
            img = None
        else:
            reader = QImageReader(entry.path)
            reader.setAutoTransform(True)
            img = reader.read()
        if img is None or img.isNull():
            self._view.set_pixmap(QPixmap())
            self._title_lbl.setText(f"{entry.name} (erro ao carregar)")
            self._open_dir_btn.setEnabled(False)
            self._edit_btn.setEnabled(False)
            return

        pixmap = QPixmap.fromImage(img)
        self._view.set_pixmap(pixmap)

        self._path_lbl.setText(os.path.dirname(entry.path))
        self._path_lbl.setToolTip(os.path.dirname(entry.path))
        self._open_dir_btn.setEnabled(True)
        self._edit_btn.setEnabled(True)
        self._meta_lbl.setText(
            f"{pixmap.width()}×{pixmap.height()} px · {format_bytes(entry.size_bytes)}"
        )

    def _update_navigation(self, entry: ImageEntry) -> None:
        self._title_lbl.setText(f"{entry.name}  [{self._index + 1}/{len(self._images)}]")
        self._title_lbl.setToolTip(entry.name)
        self._prev_btn.setEnabled(self._index > 0)
        self._next_btn.setEnabled(self._index < len(self._images) - 1)

    def show_prev(self) -> None:
        if self._index > 0:
            self._index -= 1
            self._load_current()

    def show_next(self) -> None:
        if self._index < len(self._images) - 1:
            self._index += 1
            self._load_current()

    def current_path(self) -> str | None:
        if 0 <= self._index < len(self._images):
            return self._images[self._index].path
        return None

    def set_panel_state(self, number: int, tiled: bool, active: bool) -> None:
        self._panel_btn.setText(str(number))
        self._panel_btn.setAccessibleName(f"Ativar painel {number}")
        self._panel_btn.setChecked(active)
        self._panel_btn.setVisible(tiled)

    def _activate_panel(self) -> None:
        self.setFocus()
        self._panel_btn.setChecked(True)

    def show_empty(self) -> None:
        self._title_lbl.setText("Selecione uma imagem na galeria")
        self._prev_btn.setEnabled(False)
        self._next_btn.setEnabled(False)
        self._open_dir_btn.setEnabled(False)
        self._edit_btn.setEnabled(False)

    def discard_hidden(self) -> bool:
        return self.discard_paths({entry.path for entry in self._images if entry.is_hidden})

    def discard_paths(self, paths: set[str]) -> bool:
        if not paths or not self._images:
            return False
        current = self._images[self._index]
        if current.path in paths:
            self.clear()
            return True
        filtered = [entry for entry in self._images if entry.path not in paths]
        if len(filtered) != len(self._images):
            self._images = filtered
            self._index = filtered.index(current)
            self._update_navigation(current)
        return False

    def _on_open_dir(self) -> None:
        path = self.current_path()
        if path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

    def _on_edit(self) -> None:
        if 0 <= self._index < len(self._images) and self._current_mountpoint is not None:
            self.edit_requested.emit(self._images[self._index], self._current_mountpoint)

    def clear_if_mountpoint(self, mountpoint: str) -> bool:
        """Immediately wipe viewer if its image came from an unmounted partition."""
        if self._current_mountpoint == mountpoint:
            self.clear()
            return True
        return False

    def clear(self) -> None:
        self._images = []
        self._index = -1
        self._current_mountpoint = None
        self._view.set_pixmap(QPixmap())
        self._title_lbl.setText("—")
        self._title_lbl.setToolTip("")
        self._path_lbl.setText("")
        self._path_lbl.setToolTip("")
        self._meta_lbl.setText("")
        self.setVisible(False)

    def close_viewer(self) -> None:
        self.clear()
        self.closed.emit()

    def _on_zoom_changed(self, scale: float) -> None:
        self._zoom_lbl.setText(f"{int(round(scale * 100))}%")

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key_Escape:
            self.close_viewer()
        elif event.key() == Qt.Key_Left:
            self.show_prev()
        elif event.key() == Qt.Key_Right:
            self.show_next()
        else:
            super().keyPressEvent(event)

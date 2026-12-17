"""Lightweight viewer for images opened from the file manager."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QSize, QTimer, Qt
from PySide6.QtGui import QImageReader, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMainWindow, QPushButton, QVBoxLayout, QWidget

from galeria import APP_NAME
from galeria.core.scanner import IMAGE_EXTENSIONS
from galeria.ui.image_loader import read_image
from galeria.core.volumes import read_mount_ids
from galeria.themes import build_stylesheet
from galeria.themes.appearance import Appearance
from galeria.ui.appearance import ButtonFocus
from galeria.ui.image_viewer import ZoomPanGraphicsView


def folder_images(path: Path) -> list[Path]:
    """Find candidates in the same directory without loading their pixels."""
    extensions = IMAGE_EXTENSIONS | {"." + bytes(fmt).decode("ascii").lower() for fmt in QImageReader.supportedImageFormats()}
    images = [path]
    try:
        for sibling in path.parent.iterdir():
            if sibling != path and not sibling.name.startswith(".") and sibling.suffix.lower() in extensions:
                if not sibling.is_symlink() and sibling.is_file():
                    images.append(sibling)
    except OSError:
        pass
    return sorted(images, key=lambda image: (image.name.casefold(), image.name))


def _mount_identity(path: Path) -> tuple[str, tuple[str, ...]]:
    mounts = read_mount_ids()
    for parent in (path, *path.parents):
        point = str(parent)
        if point in mounts:
            return point, mounts[point]
    return "/", ()


class SingleImageWindow(QMainWindow):
    def __init__(self, path: Path) -> None:
        super().__init__()
        ButtonFocus.install()
        self.setStyleSheet(build_stylesheet(Appearance.load().theme()))
        selected = path.resolve(strict=True)
        if not selected.is_file():
            raise ValueError("Selecione um arquivo de imagem.")
        self._selected = path
        self._selected_target = selected
        self._folder = path.parent.resolve()
        self._mount = _mount_identity(selected)
        self._paths = folder_images(path)
        self._index = self._paths.index(path)

        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._canvas = ZoomPanGraphicsView()
        layout.addWidget(self._canvas, 1)

        self._footer = QFrame()
        self._footer.setObjectName("ViewerFooter")
        toolbar = QHBoxLayout(self._footer)
        toolbar.setContentsMargins(8, 4, 8, 4)
        toolbar.setSpacing(4)
        self._previous = self._button("‹", "Imagem anterior (←)", lambda: self._advance(-1))
        self._next = self._button("›", "Próxima imagem (→)", lambda: self._advance(1))
        self._position = QLabel()
        self._position.setObjectName("MutedText")
        toolbar.addWidget(self._previous)
        toolbar.addWidget(self._position)
        toolbar.addWidget(self._next)
        toolbar.addStretch()
        toolbar.addWidget(self._button("Ajustar", "Ajustar à janela (0)", self._canvas.fit_to_view))
        toolbar.addWidget(self._button("100%", "Tamanho real (1)", self._canvas.reset_actual_size))
        toolbar.addWidget(self._button("Tela cheia", "Tela cheia (F11)", self._toggle_fullscreen))
        layout.addWidget(self._footer)
        self.setCentralWidget(body)

        shortcuts = {
            "Left": lambda: self._advance(-1), "Right": lambda: self._advance(1),
            "0": self._canvas.fit_to_view, "1": self._canvas.reset_actual_size,
            "F11": self._toggle_fullscreen, "Escape": self._escape,
        }
        for key, action in shortcuts.items():
            QShortcut(QKeySequence(key), self, activated=action)

        pixmap = self._load(self._index, selected)
        available = self.screen().availableGeometry().size()
        bounds = QSize(int(available.width() * 0.85), int(available.height() * 0.8))
        size = pixmap.size().boundedTo(pixmap.size().scaled(bounds, Qt.KeepAspectRatio))
        self.resize(size.expandedTo(QSize(360, 260)) + QSize(0, self._footer.sizeHint().height()))

        self._mount_timer = QTimer(self, interval=1500)
        self._mount_timer.timeout.connect(self._check_mount)
        self._mount_timer.start()

    def _button(self, text: str, label: str, callback: Callable[[], None]) -> QPushButton:
        button = QPushButton(text)
        button.setAccessibleName(label)
        button.setToolTip(label)
        button.clicked.connect(callback)
        return button

    def _load(self, index: int, resolved: Path) -> QPixmap:
        pixels = read_image(str(resolved))
        if pixels.isNull() or _mount_identity(resolved) != self._mount:
            raise ValueError("Não foi possível abrir a imagem neste volume.")
        pixmap = QPixmap.fromImage(pixels)
        self._index = index
        self._canvas.set_pixmap(pixmap)
        self.setWindowTitle(f"{self._paths[index].name} — {APP_NAME}")
        self._position.setText(f"{index + 1} / {len(self._paths)}")
        self._previous.setEnabled(index > 0)
        self._next.setEnabled(index + 1 < len(self._paths))
        return pixmap

    def _check_mount(self) -> bool:
        if read_mount_ids().get(self._mount[0], ()) == self._mount[1]:
            return True
        self._canvas.set_pixmap(QPixmap())
        self.close()
        return False

    def _advance(self, step: int) -> None:
        if not self._check_mount():
            return
        index = self._index + step
        while 0 <= index < len(self._paths):
            path = self._paths[index]
            try:
                resolved = path.resolve(strict=True)
                explicitly_opened = path == self._selected and resolved == self._selected_target
                immediate_neighbor = not path.is_symlink() and resolved.parent == self._folder
                if (explicitly_opened or immediate_neighbor) and resolved.is_file():
                    if _mount_identity(resolved) == self._mount:
                        self._load(index, resolved)
                        return
            except (OSError, ValueError, RuntimeError):
                pass
            index += step

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
            self._footer.show()
        else:
            self._footer.hide()
            self.showFullScreen()

    def _escape(self) -> None:
        if self.isFullScreen():
            self._toggle_fullscreen()
        else:
            self.close()

    def closeEvent(self, event) -> None:
        self._mount_timer.stop()
        self._canvas.set_pixmap(QPixmap())
        super().closeEvent(event)

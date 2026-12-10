"""Arrange independent image viewers in nested, resizable panels."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QMenu, QSplitter, QToolButton, QVBoxLayout, QWidget,
)

from galeria.core.scanner import ImageEntry
from galeria.ui.image_viewer import ImageViewer


class TiledViewer(QWidget):
    closed = Signal()
    edit_requested = Signal(object, str)
    MAX_PANELS = 6

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._root: ImageViewer | QSplitter | None = None
        self._active: ImageViewer | None = None
        self._mountpoint: str | None = None

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        row = QHBoxLayout()
        row.setContentsMargins(8, 4, 8, 4)
        self._status = QLabel()
        self._status.setObjectName("MutedText")
        row.addWidget(self._status, 1)
        button = QToolButton()
        button.setText("Painéis")
        button.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(button)
        self._split_right = menu.addAction("Dividir à direita", lambda: self._split(Qt.Horizontal))
        self._split_below = menu.addAction("Dividir abaixo", lambda: self._split(Qt.Vertical))
        menu.addSeparator()
        self._focus_next = menu.addAction("Ativar painel seguinte", self._activate_next)
        self._swap_previous = menu.addAction("Trocar com o painel anterior", lambda: self._swap(-1))
        self._swap_next = menu.addAction("Trocar com o painel seguinte", lambda: self._swap(1))
        button.setMenu(menu)
        row.addWidget(button)
        self._layout.addLayout(row)
        app = QApplication.instance()
        app.focusChanged.connect(self._on_focus_changed)
        self._update_controls()

    def _new_panel(self) -> ImageViewer:
        panel = ImageViewer()
        panel.closed.connect(lambda: self._remove_panel(panel))
        panel.edit_requested.connect(self.edit_requested)
        panel.show_empty()
        return panel

    def _panels(self, parent: QWidget | None) -> list[ImageViewer]:
        if isinstance(parent, ImageViewer):
            return [parent]
        if not isinstance(parent, QSplitter):
            return []
        return [panel for index in range(parent.count()) for panel in self._panels(parent.widget(index))]

    def _update_controls(self) -> None:
        panels = self._panels(self._root)
        size = len(panels)
        active = panels.index(self._active) if self._active in panels else -1
        self._status.setText(f"Painel ativo {active + 1} de {size}" if size > 1 else "")
        for index, panel in enumerate(panels, start=1):
            panel.set_panel_state(index, size > 1, panel is self._active)
        can_split = 0 < size < self.MAX_PANELS
        self._split_right.setEnabled(can_split)
        self._split_below.setEnabled(can_split)
        self._focus_next.setEnabled(size > 1)
        self._swap_previous.setEnabled(active > 0)
        self._swap_next.setEnabled(0 <= active < size - 1)

    def _on_focus_changed(self, _old: QWidget | None, new: QWidget | None) -> None:
        if new is None:
            return
        for panel in self._panels(self._root):
            if new is panel or panel.isAncestorOf(new):
                if self._active is not panel:
                    self._active = panel
                    self._update_controls()
                return

    def _activate_next(self) -> None:
        panels = self._panels(self._root)
        if self._active in panels:
            self._active = panels[(panels.index(self._active) + 1) % len(panels)]
            self._active.setFocus()
            self._update_controls()

    def _split(self, orientation: Qt.Orientation) -> None:
        panel = self._active
        if panel is None or len(self._panels(self._root)) >= self.MAX_PANELS:
            return
        other = self._new_panel()
        splitter = QSplitter(orientation)
        splitter.setChildrenCollapsible(False)

        parent = panel.parentWidget()
        if isinstance(parent, QSplitter):
            parent.replaceWidget(parent.indexOf(panel), splitter)
        else:
            self._layout.replaceWidget(panel, splitter)
            self._root = splitter
        splitter.addWidget(panel)
        splitter.addWidget(other)
        splitter.setSizes([1, 1])
        splitter.show()
        panel.show()
        other.show()
        self._active = other
        other.setFocus()
        self._update_controls()

    def _swap(self, offset: int) -> None:
        panels = self._panels(self._root)
        active = self._active
        if active not in panels:
            return
        target = panels.index(active) + offset
        if not 0 <= target < len(panels):
            return
        other = panels[target]
        first = active.parentWidget()
        second = other.parentWidget()
        first_sizes = first.sizes()
        second_sizes = second.sizes()
        replacement = QWidget()
        original = first.indexOf(active)
        first.replaceWidget(original, replacement)
        second.replaceWidget(second.indexOf(other), active)
        first.replaceWidget(original, other)
        first.setSizes(first_sizes)
        if second is not first:
            second.setSizes(second_sizes)
        replacement.deleteLater()
        active.show()
        other.show()
        active.setFocus()
        self._update_controls()

    def _remove_panel(self, panel: ImageViewer) -> None:
        if panel is self._root:
            self.clear()
            self.closed.emit()
            return
        splitter = panel.parentWidget()
        if not isinstance(splitter, QSplitter):
            return
        sibling = splitter.widget(1 - splitter.indexOf(panel))
        parent = splitter.parentWidget()
        sibling.setParent(None)
        if isinstance(parent, QSplitter):
            parent.replaceWidget(parent.indexOf(splitter), sibling)
        else:
            self._layout.replaceWidget(splitter, sibling)
            self._root = sibling
        splitter.hide()
        splitter.deleteLater()
        sibling.show()
        if self._active is panel:
            self._active = self._panels(sibling)[0]
        self._update_controls()

    def open_image(self, entry: ImageEntry, siblings: list[ImageEntry], mountpoint: str) -> None:
        if self._root is None:
            self._active = self._new_panel()
            self._root = self._active
            self._layout.addWidget(self._active, 1)
        self._mountpoint = mountpoint
        self._active.open_image(entry, siblings, mountpoint)
        self._active.show()
        self._active.setFocus()
        self._update_controls()

    def clear_if_mountpoint(self, mountpoint: str) -> None:
        if self._mountpoint == mountpoint:
            self.clear()

    def discard_hidden(self) -> None:
        for panel in self._panels(self._root):
            if panel.discard_hidden():
                self._remove_panel(panel)

    def discard_paths(self, paths: list[str]) -> None:
        removed = set(paths)
        for panel in self._panels(self._root):
            if panel.discard_paths(removed):
                self._remove_panel(panel)

    def clear(self) -> None:
        for panel in self._panels(self._root):
            panel.clear()
        if self._root is not None:
            self._layout.removeWidget(self._root)
            self._root.deleteLater()
        self._root = self._active = None
        self._mountpoint = None
        self.hide()
        self._update_controls()

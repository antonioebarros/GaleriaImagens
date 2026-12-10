"""Per-volume collection selector and commands for the current selection."""

from __future__ import annotations

import os
from collections.abc import Callable

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QInputDialog, QMenu, QMessageBox, QSizePolicy, QToolButton, QWidget,
)

from galeria.core.collections import Collections, CollectionStore
from galeria.core.volumes import read_mount_ids

Collection = tuple[str, str]


class CollectionBar(QWidget):
    view_changed = Signal()
    contents_changed = Signal()
    status_message = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._store: CollectionStore | None = None
        self._collections = Collections()
        self._mount_ids: tuple[str, ...] = ()
        self._selected: list[str] = []
        self._in_trash = False

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self._selector = QComboBox()
        self._selector.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._selector.setAccessibleName("Coleção de imagens")
        self._selector.currentIndexChanged.connect(self._on_selected)
        row.addWidget(self._selector, 1)

        self._commands = QToolButton()
        self._commands.setText("Coleções")
        self._commands.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(self._commands)
        self._favorite = menu.addAction("Marcar seleção como favorita", self._toggle_favorites)
        self._add = menu.addAction("Adicionar seleção a álbum…", self._add_to_album)
        self._remove = menu.addAction("Remover seleção deste álbum", self._remove_from_album)
        menu.addSeparator()
        menu.addAction("Criar álbum…", self._create_album)
        self._rename = menu.addAction("Renomear álbum…", self._rename_album)
        self._delete = menu.addAction("Excluir álbum…", self._delete_album)
        self._commands.setMenu(menu)
        row.addWidget(self._commands)
        self._sync()

    @property
    def current(self) -> Collection | None:
        return self._selector.currentData()

    @property
    def label(self) -> str:
        return self._selector.currentText()

    def set_volume(self, mountpoint: str | None) -> None:
        self._store = None
        self._collections = Collections()
        self._mount_ids = ()
        self._selected = []
        self._in_trash = False
        if mountpoint is not None:
            store = CollectionStore(mountpoint)
            try:
                self._collections = store.load()
            except (OSError, ValueError) as exc:
                self.status_message.emit(f"Não foi possível ler as coleções. {exc}")
            else:
                self._store = store
                self._mount_ids = read_mount_ids().get(mountpoint, ())
        self._sync()

    def _sync(self, selection: Collection | None = None) -> None:
        self._selector.blockSignals(True)
        self._selector.clear()
        self._selector.addItem("Pastas do volume", None)
        self._selector.addItem("★ Favoritas", ("favorites", ""))
        for name in sorted(self._collections.albums, key=str.casefold):
            self._selector.addItem(name, ("album", name))
        index = next(
            (i for i in range(self._selector.count()) if self._selector.itemData(i) == selection), 0
        )
        self._selector.setCurrentIndex(index)
        self._selector.blockSignals(False)
        self._set_menu_state()

    def _on_selected(self, _index: int) -> None:
        self._set_menu_state()
        self.view_changed.emit()

    def reset_view(self) -> None:
        self._selector.blockSignals(True)
        self._selector.setCurrentIndex(0)
        self._selector.blockSignals(False)
        self._set_menu_state()

    def set_selection(self, paths: list[str], in_trash: bool) -> None:
        self._selected = paths
        self._in_trash = in_trash
        self._set_menu_state()

    def _set_menu_state(self) -> None:
        selected_album = self.current is not None and self.current[0] == "album" and not self._in_trash
        selected = bool(self._selected)
        self._selector.setEnabled(self._store is not None)
        self._commands.setEnabled(self._store is not None and not self._in_trash)
        self._favorite.setEnabled(selected)
        self._favorite.setText(
            "Remover estrela da seleção" if selected and all(map(self.is_favorite, self._selected))
            else "Marcar seleção como favorita"
        )
        self._add.setEnabled(selected and bool(self._collections.albums))
        self._remove.setEnabled(selected and selected_album)
        self._rename.setEnabled(selected_album)
        self._delete.setEnabled(selected_album)

    def is_favorite(self, path: str) -> bool:
        return self._store is not None and os.path.relpath(path, self._store.mountpoint) in self._collections.favorites

    def includes(self, path: str) -> bool:
        if self.current is None or self._store is None:
            return True
        kind, name = self.current
        members = self._collections.favorites if kind == "favorites" else self._collections.albums.get(name, set())
        return os.path.relpath(path, self._store.mountpoint) in members

    def remap(self, changes: dict[str, str | None]) -> None:
        if self._store is None or not changes:
            return
        try:
            self._check_mount()
            self._collections = self._store.update_paths(changes)
        except (OSError, ValueError) as exc:
            self.status_message.emit(f"Não foi possível atualizar as coleções. {exc}")

    def _check_mount(self) -> None:
        if read_mount_ids().get(self._store.mountpoint, ()) != self._mount_ids:
            raise ValueError("A montagem mudou. Atualize a lista de volumes.")

    def _save(self, change: Callable[[Collections], None], selection: Collection | None) -> None:
        if self._store is None:
            return
        try:
            self._check_mount()
            self._collections = self._store.update(change)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Coleções", f"Não foi possível salvar as coleções. {exc}")
            return
        previous = self.current
        self._sync(selection)
        if self.current != previous:
            self.view_changed.emit()
        else:
            self.contents_changed.emit()

    def _toggle_favorites(self) -> None:
        if not self._selected:
            return

        def toggle(collections: Collections) -> None:
            selected = self._store.relative_paths(self._selected)
            if selected <= collections.favorites:
                collections.favorites.difference_update(selected)
            else:
                collections.favorites.update(selected)

        self._save(toggle, self.current)

    def _album_name(self, prompt: str, current: str = "") -> str:
        name, accepted = QInputDialog.getText(self, "Álbum", prompt, text=current)
        return name.strip() if accepted else ""

    def _create_album(self) -> None:
        store = self._store
        name = self._album_name("Nome do álbum")
        if not name or store is not self._store:
            return

        def create(collections: Collections) -> None:
            if name in collections.albums:
                raise ValueError("Já existe um álbum com esse nome.")
            collections.albums[name] = set()

        self._save(create, ("album", name))

    def _rename_album(self) -> None:
        if not self.current or self.current[0] != "album":
            return
        store, old = self._store, self.current[1]
        name = self._album_name("Novo nome do álbum", old)
        if not name or name == old or store is not self._store:
            return

        def rename(collections: Collections) -> None:
            if name in collections.albums:
                raise ValueError("Já existe um álbum com esse nome.")
            if old not in collections.albums:
                raise ValueError("O álbum foi removido.")
            collections.albums[name] = collections.albums.pop(old)

        self._save(rename, ("album", name))

    def _delete_album(self) -> None:
        if not self.current or self.current[0] != "album":
            return
        store, name = self._store, self.current[1]
        result = QMessageBox.question(
            self, "Excluir álbum", "Excluir o álbum e preservar suas imagens?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if result == QMessageBox.Yes and store is self._store:
            def remove(collections: Collections) -> None:
                collections.albums.pop(name, None)

            self._save(remove, None)

    def _add_to_album(self) -> None:
        store = self._store
        selected = self._selected.copy()
        names = sorted(self._collections.albums, key=str.casefold)
        if not selected or not names:
            return
        name, accepted = QInputDialog.getItem(self, "Adicionar a álbum", "Álbum", names, editable=False)
        if accepted and store is self._store:
            def add(collections: Collections) -> None:
                if name not in collections.albums:
                    raise ValueError("O álbum foi removido.")
                collections.albums[name].update(store.relative_paths(selected))

            self._save(add, self.current)

    def _remove_from_album(self) -> None:
        current = self.current
        if not current or current[0] != "album":
            return

        def remove(collections: Collections) -> None:
            if current[1] in collections.albums:
                collections.albums[current[1]].difference_update(self._store.relative_paths(self._selected))

        self._save(remove, current)

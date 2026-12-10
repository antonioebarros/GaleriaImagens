"""Android-style folder & thumbnail gallery view with sorting, multi-select, move, isolated trash & shred."""

from __future__ import annotations

import os
from threading import Event
from typing import Callable, TypeVar
from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QImage, QImageReader, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from galeria.core.file_ops import (
    BatchInterrupted,
    TrashEntry,
    list_trash,
    move_files,
    restore_trash_paths,
    shred_file,
    shred_trash_items,
    trash_files,
)
from galeria.core.ram_cache import RamCache
from galeria.core.scanner import (
    FolderGroup,
    ImageEntry,
    VolumeScanResult,
    default_roots_for_volume,
    scan_volume,
)
from galeria.core.volumes import VolumeInfo, format_bytes, read_mount_ids
from galeria.core.volume_paths import volume_relative

from galeria.ui.collection_bar import CollectionBar

THUMB_SIZE = 148
T = TypeVar("T")


class _WorkerSignals(QObject):
    thumb_ready = Signal(int, str, str, QImage)  # gen, mountpoint, path, image
    scan_done = Signal(int, object)  # gen, VolumeScanResult


class _ThumbTask(QRunnable):
    """Decodes a thumbnail directly at target size in RAM (no disk cache)."""

    def __init__(
        self,
        generation: int,
        mountpoint: str,
        path: str,
        size: int,
        signals: _WorkerSignals,
        cancelled: Event,
        mount_ids: tuple[str, ...],
    ) -> None:
        super().__init__()
        self._gen = generation
        self._mp = mountpoint
        self._path = path
        self._size = size
        self._signals = signals
        self._cancelled = cancelled
        self._mount_ids = mount_ids

    def run(self) -> None:
        if self._cancelled.is_set():
            return
        mounts = read_mount_ids()
        if mounts.get(self._mp, ()) != self._mount_ids:
            return
        try:
            volume_relative(self._mp, self._path, mount_ids=mounts)
        except (OSError, ValueError):
            return
        reader = QImageReader(self._path)
        reader.setAutoTransform(True)
        orig = reader.size()
        if orig.isValid() and (orig.width() > self._size or orig.height() > self._size):
            scaled = orig.scaled(self._size, self._size, Qt.KeepAspectRatio)
            reader.setScaledSize(scaled)
        img = reader.read()
        if not self._cancelled.is_set() and not img.isNull():
            try:
                self._signals.thumb_ready.emit(self._gen, self._mp, self._path, img)
            except RuntimeError:
                pass


class _ScanTask(QRunnable):
    """Runs volume scanning off the UI thread."""

    def __init__(
        self,
        generation: int,
        mountpoint: str,
        show_hidden: bool,
        scan_roots: list[str] | None,
        signals: _WorkerSignals,
        cancelled: Event,
        mount_ids: tuple[str, ...],
    ) -> None:
        super().__init__()
        self._gen = generation
        self._mp = mountpoint
        self._show_hidden = show_hidden
        self._scan_roots = scan_roots
        self._signals = signals
        self._cancelled = cancelled
        self._mount_ids = mount_ids

    def run(self) -> None:
        if self._cancelled.is_set() or read_mount_ids().get(self._mp, ()) != self._mount_ids:
            return
        result = scan_volume(
            self._mp,
            show_hidden=self._show_hidden,
            scan_roots=self._scan_roots,
            cancelled=self._cancelled,
        )
        if self._cancelled.is_set() or read_mount_ids().get(self._mp, ()) != self._mount_ids:
            return
        try:
            self._signals.scan_done.emit(self._gen, result)
        except RuntimeError:
            pass


class _FolderScopeDialog(QDialog):
    """Dialog to configure which folders inside the active volume are scanned (RAM-only)."""

    def __init__(
        self,
        mountpoint: str,
        current_roots: list[str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._mountpoint = os.path.abspath(mountpoint)
        self._roots = list(current_roots)
        self.setWindowTitle(f"Pastas escaneadas — {self._mountpoint}")
        self.resize(540, 340)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        info = QLabel(
            f"Defina quais pastas dentro de <b>{self._mountpoint}</b> serão escaneadas "
            "(armazenado apenas em memória RAM na sessão atual):"
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        self._list = QListWidget()
        for path in self._roots:
            self._list.addItem(path)
        layout.addWidget(self._list, 1)

        btn_row = QHBoxLayout()
        add_btn = QPushButton("+ Adicionar pasta")
        add_btn.setProperty("accent", "primary")
        add_btn.clicked.connect(self._on_add)
        btn_row.addWidget(add_btn)

        rem_btn = QPushButton("Remover selecionada")
        rem_btn.clicked.connect(self._on_remove)
        btn_row.addWidget(rem_btn)

        reset_btn = QPushButton("Restaurar padrão")
        reset_btn.clicked.connect(self._on_reset)
        btn_row.addWidget(reset_btn)

        btn_row.addStretch(1)

        ok_btn = QPushButton("Aplicar")
        ok_btn.setProperty("accent", "primary")
        ok_btn.clicked.connect(self.accept)
        btn_row.addWidget(ok_btn)

        layout.addLayout(btn_row)

    def _on_add(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Selecionar pasta para escanear", self._mountpoint
        )
        if not chosen:
            return
        abs_chosen = os.path.abspath(chosen)
        try:
            volume_relative(self._mountpoint, abs_chosen)
        except (OSError, ValueError):
            QMessageBox.warning(
                self,
                "Pasta fora do volume",
                f"A pasta escolhida não pertence à partição {self._mountpoint}.",
            )
            return
        if abs_chosen not in self._roots:
            self._roots.append(abs_chosen)
            self._list.addItem(abs_chosen)

    def _on_remove(self) -> None:
        row = self._list.currentRow()
        if row >= 0:
            self._list.takeItem(row)
            self._roots.pop(row)

    def _on_reset(self) -> None:
        self._roots = default_roots_for_volume(self._mountpoint)
        self._list.clear()
        for path in self._roots:
            self._list.addItem(path)

    def selected_roots(self) -> list[str]:
        return list(self._roots)


class GalleryView(QWidget):
    """Displays folders, sorted image thumbnails, multi-select actions, and per-volume trash."""

    image_clicked = Signal(object, list)  # ImageEntry, list[ImageEntry]
    files_removed = Signal(list)  # list[str] paths moved/trashed/shredded
    status_message = Signal(str)
    hidden_toggled = Signal(bool)

    def __init__(
        self,
        ram_cache: RamCache,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._cache = ram_cache
        self._volume: VolumeInfo | None = None
        self._mount_ids: tuple[str, ...] = ()
        self._scan_result: VolumeScanResult | None = None
        self._current_folder: FolderGroup | None = None
        self._in_trash_mode = False
        self._trash_entries: list[TrashEntry] = []
        self._show_hidden = False
        self._select_mode = False
        self._generation = 0
        self._cancelled = Event()
        self._custom_roots: dict[str, list[str]] = {}

        self._signals = _WorkerSignals(self)
        self._signals.thumb_ready.connect(self._on_thumb_ready)
        self._signals.scan_done.connect(self._on_scan_done)

        self._items_by_path: dict[str, QListWidgetItem] = {}
        placeholder_pm = QPixmap(THUMB_SIZE, THUMB_SIZE)
        placeholder_pm.fill(Qt.transparent)
        self._placeholder_icon = QIcon(placeholder_pm)
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 8)
        layout.setSpacing(10)

        # Header row
        header_row = QHBoxLayout()
        self._header_title = QLabel("Selecione um volume na barra lateral")
        self._header_title.setObjectName("HeaderTitle")
        self._header_title.setTextFormat(Qt.PlainText)
        self._header_title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addWidget(self._header_title)
        header_row.addStretch(1)

        self._trash_btn = QPushButton("🗑 Lixeira (0)")
        self._trash_btn.setCheckable(True)
        self._trash_btn.setToolTip("Abrir lixeira isolada desta partição")
        self._trash_btn.clicked.connect(self._on_toggle_trash_mode)
        header_row.addWidget(self._trash_btn)

        self._hidden_btn = QPushButton("Ocultos: OFF")
        self._hidden_btn.setCheckable(True)
        self._hidden_btn.setToolTip("Exibir pastas e imagens iniciadas com '.'")
        self._hidden_btn.clicked.connect(self._on_toggle_hidden)
        header_row.addWidget(self._hidden_btn)

        self._volume_menu_btn = QToolButton()
        self._volume_menu_btn.setText("Volume")
        self._volume_menu_btn.setPopupMode(QToolButton.InstantPopup)
        volume_menu = QMenu(self._volume_menu_btn)
        volume_menu.addAction("⚙ Pastas", self._on_configure_roots)
        volume_menu.addAction("↻ Escanear", self.rescan)
        self._volume_menu_btn.setMenu(volume_menu)
        header_row.addWidget(self._volume_menu_btn)

        layout.addLayout(header_row)

        # Metrics row
        self._metrics_lbl = QLabel("TOTAL —   ·   LIVRE —   ·   IMAGENS —   ·   PASTAS —")
        self._metrics_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._metrics_lbl.setObjectName("MutedText")
        layout.addWidget(self._metrics_lbl)

        # Navigation, sort & filter bar
        nav_row = QHBoxLayout()
        nav_row.setSpacing(8)

        self._back_btn = QPushButton("← Pastas")
        self._back_btn.setVisible(False)
        self._back_btn.clicked.connect(self._show_folders_mode)
        nav_row.addWidget(self._back_btn)

        self._breadcrumb_lbl = QLabel("Pastas do volume")
        self._breadcrumb_lbl.setTextFormat(Qt.PlainText)
        self._breadcrumb_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._breadcrumb_lbl.setObjectName("Breadcrumb")
        nav_row.addWidget(self._breadcrumb_lbl, 1)

        self._select_btn = QPushButton("Selecionar")
        self._select_btn.setCheckable(True)
        self._select_btn.setToolTip("Alternar modo de seleção múltipla (ou use Ctrl/Shift)")
        self._select_btn.toggled.connect(self._on_toggle_select_mode)
        nav_row.addWidget(self._select_btn)

        selection_menu_btn = QToolButton()
        selection_menu_btn.setText("⋯")
        selection_menu_btn.setAccessibleName("Opções de seleção")
        selection_menu_btn.setPopupMode(QToolButton.InstantPopup)
        selection_menu = QMenu(selection_menu_btn)
        selection_menu.addAction("Marcar todos", self._on_select_all)
        selection_menu.addAction("Limpar seleção", lambda: self._grid.clearSelection())
        selection_menu_btn.setMenu(selection_menu)
        nav_row.addWidget(selection_menu_btn)

        self._sort_combo = QComboBox()
        self._sort_combo.addItem("Nome (A–Z)", "name_asc")
        self._sort_combo.addItem("Nome (Z–A)", "name_desc")
        self._sort_combo.addItem("Mais recentes", "date_desc")
        self._sort_combo.addItem("Mais antigas", "date_asc")
        self._sort_combo.addItem("Maior tamanho", "size_desc")
        self._sort_combo.addItem("Menor tamanho", "size_asc")
        self._sort_combo.currentIndexChanged.connect(lambda _: self._populate_grid())
        search_row = QHBoxLayout()
        search_row.addWidget(self._sort_combo)

        self._filter_edit = QLineEdit()
        self._filter_edit.setPlaceholderText("Filtrar por nome ou pasta...")
        self._filter_edit.textChanged.connect(self._apply_filter)
        search_row.addWidget(self._filter_edit, 1)

        layout.addLayout(nav_row)
        layout.addLayout(search_row)

        self._collection_bar = CollectionBar()
        self._collection_bar.view_changed.connect(self._on_collection_selected)
        self._collection_bar.contents_changed.connect(self._populate_grid)
        self._collection_bar.status_message.connect(self.status_message)
        layout.addWidget(self._collection_bar)

        # Grid list widget
        self._grid = QListWidget()
        self._grid.setViewMode(QListView.IconMode)
        self._grid.setResizeMode(QListView.Adjust)
        self._grid.setMovement(QListView.Static)
        self._grid.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self._grid.setSpacing(10)
        self._grid.setIconSize(QSize(THUMB_SIZE, THUMB_SIZE))
        self._grid.setGridSize(QSize(THUMB_SIZE + 28, THUMB_SIZE + 44))
        self._grid.setWordWrap(True)
        self._grid.itemClicked.connect(self._on_grid_item_clicked)
        self._grid.itemDoubleClicked.connect(self._on_grid_item_double_clicked)
        self._grid.itemSelectionChanged.connect(self._update_action_bar)
        layout.addWidget(self._grid, 1)

        # Bottom Batch Action Bar (DiskView-style)
        action_frame = QFrame()
        action_frame.setObjectName("GalleryActions")
        action_layout = QHBoxLayout(action_frame)
        action_layout.setContentsMargins(10, 7, 10, 7)
        action_layout.setSpacing(8)

        self._sel_lbl = QLabel("Nenhum arquivo selecionado")
        self._sel_lbl.setObjectName("MutedText")
        self._sel_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        action_layout.addWidget(self._sel_lbl, 1)

        self._to_trash_btn = QPushButton("Enviar à lixeira")
        self._to_trash_btn.clicked.connect(self._on_trash_selected)
        action_layout.addWidget(self._to_trash_btn)
        self._restore_btn = QPushButton("Restaurar")
        self._restore_btn.clicked.connect(self._on_restore_trash)
        action_layout.addWidget(self._restore_btn)
        self._shred_trash_btn = QPushButton("Apagar definitivamente…")
        self._shred_trash_btn.setProperty("accent", "danger")
        self._shred_trash_btn.setToolTip("Tenta sobrescrever os arquivos selecionados antes de removê-los.")
        self._shred_trash_btn.clicked.connect(self._on_shred_trash_selected)
        action_layout.addWidget(self._shred_trash_btn)

        self._file_menu_btn = QToolButton()
        self._file_menu_btn.setText("Ações")
        self._file_menu_btn.setPopupMode(QToolButton.InstantPopup)
        actions = QMenu(self._file_menu_btn)
        self._open_dir_action = actions.addAction("Abrir pasta", self._on_open_selected_dir)
        self._move_action = actions.addAction("Mover para…", self._on_move_selected)
        self._shred_action = actions.addAction("Excluir permanentemente…", self._on_shred_selected)
        self._empty_trash_action = actions.addAction("Esvaziar lixeira…", self._on_empty_trash)
        self._file_menu_btn.setMenu(actions)
        action_layout.addWidget(self._file_menu_btn)

        layout.addWidget(action_frame)
        self._update_action_bar()

    def set_volume(self, volume: VolumeInfo | None) -> None:
        """Switch active volume and scan its folders."""
        self._cancel_workers()
        self._volume = volume
        self._trash_btn.setEnabled(volume is not None)
        self._volume_menu_btn.setEnabled(volume is not None)
        self._mount_ids = read_mount_ids().get(volume.mountpoint, ()) if volume else ()
        self._current_folder = None
        self._in_trash_mode = False
        self._trash_btn.setChecked(False)
        self._scan_result = None
        self._trash_entries = []
        self._grid.clear()
        self._items_by_path.clear()
        self._back_btn.setVisible(False)
        self._filter_edit.clear()
        self._collection_bar.set_volume(volume.mountpoint if volume is not None else None)

        if volume is None:
            self._header_title.setText("Nenhum volume selecionado")
            self._metrics_lbl.setText("TOTAL —   ·   LIVRE —   ·   IMAGENS —   ·   PASTAS —")
            self._breadcrumb_lbl.setText("—")
            self._trash_btn.setText("🗑 Lixeira (0)")
            self._update_action_bar()
            return

        crypto = " · LUKS" if volume.is_encrypted else ""
        self._header_title.setText(
            f"{volume.device_path} — {volume.disk_model} [{volume.disk_media} · {volume.disk_tran}{crypto}]"
        )
        self._header_title.setToolTip(self._header_title.text())
        self._metrics_lbl.setText(
            f"TOTAL {format_bytes(volume.total_bytes)}   ·   "
            f"LIVRE {format_bytes(volume.free_bytes)}   ·   "
            f"Escaneando..."
        )
        self.rescan()

    def _cancel_workers(self) -> None:
        self._cancelled.set()
        self._cancelled = Event()
        self._generation += 1

    def _on_collection_selected(self) -> None:
        self._in_trash_mode = False
        self._trash_btn.setChecked(False)
        self._current_folder = None
        self._back_btn.setVisible(self._collection_bar.current is not None)
        self._breadcrumb_lbl.setText(self._collection_bar.label)
        self._populate_grid()

    def discard_thumbnails(self) -> None:
        self._cancel_workers()
        for item in self._items_by_path.values():
            item.setIcon(self._placeholder_icon)
        if self._scan_result is None and self._volume is not None:
            self._breadcrumb_lbl.setText("Escaneamento interrompido")

    def _volume_is_current(self, volume: VolumeInfo) -> bool:
        if self._volume is not volume:
            return False
        if read_mount_ids().get(volume.mountpoint, ()) == self._mount_ids:
            return True
        self.status_message.emit("A montagem mudou. Atualize a lista de volumes.")
        return False

    def clear_if_mountpoint(self, mountpoint: str) -> bool:
        """Immediately clear view if the given mountpoint was unmounted."""
        self._custom_roots.pop(mountpoint, None)
        if self._volume is not None and self._volume.mountpoint == mountpoint:
            self.set_volume(None)
            return True
        return False

    def _refresh_trash_count(self) -> None:
        if self._volume is None:
            self._trash_entries = []
            self._trash_btn.setText("🗑 Lixeira (0)")
            return
        if not self._volume_is_current(self._volume):
            return
        try:
            self._trash_entries = list_trash(self._volume.mountpoint)
        except (OSError, ValueError) as exc:
            self._trash_entries = []
            self.status_message.emit(f"Não foi possível ler a lixeira. {exc}")
        self._trash_btn.setText(f"🗑 Lixeira ({len(self._trash_entries)})")

    def _on_configure_roots(self) -> None:
        if self._volume is None:
            return
        mp = self._volume.mountpoint
        current = self._custom_roots.get(mp, default_roots_for_volume(mp))
        dlg = _FolderScopeDialog(mp, current, parent=self)
        volume = self._volume
        if dlg.exec() == QDialog.Accepted and self._volume_is_current(volume):
            self._custom_roots[mp] = dlg.selected_roots()
            self._current_folder = None
            self.rescan()

    def rescan(self) -> None:
        """Scan the active volume in a background thread."""
        if self._volume is None or not self._volume_is_current(self._volume):
            return
        self._refresh_trash_count()
        self._cancel_workers()
        gen = self._generation
        mp = self._volume.mountpoint
        roots = self._custom_roots.get(mp)
        if not self._in_trash_mode:
            self._breadcrumb_lbl.setText(f"Escaneando {mp}...")
        self.status_message.emit(f"scan {mp} (ocultos={'on' if self._show_hidden else 'off'})...")
        QThreadPool.globalInstance().start(
            _ScanTask(gen, mp, self._show_hidden, roots, self._signals, self._cancelled, self._mount_ids)
        )

    def _on_toggle_hidden(self, checked: bool) -> None:
        self._show_hidden = checked
        self._hidden_btn.setText(f"Ocultos: {'ON' if checked else 'OFF'}")
        if not checked:
            if self._volume is not None:
                self._cancel_workers()
                self._scan_result = None
                self._current_folder = None
                self._populate_grid()
            purged = self._cache.purge_hidden()
            if purged:
                self.status_message.emit(
                    f"ocultos desativados -> {purged} miniatura(s) removida(s) da RAM"
                )
        self.hidden_toggled.emit(checked)
        self.rescan()

    def _on_toggle_trash_mode(self, checked: bool) -> None:
        self._in_trash_mode = checked
        if checked:
            self._refresh_trash_count()
            self._back_btn.setVisible(True)
            self._breadcrumb_lbl.setText(
                f"🗑 Lixeira isolada do volume ({len(self._trash_entries)} item(ns))"
            )
            self._populate_grid()
        else:
            self._show_folders_mode()

    def _on_toggle_select_mode(self, checked: bool) -> None:
        self._select_mode = checked
        self._select_btn.setText("Selecionar: ON" if checked else "Selecionar")
        self._grid.setSelectionMode(
            QAbstractItemView.MultiSelection if checked else QAbstractItemView.ExtendedSelection
        )

    def _on_select_all(self) -> None:
        self._grid.selectAll()

    def _on_scan_done(self, gen: int, result: VolumeScanResult) -> None:
        if gen != self._generation or self._volume is None:
            return
        if result.mountpoint != os.path.abspath(self._volume.mountpoint):
            return

        self._scan_result = result
        self._metrics_lbl.setText(
            f"TOTAL {format_bytes(self._volume.total_bytes)}   ·   "
            f"LIVRE {format_bytes(self._volume.free_bytes)}   ·   "
            f"IMAGENS {result.total_images} ({format_bytes(result.total_bytes)})   ·   "
            f"PASTAS {len(result.folders)}"
        )
        self.status_message.emit(
            f"scan {result.mountpoint} -> {result.total_images} img(s) em "
            f"{len(result.folders)} pasta(s) ({result.elapsed_seconds:.2f}s)"
        )

        if self._in_trash_mode:
            self._populate_grid()
            return
        if self._collection_bar.current is not None:
            self._on_collection_selected()
            return

        if self._current_folder is not None:
            match = next(
                (f for f in result.folders if f.folder_path == self._current_folder.folder_path),
                None,
            )
            if match is not None:
                self._show_folder_images(match)
                return

        self._show_folders_mode()

    def _show_folders_mode(self) -> None:
        self._in_trash_mode = False
        self._trash_btn.setChecked(False)
        self._current_folder = None
        self._collection_bar.reset_view()
        self._back_btn.setVisible(False)
        self._breadcrumb_lbl.setText("Pastas do volume")
        self._populate_grid()

    def _show_folder_images(self, folder: FolderGroup) -> None:
        self._in_trash_mode = False
        self._trash_btn.setChecked(False)
        self._current_folder = folder
        self._back_btn.setVisible(True)
        self._breadcrumb_lbl.setText(f"Pasta: {folder.display_name} ({folder.count})")
        self._populate_grid()

    def _apply_filter(self, _text: str) -> None:
        self._populate_grid()

    def _sorted_images(self, images: list[ImageEntry]) -> list[ImageEntry]:
        mode = self._sort_combo.currentData()
        if mode == "name_desc":
            return sorted(images, key=lambda i: i.name.lower(), reverse=True)
        if mode == "date_desc":
            return sorted(images, key=lambda i: i.mtime, reverse=True)
        if mode == "date_asc":
            return sorted(images, key=lambda i: i.mtime)
        if mode == "size_desc":
            return sorted(images, key=lambda i: i.size_bytes, reverse=True)
        if mode == "size_asc":
            return sorted(images, key=lambda i: i.size_bytes)
        return sorted(images, key=lambda i: i.name.lower())

    def _sorted_folders(self, folders: list[FolderGroup]) -> list[FolderGroup]:
        mode = self._sort_combo.currentData()
        if mode == "name_desc":
            return sorted(folders, key=lambda f: f.display_name.lower(), reverse=True)
        if mode == "size_desc":
            return sorted(folders, key=lambda f: f.total_bytes, reverse=True)
        if mode == "size_asc":
            return sorted(folders, key=lambda f: f.total_bytes)
        if mode == "date_desc":
            return sorted(
                folders,
                key=lambda f: max((i.mtime for i in f.images), default=0.0),
                reverse=True,
            )
        if mode == "date_asc":
            return sorted(
                folders,
                key=lambda f: min((i.mtime for i in f.images), default=0.0),
            )
        return sorted(folders, key=lambda f: f.display_name.lower())

    def _populate_grid(self) -> None:
        self._grid.clear()
        self._items_by_path.clear()
        if self._volume is None:
            self._update_action_bar()
            return

        query = self._filter_edit.text().strip().lower()
        mp = self._volume.mountpoint

        if self._in_trash_mode:
            for t_entry in self._trash_entries:
                if query and query not in t_entry.name.lower():
                    continue
                label = f"{t_entry.name}\n{format_bytes(t_entry.size_bytes)}"
                item = QListWidgetItem(label)
                item.setIcon(self._placeholder_icon)
                item.setData(Qt.UserRole, ("trash", t_entry))
                item.setToolTip(f"Original: {t_entry.original_path}\nExcluído em: {t_entry.deleted_at}")
                self._grid.addItem(item)
                self._items_by_path[t_entry.trashed_path] = item
                self._request_thumb(mp, t_entry.trashed_path)
            self._update_action_bar()
            return

        if self._scan_result is None:
            self._update_action_bar()
            return

        if self._current_folder is None and self._collection_bar.current is None:
            for folder in self._sorted_folders(self._scan_result.folders):
                if query and query not in folder.display_name.lower():
                    continue
                badge = " [.]" if folder.is_hidden else ""
                label = f"{folder.display_name}{badge}\n{folder.count} img · {format_bytes(folder.total_bytes)}"
                item = QListWidgetItem(label)
                item.setIcon(self._placeholder_icon)
                item.setData(Qt.UserRole, ("folder", folder))
                self._grid.addItem(item)

                if folder.images:
                    preview_path = folder.images[0].path
                    self._items_by_path[preview_path] = item
                    self._request_thumb(mp, preview_path)
        else:
            for img in self._visible_images():
                star = "★ " if self._collection_bar.is_favorite(img.path) else ""
                label = f"{star}{img.name}\n{format_bytes(img.size_bytes)}"
                item = QListWidgetItem(label)
                item.setIcon(self._placeholder_icon)
                item.setData(Qt.UserRole, ("image", img))
                self._grid.addItem(item)
                self._items_by_path[img.path] = item
                self._request_thumb(mp, img.path)

        self._update_action_bar()

    def _visible_images(self) -> list[ImageEntry]:
        if self._scan_result is None:
            return []
        collection = self._collection_bar.current
        if collection is not None:
            images = [
                entry for folder in self._scan_result.folders for entry in folder.images
                if self._collection_bar.includes(entry.path)
            ]
        elif self._current_folder is not None:
            images = self._current_folder.images
        else:
            return []
        query = self._filter_edit.text().strip().lower()
        return self._sorted_images([entry for entry in images if query in entry.name.lower()])

    def _request_thumb(self, mountpoint: str, path: str) -> None:
        cached = self._cache.get(mountpoint, path)
        if isinstance(cached, QImage) and not cached.isNull():
            item = self._items_by_path.get(path)
            if item is not None:
                item.setIcon(QIcon(QPixmap.fromImage(cached)))
            return
        QThreadPool.globalInstance().start(
            _ThumbTask(
                self._generation, mountpoint, path, THUMB_SIZE, self._signals, self._cancelled, self._mount_ids
            )
        )

    def _on_thumb_ready(self, gen: int, mountpoint: str, path: str, image: QImage) -> None:
        if gen != self._generation or self._volume is None:
            return
        if mountpoint != self._volume.mountpoint:
            return
        self._cache.put(mountpoint, path, image)
        item = self._items_by_path.get(path)
        if item is not None:
            item.setIcon(QIcon(QPixmap.fromImage(image)))

    def _on_grid_item_clicked(self, item: QListWidgetItem) -> None:
        from PySide6.QtWidgets import QApplication

        mods = QApplication.keyboardModifiers()
        if self._select_mode or (mods & (Qt.ControlModifier | Qt.ShiftModifier)):
            return
        self._activate_item(item)

    def _on_grid_item_double_clicked(self, item: QListWidgetItem) -> None:
        self._activate_item(item)

    def _activate_item(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.UserRole)
        if not data:
            return
        kind, payload = data
        if kind == "folder":
            self._show_folder_images(payload)
        elif kind == "image":
            self.image_clicked.emit(payload, self._visible_images())

    def _selected_image_entries(self) -> list[ImageEntry]:
        entries: list[ImageEntry] = []
        for item in self._grid.selectedItems():
            data = item.data(Qt.UserRole)
            if data and data[0] == "image":
                entries.append(data[1])
        return entries

    def _selected_trash_entries(self) -> list[TrashEntry]:
        entries: list[TrashEntry] = []
        for item in self._grid.selectedItems():
            data = item.data(Qt.UserRole)
            if data and data[0] == "trash":
                entries.append(data[1])
        return entries

    def _update_action_bar(self) -> None:
        in_trash = self._in_trash_mode
        selected = self._selected_image_entries()
        self._collection_bar.set_selection([entry.path for entry in selected], in_trash)
        self._file_menu_btn.setEnabled(self._volume is not None)
        for action in (self._open_dir_action, self._move_action, self._shred_action):
            action.setVisible(not in_trash)
        self._to_trash_btn.setVisible(not in_trash)
        self._restore_btn.setVisible(in_trash)
        self._shred_trash_btn.setVisible(in_trash)
        self._empty_trash_action.setVisible(in_trash)

        if in_trash:
            sel = self._selected_trash_entries()
            self._sel_lbl.setText(
                f"{len(sel)} item(ns) selecionado(s) na lixeira"
                if sel
                else f"Lixeira: {len(self._trash_entries)} item(ns)"
            )
            self._restore_btn.setEnabled(bool(sel))
            self._shred_trash_btn.setEnabled(bool(sel))
            self._empty_trash_action.setEnabled(bool(self._trash_entries))
        else:
            self._sel_lbl.setText(
                f"{len(selected)} arquivo(s) selecionado(s)" if selected else "Nenhum arquivo selecionado"
            )
            has_sel = bool(selected)
            self._open_dir_action.setEnabled(has_sel or self._current_folder is not None)
            self._move_action.setEnabled(has_sel)
            self._to_trash_btn.setEnabled(has_sel)
            self._shred_action.setEnabled(has_sel)

    def _on_open_selected_dir(self) -> None:
        sel = self._selected_image_entries()
        if sel:
            dir_path = os.path.dirname(sel[0].path)
        elif self._current_folder is not None:
            dir_path = self._current_folder.folder_path
        else:
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(dir_path))

    def _on_move_selected(self) -> None:
        volume = self._volume
        if volume is None:
            return
        sel = self._selected_image_entries()
        if not sel:
            return
        start_dir = self._current_folder.folder_path if self._current_folder else self._volume.mountpoint
        dest = QFileDialog.getExistingDirectory(self, "Mover imagens selecionadas para...", start_dir)
        if not dest or not self._volume_is_current(volume):
            return

        if volume.is_encrypted:
            try:
                volume_relative(volume.mountpoint, dest)
            except (OSError, ValueError):
                resp = QMessageBox.warning(
                    self,
                    "Aviso de Privacidade",
                    "O destino fica fora da partição criptografada ou não pôde ser validado.\n"
                    "Mover imagens para esse destino pode expor os arquivos. Continuar?",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                if resp != QMessageBox.Yes or not self._volume_is_current(volume):
                    return

        def move():
            for entry in sel:
                volume_relative(volume.mountpoint, entry.path)
            return move_files([entry.path for entry in sel], dest)

        moved = self._run_file_action(volume, move)
        if moved:
            self._collection_bar.remap(dict(moved))
            old_paths = [old for old, _ in moved]
            self._cache.purge_mountpoint(volume.mountpoint)
            self.files_removed.emit(old_paths)
            self.status_message.emit(f"movido(s) {len(moved)} arquivo(s) -> {dest}")
            self.rescan()

    def _on_trash_selected(self) -> None:
        volume = self._volume
        if volume is not None:
            self.send_to_trash(volume, [entry.path for entry in self._selected_image_entries()])

    def send_to_trash(self, volume: VolumeInfo, paths: list[str]) -> None:
        if not paths:
            return
        trashed = self._run_file_action(
            volume, lambda: trash_files(volume.mountpoint, paths)
        )
        if trashed:
            self._cancel_workers()
            self._cache.purge_mountpoint(volume.mountpoint)
            self.files_removed.emit(trashed)
            self.status_message.emit(
                f"{len(trashed)} imagem(ns) enviada(s) para a lixeira isolada da partição"
            )
            self.rescan()

    def _on_shred_selected(self) -> None:
        volume = self._volume
        if volume is None:
            return
        sel = self._selected_image_entries()
        if not sel:
            return
        resp = QMessageBox.warning(
            self,
            "Exclusão Permanente (Shred)",
            f"Tentar sobrescrever e excluir {len(sel)} imagem(ns)?\n\n"
            "A ação ignora a lixeira. A eficácia da sobrescrita depende do disco "
            "e do sistema de arquivos.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if resp != QMessageBox.Yes:
            return
        def shred():
            for entry in sel:
                volume_relative(volume.mountpoint, entry.path)
            return [entry.path for entry in sel if shred_file(entry.path)]

        shredded = self._run_file_action(volume, shred)
        if shredded:
            self._collection_bar.remap(dict.fromkeys(shredded))
            self._cache.purge_mountpoint(volume.mountpoint)
            self.files_removed.emit(shredded)
            self.status_message.emit(f"shred: {len(shredded)} imagem(ns) destruída(s)")
            self.rescan()

    def _on_restore_trash(self) -> None:
        volume = self._volume
        if volume is None:
            return
        sel = self._selected_trash_entries()
        if not sel:
            return
        restored = self._run_file_action(
            volume, lambda: restore_trash_paths(volume.mountpoint, [entry.trash_id for entry in sel])
        )
        if restored is None:
            return
        self._collection_bar.remap(dict(restored))
        self._refresh_trash_count()
        self._populate_grid()
        self.status_message.emit(f"restaurado(s) {len(restored)} arquivo(s) da lixeira")
        self.rescan()

    def _on_shred_trash_selected(self) -> None:
        self._delete_trash(self._selected_trash_entries(), empty=False)

    def _on_empty_trash(self) -> None:
        self._delete_trash(self._trash_entries.copy(), empty=True)

    def _delete_trash(self, entries: list[TrashEntry], *, empty: bool) -> None:
        volume = self._volume
        if volume is None or not entries:
            return
        title = "Esvaziar lixeira" if empty else "Apagar definitivamente"
        target = f"todos os {len(entries)} itens" if empty else f"{len(entries)} item(ns) selecionado(s)"
        resp = QMessageBox.warning(
            self,
            title,
            f"Apagar {target} da lixeira? A galeria tentará sobrescrever os arquivos antes de removê-los. "
            "A restauração pela galeria ficará indisponível.\n\n"
            "SSDs, sistemas de arquivos com cópia na gravação e backups podem preservar cópias dos dados.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if resp != QMessageBox.Yes:
            return

        def delete() -> int:
            self._cancel_workers()
            self._cache.purge_mountpoint(volume.mountpoint)
            return shred_trash_items(volume.mountpoint, [entry.trash_id for entry in entries])

        count = self._run_file_action(volume, delete)
        if count is None:
            return
        self._collection_bar.remap(
            dict.fromkeys(entry.original_path for entry in entries if not os.path.lexists(entry.trashed_path))
        )
        self._refresh_trash_count()
        self._populate_grid()
        self.status_message.emit(f"Arquivos apagados da lixeira: {count}")

    def _run_file_action(self, volume: VolumeInfo, action: Callable[[], T]) -> T | None:
        if not self._volume_is_current(volume):
            return None
        try:
            return action()
        except BatchInterrupted as exc:
            QMessageBox.warning(self, "Operação interrompida", str(exc))
            return exc.completed if self._volume_is_current(volume) else None
        except (OSError, ValueError) as exc:
            self._cache.purge_mountpoint(volume.mountpoint)
            self.discard_thumbnails()
            self.rescan()
            QMessageBox.warning(self, "Operação interrompida", str(exc))
            return None

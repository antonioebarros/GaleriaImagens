"""Main application window combining DiskView-style layout, mount watcher, and 70% viewer."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from galeria.core.ram_cache import RamCache
from galeria.core.scanner import ImageEntry
from galeria.core.volumes import (
    DiskInfo,
    VolumeInfo,
    discover_disks,
    read_mount_ids,
    read_proc_mounts_signature,
)
from galeria.themes.terminal_dark import TERMINAL_DARK, THEMES, Theme, build_stylesheet
from galeria.ui.gallery_view import GalleryView
from galeria.ui.image_editor import ImageEditor
from galeria.ui.tiled_viewer import TiledViewer
from galeria.ui.sidebar import SidebarWidget


class MainWindow(QMainWindow):
    """Main window for Galeria de Imagens."""

    def __init__(self, theme: Theme = TERMINAL_DARK) -> None:
        super().__init__()
        self._theme = theme
        self._cache = RamCache(max_items=2000)
        self._known_mounts: dict[str, tuple[str, tuple[str, ...]]] = {}
        self._last_proc_mounts = ""
        self._active_volume: VolumeInfo | None = None
        self._editor: ImageEditor | None = None

        self.setWindowTitle("Galeria — Terminal de Imagens & Privacidade")
        self.resize(1360, 840)
        self.setStyleSheet(build_stylesheet(self._theme))

        self._setup_ui()
        self._refresh_volumes(initial=True)

        # Lightweight mount/unmount watcher (checks mountinfo every 1.5s)
        self._mount_timer = QTimer(self)
        self._mount_timer.setInterval(1500)
        self._mount_timer.timeout.connect(self._check_mounts_changed)
        self._mount_timer.start()

        # RAM stats refresh timer
        self._stats_timer = QTimer(self)
        self._stats_timer.setInterval(2000)
        self._stats_timer.timeout.connect(self._update_ram_indicator)
        self._stats_timer.start()

    def _setup_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 1. Top Terminal Bar
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(14, 8, 14, 8)
        top_layout.setSpacing(8)

        prompt_lbl = QLabel("Galeria de imagens")
        top_layout.addWidget(prompt_lbl, 1)

        refresh_btn = QPushButton("↻ Atualizar")
        refresh_btn.clicked.connect(lambda: self._refresh_volumes(initial=False))
        top_layout.addWidget(refresh_btn)

        purge_btn = QPushButton("Limpar RAM")
        purge_btn.setToolTip("Descartar as miniaturas e fechar os visualizadores e o editor")
        purge_btn.clicked.connect(self._on_purge_ram)
        top_layout.addWidget(purge_btn)

        themes = QComboBox()
        themes.setAccessibleName("Tema")
        for label, theme in THEMES.items():
            themes.addItem(label, theme)
        index = themes.findData(self._theme)
        if index < 0:
            themes.addItem(self._theme.name, self._theme)
            index = themes.count() - 1
        themes.setCurrentIndex(index)
        themes.currentIndexChanged.connect(lambda _index: self._set_theme(themes.currentData()))
        top_layout.addWidget(themes)

        help_btn = QPushButton("? Ajuda")
        help_btn.clicked.connect(self._show_help)
        top_layout.addWidget(help_btn)

        root_layout.addWidget(top_bar)

        # 2. Main Area (Sidebar | Gallery + ~70% Viewer)
        self._outer_splitter = QSplitter(Qt.Horizontal)
        self._outer_splitter.setHandleWidth(2)

        self._sidebar = SidebarWidget()
        self._sidebar.volume_selected.connect(self._on_volume_selected)
        self._outer_splitter.addWidget(self._sidebar)

        self._content_splitter = QSplitter(Qt.Horizontal)
        self._content_splitter.setHandleWidth(4)

        self._gallery = GalleryView(ram_cache=self._cache)
        self._gallery.image_clicked.connect(self._on_image_clicked)
        self._gallery.files_removed.connect(self._on_files_removed)
        self._gallery.hidden_toggled.connect(self._on_hidden_toggled)
        self._gallery.status_message.connect(self._log)
        self._content_splitter.addWidget(self._gallery)

        self._viewer = TiledViewer()
        self._viewer.setVisible(False)
        self._viewer.closed.connect(self._on_viewer_closed)
        self._viewer.edit_requested.connect(self._on_edit_requested)
        self._content_splitter.addWidget(self._viewer)

        self._outer_splitter.addWidget(self._content_splitter)
        self._outer_splitter.setStretchFactor(0, 0)
        self._outer_splitter.setStretchFactor(1, 1)

        root_layout.addWidget(self._outer_splitter, 1)

        # 3. Bottom Session Status Bar
        status_bar = QFrame()
        status_bar.setObjectName("StatusBar")
        status_layout = QHBoxLayout(status_bar)
        status_layout.setContentsMargins(14, 5, 14, 5)
        status_layout.setSpacing(12)

        self._status_lbl = QLabel("> pronto")
        self._status_lbl.setObjectName("MutedText")
        self._status_lbl.setTextFormat(Qt.PlainText)
        status_layout.addWidget(self._status_lbl, 1)

        self._ram_lbl = QLabel("RAM: 0/2000")
        self._ram_lbl.setObjectName("QuietText")
        status_layout.addWidget(self._ram_lbl)

        root_layout.addWidget(status_bar)

    def _set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.setStyleSheet(build_stylesheet(theme))

    def _log(self, msg: str) -> None:
        now = datetime.now().strftime("%H:%M:%S")
        self._status_lbl.setText(f"> [{now}] {msg}")

    def _update_ram_indicator(self) -> None:
        count, max_items = self._cache.stats()
        self._ram_lbl.setText(f"RAM: {count}/{max_items} (0 disco)")

    def _check_mounts_changed(self) -> None:
        sig = read_proc_mounts_signature()
        if sig != self._last_proc_mounts:
            self._refresh_volumes(initial=False)

    def _refresh_volumes(self, initial: bool = False) -> None:
        signature = read_proc_mounts_signature()
        mount_ids = read_mount_ids(signature)
        invalidated = set()
        if not initial and signature:
            for mp, (_, ids) in self._known_mounts.items():
                if ids and ids != mount_ids.get(mp, ()):
                    invalidated.add(mp)
                    self._discard_volume(mp)
        try:
            disks: list[DiskInfo] = discover_disks()
        except Exception as exc:
            self._log(f"erro ao listar discos: {exc}")
            return

        self._last_proc_mounts = signature
        new_mounts = {
            v.mountpoint: (v.device_path, mount_ids.get(v.mountpoint, ()))
            for disk in disks for v in disk.volumes
        }
        if not initial:
            changed = {mp for mp, info in self._known_mounts.items() if new_mounts.get(mp) != info}
            for mp in sorted(changed - invalidated):
                self._discard_volume(mp)
            invalidated.update(changed)
            for mp in sorted(new_mounts.keys() - self._known_mounts.keys()):
                self._log(f"novo volume detectado: {mp}")

        self._known_mounts = new_mounts
        self._sidebar.set_disks(disks, invalidated)
        self._update_ram_indicator()

    def _discard_volume(self, mountpoint: str) -> None:
        if self._editor is not None and self._editor.volume.mountpoint == mountpoint:
            self._editor.reject()
        if self._active_volume is not None and self._active_volume.mountpoint == mountpoint:
            self._active_volume = None
        self._gallery.clear_if_mountpoint(mountpoint)
        self._viewer.clear_if_mountpoint(mountpoint)
        purged = self._cache.purge_mountpoint(mountpoint)
        self._log(f"Volume removido de {mountpoint}. {purged} miniatura(s) descartada(s).")

    def _on_volume_selected(self, volume: VolumeInfo) -> None:
        expected = self._known_mounts.get(volume.mountpoint)
        if expected is not None and expected[1]:
            if read_mount_ids().get(volume.mountpoint, ()) != expected[1]:
                self._log("A montagem mudou. Atualize a lista de volumes.")
                return
        if self._editor is not None:
            self._editor.reject()
        self._active_volume = volume
        self._viewer.clear()
        self._gallery.set_volume(volume)

    def _on_image_clicked(self, entry: ImageEntry, siblings: list[ImageEntry]) -> None:
        if self._active_volume is None:
            return
        was_hidden = not self._viewer.isVisible()
        self._viewer.setVisible(True)
        self._viewer.open_image(entry, siblings, self._active_volume.mountpoint)
        if was_hidden:
            total_w = max(100, self._content_splitter.width())
            self._content_splitter.setSizes([int(total_w * 0.30), int(total_w * 0.70)])

    def _on_viewer_closed(self) -> None:
        self._viewer.setVisible(False)

    def _on_files_removed(self, paths: list[str]) -> None:
        if self._editor is not None and self._editor.entry.path in paths:
            self._editor.reject()
        self._viewer.discard_paths(paths)

    def _on_edit_requested(self, entry: ImageEntry, mountpoint: str) -> None:
        self._check_mounts_changed()
        volume = self._active_volume
        if volume is None or volume.mountpoint != mountpoint or self._editor is not None:
            return
        try:
            editor = ImageEditor(entry, volume, self)
        except (OSError, ValueError, MemoryError) as exc:
            QMessageBox.warning(self, "Não foi possível abrir o editor", str(exc))
            return
        self._editor = editor
        editor.finished.connect(self._on_editor_finished)
        editor.exported.connect(self._on_exported)
        editor.trash_requested.connect(self._on_editor_trash_requested)
        editor.show()

    def _on_editor_trash_requested(self) -> None:
        if self._editor is not None:
            self._gallery.send_to_trash(self._editor.volume, [self._editor.entry.path])

    def _on_editor_finished(self, _result: int) -> None:
        editor = self._editor
        self._editor = None
        if editor is not None:
            editor.deleteLater()

    def _on_exported(self, path: str) -> None:
        self._gallery.rescan()
        self._log(f"Cópia salva em {path}")

    def _on_purge_ram(self) -> None:
        if self._editor is not None:
            self._editor.reject()
        self._gallery.discard_thumbnails()
        self._viewer.clear()
        count = self._cache.purge_all()
        self._log(f"RAM limpa manualmente: {count} miniatura(s) descartada(s)")
        self._update_ram_indicator()

    def _on_hidden_toggled(self, show_hidden: bool) -> None:
        if not show_hidden:
            if self._editor is not None and self._editor.entry.is_hidden:
                self._editor.reject()
            self._viewer.discard_hidden()

    def _show_help(self) -> None:
        QMessageBox.information(
            self,
            "Ajuda — Galeria Terminal",
            "• Selecione um volume na barra lateral e abra uma pasta.\n"
            "• Use Ctrl ou Shift para marcar imagens. O menu Coleções reúne favoritos e álbuns.\n"
            "• Abra uma foto e use Painéis para dividir o visualizador. A próxima foto abre no painel ativo.\n"
            "• Use Editar para transformar a foto e Salvar cópia para exportar.\n"
            "• Selecione uma foto e use Enviar à lixeira. Abra a lixeira do volume para restaurar "
            "ou apagar definitivamente.\n"
            "• Arraste as divisórias para ajustar os tamanhos. Use a roda do mouse para zoom.\n"
            "• Arraste a imagem com o botão do meio ou o botão esquerdo. Use ← / → para navegar "
            "e Esc para fechar o painel.",
        )

    def closeEvent(self, event) -> None:
        self._mount_timer.stop()
        self._stats_timer.stop()
        if self._editor is not None:
            self._editor.reject()
        self._viewer.clear()
        self._gallery.set_volume(None)
        self._cache.purge_all()
        super().closeEvent(event)

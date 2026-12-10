"""Left sidebar: Disks & Volumes tree + Hardware/Volume metadata panel."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from galeria.core.volumes import DiskInfo, VolumeInfo, ascii_bar, format_bytes


class SidebarWidget(QWidget):
    """Displays physical disks, mounted partitions, and selected volume details."""

    volume_selected = Signal(object)  # VolumeInfo

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._volumes_by_mount: dict[str, VolumeInfo] = {}
        self._selected_mountpoint: str | None = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        self.setMinimumWidth(260)
        self.setMaximumWidth(340)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Top: DISCOS & VOLUMES
        top_frame = QFrame()
        top_frame.setObjectName("SidebarPanel")
        top_layout = QVBoxLayout(top_frame)
        top_layout.setContentsMargins(12, 12, 12, 8)
        top_layout.setSpacing(8)

        title = QLabel("DISCOS & VOLUMES")
        title.setObjectName("SectionTitle")
        top_layout.addWidget(title)

        self._list = QListWidget()
        self._list.setSpacing(2)
        self._list.itemClicked.connect(self._on_item_clicked)
        top_layout.addWidget(self._list, 1)

        root_layout.addWidget(top_frame, 1)

        # Bottom: HARDWARE / VOLUME
        hw_frame = QFrame()
        hw_frame.setObjectName("HardwarePanel")
        hw_layout = QVBoxLayout(hw_frame)
        hw_layout.setContentsMargins(12, 10, 12, 12)
        hw_layout.setSpacing(6)

        hw_title = QLabel("HARDWARE / VOLUME")
        hw_title.setObjectName("SectionTitle")
        hw_layout.addWidget(hw_title)

        self._hw_grid = QGridLayout()
        self._hw_grid.setContentsMargins(0, 2, 0, 0)
        self._hw_grid.setHorizontalSpacing(10)
        self._hw_grid.setVerticalSpacing(3)

        self._hw_fields: dict[str, QLabel] = {}
        labels = [
            ("Dispositivo", "device"),
            ("Modelo", "model"),
            ("Mídia", "media"),
            ("Interface", "tran"),
            ("Capacidade", "size"),
            ("Sistema", "fstype"),
            ("Montagem", "mount"),
            ("Criptografia", "crypto"),
        ]
        for row, (label_text, key) in enumerate(labels):
            k_lbl = QLabel(f"{label_text} :")
            k_lbl.setObjectName("QuietText")
            v_lbl = QLabel("—")
            v_lbl.setObjectName("MutedText")
            v_lbl.setWordWrap(True)
            self._hw_grid.addWidget(k_lbl, row, 0, Qt.AlignTop)
            self._hw_grid.addWidget(v_lbl, row, 1, Qt.AlignTop)
            self._hw_fields[key] = v_lbl

        self._hw_grid.setColumnStretch(1, 1)
        hw_layout.addLayout(self._hw_grid)
        root_layout.addWidget(hw_frame, 0)

    def set_disks(self, disks: list[DiskInfo], removed: set[str] | None = None) -> None:
        """Rebuild the disk & partition list while preserving selection if still mounted."""
        self._list.clear()
        self._volumes_by_mount.clear()
        if removed and self._selected_mountpoint in removed:
            self._selected_mountpoint = None

        selected_still_exists = False
        first_volume_item: QListWidgetItem | None = None

        for disk in disks:
            header_text = f"▾ [{disk.media_type}] {disk.name} · {format_bytes(disk.size_bytes)}"
            header_item = QListWidgetItem(header_text)
            header_item.setFlags(Qt.ItemIsEnabled)  # Not selectable
            font = header_item.font()
            font.setBold(True)
            header_item.setFont(font)
            self._list.addItem(header_item)

            for vol in disk.volumes:
                self._volumes_by_mount[vol.mountpoint] = vol
                bar = ascii_bar(vol.used_percent, width=6)
                line1 = f"  └─ {vol.display_tag}"
                line2 = f"     {bar} {vol.used_percent:.0f}% · livre {format_bytes(vol.free_bytes)}"
                item = QListWidgetItem(f"{line1}\n{line2}")
                item.setData(Qt.UserRole, vol.mountpoint)
                self._list.addItem(item)

                if first_volume_item is None:
                    first_volume_item = item
                if vol.mountpoint == self._selected_mountpoint:
                    self._list.setCurrentItem(item)
                    self._update_hardware_panel(vol)
                    selected_still_exists = True

        if not selected_still_exists:
            if first_volume_item is not None:
                mp = first_volume_item.data(Qt.UserRole)
                self._list.setCurrentItem(first_volume_item)
                self._select_mountpoint(mp)
            else:
                self._selected_mountpoint = None
                self._clear_hardware_panel()

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        mp = item.data(Qt.UserRole)
        if mp:
            self._select_mountpoint(mp)

    def _select_mountpoint(self, mountpoint: str) -> None:
        vol = self._volumes_by_mount.get(mountpoint)
        if vol is None:
            return
        self._selected_mountpoint = mountpoint
        self._update_hardware_panel(vol)
        self.volume_selected.emit(vol)

    def _update_hardware_panel(self, vol: VolumeInfo) -> None:
        self._hw_fields["device"].setText(vol.device_path)
        self._hw_fields["model"].setText(vol.disk_model)
        self._hw_fields["media"].setText(vol.disk_media)
        self._hw_fields["tran"].setText(vol.disk_tran.lower())
        self._hw_fields["size"].setText(format_bytes(vol.total_bytes))
        self._hw_fields["fstype"].setText(vol.fstype)
        self._hw_fields["mount"].setText(vol.mountpoint)
        self._set_encryption_status(vol.is_encrypted)

    def _clear_hardware_panel(self) -> None:
        for lbl in self._hw_fields.values():
            lbl.setText("—")
        self._set_encryption_status(None)

    def _set_encryption_status(self, encrypted: bool | None) -> None:
        label = self._hw_fields["crypto"]
        labels = {True: "LUKS (aberto e montado)", False: "Não criptografado", None: "—"}
        label.setText(labels[encrypted])
        label.setObjectName("EncryptedVolume" if encrypted else "MutedText")
        label.style().unpolish(label)
        label.style().polish(label)

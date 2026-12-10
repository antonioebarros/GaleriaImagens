"""Volume discovery and mount/unmount detection via lsblk and /proc/mounts."""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any


IGNORED_FSTYPES = frozenset({"squashfs", "swap", "tmpfs", "devtmpfs", "proc", "sysfs"})
IGNORED_MOUNT_PREFIXES = ("/snap/", "/proc", "/sys", "/dev", "/run/user/")


def format_bytes(num_bytes: int) -> str:
    """Format byte count into human-readable IEC/SI-style units."""
    if num_bytes < 0:
        return "0 B"
    units = ("B", "KB", "MB", "GB", "TB", "PB")
    value = float(num_bytes)
    for unit in units:
        if value < 1024.0 or unit == units[-1]:
            if unit in ("B", "KB"):
                return f"{int(round(value))} {unit}"
            if value >= 100:
                return f"{value:.0f} {unit}"
            return f"{value:.1f} {unit}" if value >= 10 else f"{value:.2f} {unit}"
        value /= 1024.0
    return f"{num_bytes} B"


def ascii_bar(percent: float, width: int = 8) -> str:
    """Render an ASCII block progress bar like [████░░░░]."""
    clamped = max(0.0, min(100.0, percent))
    filled = int(round((clamped / 100.0) * width))
    return f"[{'█' * filled}{'░' * (width - filled)}]"


@dataclass(frozen=True)
class VolumeInfo:
    """Represents a mounted partition/volume."""

    name: str
    device_path: str
    mountpoint: str
    fstype: str
    size_bytes: int
    total_bytes: int
    used_bytes: int
    free_bytes: int
    used_percent: float
    is_encrypted: bool
    label: str | None
    disk_name: str
    disk_model: str
    disk_media: str
    disk_tran: str

    @property
    def display_tag(self) -> str:
        """Short tag for sidebar display, e.g. '/media/andb/hd2 [LUKS]'."""
        tag = self.mountpoint
        if self.is_encrypted:
            tag += " [LUKS]"
        return tag


@dataclass
class DiskInfo:
    """Represents a physical disk containing one or more mounted volumes."""

    name: str
    device_path: str
    model: str
    media_type: str  # SSD, HDD, USB, NVME, DISK
    tran: str
    size_bytes: int
    volumes: list[VolumeInfo] = field(default_factory=list)


def _detect_media_type(dev: dict[str, Any]) -> str:
    tran = (dev.get("tran") or "").lower()
    name = (dev.get("name") or "").lower()
    rm = bool(dev.get("rm"))
    rota = dev.get("rota")
    if tran == "usb" or rm:
        return "USB"
    if tran == "nvme" or name.startswith("nvme"):
        return "NVME"
    if rota is False or rota == 0:
        return "SSD"
    if rota is True or rota == 1:
        return "HDD"
    return "DISK"


def _statvfs_usage(mountpoint: str, fallback_size: int) -> tuple[int, int, int, float]:
    try:
        st = os.statvfs(mountpoint)
        total = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        used = max(0, total - (st.f_bfree * st.f_frsize))
        pct = (used / total * 100.0) if total > 0 else 0.0
        return total, used, free, pct
    except OSError:
        return fallback_size, 0, fallback_size, 0.0


def _collect_volumes(
    node: dict[str, Any],
    disk_name: str,
    disk_model: str,
    disk_media: str,
    disk_tran: str,
    inherited_encrypted: bool = False,
) -> list[VolumeInfo]:
    volumes: list[VolumeInfo] = []
    node_type = (node.get("type") or "").lower()
    fstype = (node.get("fstype") or "").lower()
    is_encrypted = inherited_encrypted or node_type == "crypt" or fstype == "crypto_luks"

    mountpoint = node.get("mountpoint")
    if mountpoint and mountpoint != "[SWAP]":
        if fstype not in IGNORED_FSTYPES and not any(
            mountpoint.startswith(p) for p in IGNORED_MOUNT_PREFIXES
        ):
            size_bytes = int(node.get("size") or 0)
            total, used, free, pct = _statvfs_usage(mountpoint, size_bytes)
            kname = node.get("kname") or node.get("name") or ""
            dev_path = f"/dev/{kname}" if kname and not kname.startswith("/dev/") else kname
            volumes.append(
                VolumeInfo(
                    name=node.get("name") or kname,
                    device_path=dev_path,
                    mountpoint=mountpoint,
                    fstype=fstype or "unknown",
                    size_bytes=size_bytes,
                    total_bytes=total,
                    used_bytes=used,
                    free_bytes=free,
                    used_percent=pct,
                    is_encrypted=is_encrypted,
                    label=node.get("label"),
                    disk_name=disk_name,
                    disk_model=disk_model,
                    disk_media=disk_media,
                    disk_tran=disk_tran,
                )
            )

    for child in node.get("children") or []:
        volumes.extend(
            _collect_volumes(
                child,
                disk_name=disk_name,
                disk_model=disk_model,
                disk_media=disk_media,
                disk_tran=disk_tran,
                inherited_encrypted=is_encrypted,
            )
        )
    return volumes


def parse_lsblk_json(raw_json: str) -> list[DiskInfo]:
    """Parse lsblk --json output into DiskInfo and VolumeInfo objects."""
    data = json.loads(raw_json)
    disks: list[DiskInfo] = []
    for dev in data.get("blockdevices") or []:
        dev_type = (dev.get("type") or "").lower()
        if dev_type not in ("disk", "loop"):
            continue
        name = dev.get("name") or ""
        model = (dev.get("model") or "").strip() or ("Loop Device" if dev_type == "loop" else name)
        media_type = "LOOP" if dev_type == "loop" else _detect_media_type(dev)
        tran = (dev.get("tran") or dev_type).upper()
        size_bytes = int(dev.get("size") or 0)

        volumes = _collect_volumes(
            dev,
            disk_name=name,
            disk_model=model,
            disk_media=media_type,
            disk_tran=tran,
        )
        if not volumes:
            continue

        disks.append(
            DiskInfo(
                name=name,
                device_path=f"/dev/{name}",
                model=model,
                media_type=media_type,
                tran=tran,
                size_bytes=size_bytes,
                volumes=volumes,
            )
        )
    return disks


def discover_disks() -> list[DiskInfo]:
    """Run lsblk to discover all disks and mounted volumes."""
    cmd = [
        "lsblk",
        "--json",
        "-b",
        "-o",
        "NAME,KNAME,TYPE,SIZE,MOUNTPOINT,FSTYPE,MODEL,TRAN,RM,ROTA,LABEL,UUID",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=5)
    return parse_lsblk_json(res.stdout)


def read_proc_mounts_signature() -> str:
    """Return mountinfo, including IDs that change when a volume is remounted."""
    try:
        with open("/proc/self/mountinfo", "r", encoding="utf-8", errors="surrogateescape") as fh:
            return fh.read()
    except OSError:
        return ""


def read_mount_ids(signature: str | None = None) -> dict[str, tuple[str, ...]]:
    """Group mount IDs by decoded Linux mountpoint, including stacked mounts."""
    if signature is None:
        signature = read_proc_mounts_signature()
    return _parse_mount_ids(signature)


@lru_cache(maxsize=1)
def _parse_mount_ids(signature: str) -> dict[str, tuple[str, ...]]:
    by_path: dict[str, list[str]] = {}
    for line in signature.split("\n"):
        fields = line.split(" ")
        if len(fields) < 6:
            continue
        path = re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), fields[4])
        by_path.setdefault(path, []).append(fields[0])
    return {path: tuple(sorted(ids)) for path, ids in by_path.items()}

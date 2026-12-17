"""Isolated per-partition folder and image scanner (no cross-mount, no symlinks)."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from threading import Event

from PIL import features

from galeria.core.collections import COLLECTION_DIR
from galeria.core.volume_paths import volume_relative
from galeria.core.volumes import read_mount_ids


IMAGE_EXTENSIONS = frozenset({
    ".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".apng", ".webp", ".gif",
    ".bmp", ".tiff", ".tif", ".ico", ".tga", ".pcx", ".psd",
    ".pbm", ".pgm", ".ppm", ".pnm",
})
if "avif" in features.get_supported():
    IMAGE_EXTENSIONS |= {".avif", ".avifs"}
if features.check("jpg_2000"):
    IMAGE_EXTENSIONS |= {".jp2", ".j2k"}

SKIP_DIR_NAMES = frozenset(
    {"lost+found", "node_modules", "__pycache__", ".git", ".venv", ".galeria_trash", COLLECTION_DIR}
)


@dataclass(frozen=True)
class ImageEntry:
    """Metadata for a single image file (kept in RAM only)."""

    name: str
    path: str
    folder_path: str
    size_bytes: int
    mtime: float
    is_hidden: bool


@dataclass
class FolderGroup:
    """Android-style album/folder grouping images inside a partition."""

    folder_path: str
    display_name: str
    is_hidden: bool
    images: list[ImageEntry] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.images)

    @property
    def total_bytes(self) -> int:
        return sum(img.size_bytes for img in self.images)


@dataclass
class VolumeScanResult:
    """Result of scanning a single mounted volume."""

    mountpoint: str
    folders: list[FolderGroup]
    total_images: int
    total_bytes: int
    elapsed_seconds: float


def _is_image_file(name: str) -> bool:
    _, ext = os.path.splitext(name)
    return ext.lower() in IMAGE_EXTENSIONS


def default_roots_for_volume(mountpoint: str) -> list[str]:
    """Return sensible default directories to scan for a given mountpoint.

    For the OS root ('/') or '/home', defaults to standard user picture
    directories (Imagens, Pictures, Fotos, Photos, Wallpapers) if present,
    avoiding unrelated program/project files. Other disks scan freely from
    their mountpoint root.
    """
    norm_root = os.path.abspath(mountpoint)
    if norm_root not in ("/", "/home"):
        return [norm_root]

    try:
        root_dev = os.stat(norm_root, follow_symlinks=False).st_dev
    except OSError:
        return []

    user_home = os.path.abspath(os.path.expanduser("~"))
    try:
        home_st = os.stat(user_home, follow_symlinks=False)
    except OSError:
        return []

    if home_st.st_dev != root_dev:
        return []

    candidates = ("Imagens", "Pictures", "Fotos", "Photos", "Wallpapers")
    found = [
        os.path.join(user_home, name)
        for name in candidates
        if os.path.isdir(os.path.join(user_home, name))
    ]
    return found if found else [user_home]


def scan_volume(
    mountpoint: str,
    show_hidden: bool = False,
    scan_roots: list[str] | None = None,
    cancelled: Event | None = None,
) -> VolumeScanResult:
    """Scan a mounted partition for images grouped by folder.

    - Never follows symlinks.
    - Never crosses filesystem/mountpoint boundaries (st_dev check).
    - Excludes dot-prefixed files and folders unless show_hidden is True.
    """
    t0 = time.monotonic()
    norm_root = os.path.abspath(mountpoint)
    try:
        root_dev = os.stat(norm_root, follow_symlinks=False).st_dev
    except OSError:
        return VolumeScanResult(
            mountpoint=norm_root,
            folders=[],
            total_images=0,
            total_bytes=0,
            elapsed_seconds=0.0,
        )

    roots = scan_roots if scan_roots is not None else default_roots_for_volume(norm_root)
    mount_ids = read_mount_ids()
    nested_mounts = {
        path for path in mount_ids
        if path != norm_root and os.path.commonpath((norm_root, path)) == norm_root
    }
    valid_roots: list[tuple[str, bool]] = []
    for r in roots:
        abs_r = os.path.abspath(r)
        try:
            rel = volume_relative(norm_root, abs_r, mount_ids=mount_ids)
        except (OSError, ValueError):
            continue
        parts = rel.split(os.sep) if rel != "." else []
        if any(part in SKIP_DIR_NAMES for part in parts):
            continue
        hidden = any(part.startswith(".") for part in parts)
        if (show_hidden or not hidden) and os.path.isdir(abs_r):
            valid_roots.append((abs_r, hidden))

    if not valid_roots:
        return VolumeScanResult(
            mountpoint=norm_root,
            folders=[],
            total_images=0,
            total_bytes=0,
            elapsed_seconds=time.monotonic() - t0,
        )

    folders: list[FolderGroup] = []
    total_images = 0
    total_bytes = 0
    visited_dirs: set[str] = set()

    stack = list(reversed(valid_roots))

    while stack:
        if cancelled is not None and cancelled.is_set():
            break
        current_dir, dir_hidden = stack.pop()
        if current_dir in visited_dirs:
            continue
        visited_dirs.add(current_dir)
        try:
            entries = list(os.scandir(current_dir))
        except (OSError, PermissionError):
            continue

        dir_images: list[ImageEntry] = []
        subdirs: list[tuple[str, bool]] = []

        for entry in entries:
            name = entry.name
            entry_hidden = dir_hidden or name.startswith(".")
            if entry_hidden and not show_hidden:
                continue

            if name in SKIP_DIR_NAMES or entry.path in nested_mounts:
                continue

            try:
                if entry.is_symlink():
                    continue
                st = entry.stat(follow_symlinks=False)
            except (OSError, PermissionError):
                continue

            if st.st_dev != root_dev:
                # Never cross into another mounted partition
                continue

            if entry.is_dir(follow_symlinks=False):
                subdirs.append((entry.path, entry_hidden))
            elif entry.is_file(follow_symlinks=False) and _is_image_file(name):
                dir_images.append(
                    ImageEntry(
                        name=name,
                        path=entry.path,
                        folder_path=current_dir,
                        size_bytes=st.st_size,
                        mtime=st.st_mtime,
                        is_hidden=entry_hidden,
                    )
                )

        if dir_images:
            dir_images.sort(key=lambda i: i.name.lower())
            rel = os.path.relpath(current_dir, norm_root)
            display_name = "/" if rel == "." else rel
            folders.append(
                FolderGroup(
                    folder_path=current_dir,
                    display_name=display_name,
                    is_hidden=dir_hidden,
                    images=dir_images,
                )
            )
            total_images += len(dir_images)
            total_bytes += sum(i.size_bytes for i in dir_images)

        # Push in reverse sorted order so stack pops alphabetically
        subdirs.sort(key=lambda d: d[0].lower(), reverse=True)
        stack.extend(subdirs)

    folders.sort(key=lambda f: f.display_name.lower())
    elapsed = time.monotonic() - t0
    return VolumeScanResult(
        mountpoint=norm_root,
        folders=folders,
        total_images=total_images,
        total_bytes=total_bytes,
        elapsed_seconds=elapsed,
    )

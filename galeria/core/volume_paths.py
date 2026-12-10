"""Validate paths before using files from a mounted volume."""

import os
import stat

from galeria.core.volumes import read_mount_ids


def volume_relative(
    mountpoint: str,
    path: str,
    *,
    allow_missing: bool = False,
    mount_ids: dict[str, tuple[str, ...]] | None = None,
) -> str:
    """Return a path relative to the volume, rejecting symlinks and other devices."""
    root = os.path.abspath(mountpoint)
    absolute = os.path.abspath(path)
    if os.path.commonpath((root, absolute)) != root:
        raise ValueError("Caminho fora do volume.")

    root_stat = os.lstat(root)
    if not stat.S_ISDIR(root_stat.st_mode):
        raise ValueError("Ponto de montagem inválido.")

    relative = os.path.relpath(absolute, root)
    current = root
    if relative != ".":
        if mount_ids is None:
            mount_ids = read_mount_ids()
        for part in relative.split(os.sep):
            current = os.path.join(current, part)
            if current in mount_ids:
                raise ValueError("Caminho cruza outro ponto de montagem.")
            try:
                info = os.lstat(current)
            except FileNotFoundError:
                if allow_missing:
                    break
                raise
            if stat.S_ISLNK(info.st_mode) or info.st_dev != root_stat.st_dev:
                raise ValueError("Caminho contém um link simbólico ou cruza outro volume.")
    return relative

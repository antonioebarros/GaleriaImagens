"""Favorites and virtual albums stored on the volume that holds the photos."""

from __future__ import annotations

import fcntl
import json
import os
import stat
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from galeria.core.private_index import save_index
from galeria.core.volume_paths import volume_relative

COLLECTION_DIR = ".galeria_collections"


@dataclass
class Collections:
    favorites: set[str] = field(default_factory=set)
    albums: dict[str, set[str]] = field(default_factory=dict)


class CollectionStore:
    def __init__(self, mountpoint: str) -> None:
        self.mountpoint = os.path.abspath(mountpoint)
        directory = self.mountpoint
        # The OS filesystem root usually belongs to root. Use a private path
        # in the user's home only when that home is on the same mount.
        if self.mountpoint in ("/", "/home"):
            home = os.path.expanduser("~")
            try:
                volume_relative(self.mountpoint, home)
            except (OSError, ValueError):
                pass
            else:
                directory = home
        self.directory = os.path.join(directory, COLLECTION_DIR)
        self.path = os.path.join(self.directory, "index.json")

    def load(self) -> Collections:
        volume_relative(self.mountpoint, self.path, allow_missing=True)
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return Collections()
        with os.fdopen(fd, "r", encoding="utf-8") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError("Índice de coleções inválido.")
            try:
                data = json.load(stream)
                if data["version"] != 1 or not isinstance(data["albums"], dict):
                    raise ValueError
                return Collections(
                    self._paths(data["favorites"]),
                    {name: self._paths(paths) for name, paths in data["albums"].items()},
                )
            except (TypeError, KeyError, ValueError) as exc:
                raise ValueError("Índice de coleções inválido.") from exc

    @staticmethod
    def _paths(paths: list[str]) -> set[str]:
        if not isinstance(paths, list):
            raise ValueError
        for path in paths:
            if (
                not isinstance(path, str) or not path
                or os.path.isabs(path) or os.path.normpath(path) != path
                or "\x00" in path or path.split(os.sep)[0] in (".", "..")
            ):
                raise ValueError
        return set(paths)

    def relative_paths(self, paths: Iterable[str]) -> set[str]:
        return {volume_relative(self.mountpoint, path) for path in paths}

    def update(self, change: Callable[[Collections], None], *, create: bool = True) -> Collections:
        volume_relative(self.mountpoint, self.directory, allow_missing=True)
        if create:
            os.makedirs(self.directory, mode=0o700, exist_ok=True)
        try:
            fd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except FileNotFoundError:
            if not create:
                return Collections()
            raise
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            previous = self.load()
            current = Collections(
                set(previous.favorites), {name: set(paths) for name, paths in previous.albums.items()}
            )
            change(current)
            if current != previous:
                save_index(self.path, {
                    "version": 1,
                    "favorites": sorted(current.favorites),
                    "albums": {name: sorted(paths) for name, paths in current.albums.items()},
                })
            return current
        finally:
            os.close(fd)

    def update_paths(self, changes: dict[str, str | None]) -> Collections:
        remapped = {}
        for old, new in changes.items():
            relative = volume_relative(self.mountpoint, old, allow_missing=True)
            try:
                destination = volume_relative(self.mountpoint, new) if new else None
            except (OSError, ValueError):
                destination = None
            remapped[relative] = destination

        def apply(collections: Collections) -> None:
            for paths in (collections.favorites, *collections.albums.values()):
                replacements = {remapped[path] for path in paths if path in remapped}
                paths.difference_update(remapped)
                paths.update(path for path in replacements if path is not None)

        return self.update(apply, create=False)

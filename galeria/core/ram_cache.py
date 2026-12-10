"""Volatile RAM-only thumbnail and metadata cache with instant per-mountpoint purge."""

from __future__ import annotations

import gc
import threading
from collections import OrderedDict
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PySide6.QtGui import QImage


class RamCache:
    """Thread-safe LRU cache stored strictly in volatile RAM.

    Never writes anything to disk. Supports instant purge by mountpoint
    (e.g. when an encrypted partition is unmounted/closed) or full wipe.
    """

    def __init__(self, max_items: int = 2000) -> None:
        self._max_items = max(1, max_items)
        self._lock = threading.Lock()
        # Key: (mountpoint, image_path) -> value (QImage or bytes/object)
        self._store: OrderedDict[tuple[str, str], object] = OrderedDict()

    def get(self, mountpoint: str, path: str) -> object | None:
        key = (mountpoint, path)
        with self._lock:
            val = self._store.get(key)
            if val is not None:
                self._store.move_to_end(key)
            return val

    def put(self, mountpoint: str, path: str, image: object) -> None:
        key = (mountpoint, path)
        with self._lock:
            if key in self._store:
                self._store.move_to_end(key)
            self._store[key] = image
            while len(self._store) > self._max_items:
                self._store.popitem(last=False)

    def purge_mountpoint(self, mountpoint: str) -> int:
        """Remove all cached entries for a specific mountpoint and reclaim memory."""
        with self._lock:
            keys_to_del = [k for k in self._store if k[0] == mountpoint]
            for k in keys_to_del:
                del self._store[k]
        if keys_to_del:
            gc.collect()
        return len(keys_to_del)

    def purge_hidden(self, mountpoint: str | None = None) -> int:
        """Remove cached entries whose path has a dot-prefixed segment."""
        with self._lock:
            keys_to_del: list[tuple[str, str]] = []
            for k in self._store:
                mp, path = k
                if mountpoint is not None and mp != mountpoint:
                    continue
                rel = path[len(mp) :].lstrip("/") if path.startswith(mp) else path
                if any(part.startswith(".") for part in rel.split("/") if part):
                    keys_to_del.append(k)
            for k in keys_to_del:
                del self._store[k]
        if keys_to_del:
            gc.collect()
        return len(keys_to_del)

    def purge_all(self) -> int:
        """Wipe all cached entries from RAM."""
        with self._lock:
            count = len(self._store)
            self._store.clear()
        if count:
            gc.collect()
        return count

    def stats(self) -> tuple[int, int]:
        """Return (current_count, max_items)."""
        with self._lock:
            return len(self._store), self._max_items

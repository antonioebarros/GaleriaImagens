"""Privacy-first file operations: move, per-partition isolated trash, and secure shred."""

from __future__ import annotations

import errno
import fcntl
import json
import os
import secrets
import shutil
import stat
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Generic, Iterable, TypeVar

from galeria.core.local_files import rename_new, sync_directory
from galeria.core.private_index import save_index
from galeria.core.volume_paths import volume_relative


TRASH_DIR_NAME = ".galeria_trash"
TRASH_META_FILE = "index.json"
SHRED_CHUNK_SIZE = 1024 * 1024  # 1 MiB
T = TypeVar("T")


class BatchInterrupted(OSError, Generic[T]):
    def __init__(self, cause: Exception, completed: T) -> None:
        super().__init__(str(cause))
        self.completed = completed


@dataclass(frozen=True)
class TrashEntry:
    """Represents a file stored in the partition's isolated trash."""

    trash_id: str
    trashed_path: str
    original_path: str
    name: str
    size_bytes: int
    deleted_at: str


def _trash_root(mountpoint: str) -> str:
    mountpoint = os.path.abspath(mountpoint)
    root = os.path.join(mountpoint, TRASH_DIR_NAME)
    if not os.path.lexists(root):
        home = os.path.expanduser("~")
        if (
            os.path.isabs(home) and home != mountpoint
            and os.path.commonpath((mountpoint, home)) == mountpoint
        ):
            home_trash = os.path.join(home, TRASH_DIR_NAME)
            if os.path.lexists(home_trash) or not os.access(mountpoint, os.W_OK | os.X_OK):
                try:
                    volume_relative(mountpoint, home)
                except (OSError, ValueError):
                    pass
                else:
                    root = home_trash
    volume_relative(mountpoint, root, allow_missing=True)
    return root


@contextmanager
def _lock_trash(mountpoint: str, *, create: bool = False):
    root = _trash_root(mountpoint)
    if create:
        os.makedirs(root, mode=0o700, exist_ok=True)
    try:
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        yield None
        return
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield root
    finally:
        os.close(fd)


def _meta_path(root: str) -> str:
    return os.path.join(root, TRASH_META_FILE)


def _load_trash_meta(mountpoint: str, root: str) -> dict[str, dict]:
    path = _meta_path(root)
    volume_relative(mountpoint, path, allow_missing=True)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return {}
    with os.fdopen(fd, "r", encoding="utf-8") as fh:
        if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
            raise ValueError("Índice da lixeira inválido.")
        try:
            data = json.load(fh)
        except (ValueError, UnicodeError) as exc:
            raise ValueError("Índice da lixeira ilegível.") from exc
    if not isinstance(data, dict):
        raise ValueError("Índice da lixeira inválido.")
    return data


def _save_trash_meta(root: str, meta: dict[str, dict]) -> None:
    save_index(_meta_path(root), meta)


def _regular_file(path: str) -> bool:
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except FileNotFoundError:
        return False


def _stored_file(mountpoint: str, root: str, trash_id: str, info: dict | None) -> str | None:
    name = info.get("stored_name") if isinstance(info, dict) else None
    if not isinstance(name, str) or os.path.splitext(name)[0] != trash_id:
        return None
    if not name or "\x00" in name or name != os.path.basename(name) or name in (".", "..", TRASH_META_FILE):
        return None
    path = os.path.join(root, name)
    try:
        volume_relative(mountpoint, path)
        return path if _regular_file(path) else None
    except (OSError, ValueError):
        return None


def _unique_dest_path(dest_dir: str, filename: str) -> str:
    candidate = os.path.join(dest_dir, filename)
    if not os.path.lexists(candidate):
        return candidate
    stem, ext = os.path.splitext(filename)
    counter = 1
    while True:
        candidate = os.path.join(dest_dir, f"{stem} ({counter}){ext}")
        if not os.path.lexists(candidate):
            return candidate
        counter += 1


def _move_new_file(source: str, destination: str) -> None:
    try:
        rename_new(source, destination)
        return
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise
    before = os.lstat(source)
    dir_path = os.path.dirname(destination)
    fd, temp = tempfile.mkstemp(prefix=".galeria-move-", dir=dir_path)
    try:
        with os.fdopen(fd, "wb") as stream, open(source, "rb") as original:
            shutil.copyfileobj(original, stream)
            stream.flush()
            os.fsync(stream.fileno())
        shutil.copystat(source, temp)
        rename_new(temp, destination)
        sync_directory(dir_path)
        if not os.path.samestat(before, os.lstat(source)):
            raise OSError("O arquivo de origem foi substituído durante a cópia.")
        os.unlink(source)
    finally:
        if os.path.lexists(temp):
            os.unlink(temp)


def move_files(paths: Iterable[str], dest_dir: str) -> list[tuple[str, str]]:
    """Move files into dest_dir without overwriting existing files.

    Returns list of (old_path, new_path) for successfully moved files.
    """
    os.makedirs(dest_dir, exist_ok=True)
    moved: list[tuple[str, str]] = []
    try:
        for src in paths:
            if not _regular_file(src):
                continue
            if os.path.abspath(os.path.dirname(src)) == os.path.abspath(dest_dir):
                continue
            dst = _unique_dest_path(dest_dir, os.path.basename(src))
            _move_new_file(src, dst)
            moved.append((src, dst))
    except OSError as exc:
        raise BatchInterrupted(exc, moved) from exc
    return moved


def trash_files(mountpoint: str, paths: Iterable[str]) -> list[str]:
    """Move files into the volume's isolated .galeria_trash directory.

    Never touches global ~/.local/share/Trash so encrypted data stays inside its volume.
    Returns list of original paths that were trashed.
    """
    with _lock_trash(mountpoint, create=True) as root:
        meta = _load_trash_meta(mountpoint, root)
        pending = {}
        for src in dict.fromkeys(paths):
            relative = volume_relative(mountpoint, src, allow_missing=True)
            if TRASH_DIR_NAME in relative.split(os.sep) or not _regular_file(src):
                continue
            trash_id = secrets.token_hex(8)
            stored_name = trash_id + os.path.splitext(src)[1]
            pending[src] = os.path.join(root, stored_name)
            meta[trash_id] = {
                "stored_name": stored_name,
                "original_path": relative,
                "name": os.path.basename(src),
                "size_bytes": os.path.getsize(src),
                "deleted_at": datetime.now().isoformat(timespec="seconds"),
            }

        if pending:
            # Publish original locations before moving any files.
            _save_trash_meta(root, meta)
        moved = []
        try:
            for src, dst in pending.items():
                volume_relative(mountpoint, src)
                volume_relative(mountpoint, dst, allow_missing=True)
                rename_new(src, dst)
                moved.append(src)
        except (OSError, ValueError) as exc:
            raise BatchInterrupted(exc, moved) from exc
        return moved


def list_trash(mountpoint: str) -> list[TrashEntry]:
    """List all items currently in the partition's isolated trash."""
    t_root = _trash_root(mountpoint)
    if not os.path.isdir(t_root):
        return []
    meta = _load_trash_meta(mountpoint, t_root)
    entries: list[TrashEntry] = []
    for trash_id, info in meta.items():
        stored_path = _stored_file(mountpoint, t_root, trash_id, info)
        if stored_path is None:
            continue
        original = info.get("original_path")
        if not isinstance(original, str) or not original or "\x00" in original:
            continue
        name = info.get("name")
        date = info.get("deleted_at")
        entries.append(
            TrashEntry(
                trash_id=trash_id,
                trashed_path=stored_path,
                original_path=os.path.join(os.path.abspath(mountpoint), original),
                name=name if isinstance(name, str) and name else os.path.basename(original),
                size_bytes=os.path.getsize(stored_path),
                deleted_at=date if isinstance(date, str) else "",
            )
        )

    entries.sort(key=lambda e: e.deleted_at, reverse=True)
    return entries


def restore_from_trash(mountpoint: str, trash_ids: Iterable[str]) -> list[str]:
    """Restore trashed items back to their original folder (or safe unique name)."""
    return [destination for _, destination in restore_trash_paths(mountpoint, trash_ids)]


def restore_trash_paths(mountpoint: str, trash_ids: Iterable[str]) -> list[tuple[str, str]]:
    """Return original and restored paths for files that were moved."""
    restored: list[tuple[str, str]] = []
    with _lock_trash(mountpoint) as root:
        if root is None:
            return restored
        meta = _load_trash_meta(mountpoint, root)
        for tid in trash_ids:
            info = meta.get(tid)
            stored_path = _stored_file(mountpoint, root, tid, info)
            if stored_path is None:
                continue
            original = info.get("original_path")
            if not isinstance(original, str) or not original or "\x00" in original:
                continue
            dest = os.path.join(os.path.abspath(mountpoint), original)
            relative = volume_relative(mountpoint, dest, allow_missing=True)
            if relative == "." or TRASH_DIR_NAME in relative.split(os.sep):
                raise ValueError("Destino de restauração inválido.")
            dest_dir = os.path.dirname(dest)
            os.makedirs(dest_dir, exist_ok=True)
            dest_path = _unique_dest_path(dest_dir, os.path.basename(dest))
            rename_new(stored_path, dest_path)
            sync_directory(dest_dir)
            sync_directory(root)
            meta.pop(tid)
            restored.append((os.path.abspath(dest), dest_path))
        if restored:
            _save_trash_meta(root, meta)
    return restored


def shred_file(path: str) -> bool:
    """Overwrite a file with random data and zeros, rename it, and unlink it.

    Returns True if the file existed and was shredded.
    """
    if not _regular_file(path):
        return False

    fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "r+b") as fh:
        source = os.fstat(fh.fileno())
        if not stat.S_ISREG(source.st_mode):
            return False
        if source.st_nlink > 1:
            raise ValueError("O arquivo tem outros nomes no mesmo volume e não pode ser sobrescrito isoladamente.")
        for pass_random in (True, False):
            fh.seek(0)
            remaining = source.st_size
            while remaining > 0:
                chunk_len = min(SHRED_CHUNK_SIZE, remaining)
                data = os.urandom(chunk_len) if pass_random else b"\x00" * chunk_len
                fh.write(data)
                remaining -= chunk_len
            fh.flush()
            os.fsync(fh.fileno())
    if not os.path.samestat(source, os.lstat(path)):
        raise OSError("O arquivo foi substituído durante a sobrescrita.")

    # Rename to random name before unlinking to scrub filename entry
    parent = os.path.dirname(path)
    random_path = os.path.join(parent, f".shred_{secrets.token_hex(12)}")
    try:
        rename_new(path, random_path)
        target = random_path
    except OSError:
        target = path

    os.unlink(target)
    return True


def shred_trash_items(mountpoint: str, trash_ids: Iterable[str]) -> int:
    """Overwrite and remove selected items in the isolated trash."""
    return _shred_trash(mountpoint, trash_ids)


def empty_trash(mountpoint: str) -> int:
    """Permanently shred all items in the partition's isolated trash."""
    return _shred_trash(mountpoint, None)


def _shred_trash(mountpoint: str, trash_ids: Iterable[str] | None) -> int:
    with _lock_trash(mountpoint) as root:
        if root is None:
            return 0
        meta = _load_trash_meta(mountpoint, root)
        count = 0
        try:
            for tid in tuple(meta) if trash_ids is None else trash_ids:
                path = _stored_file(mountpoint, root, tid, meta.get(tid))
                if path is not None and shred_file(path):
                    del meta[tid]
                    count += 1
            if set(os.listdir(root)) <= {TRASH_META_FILE}:
                shred_file(_meta_path(root))
            elif count:
                _save_trash_meta(root, meta)
        except (OSError, ValueError) as exc:
            raise BatchInterrupted(exc, count) from exc
        return count

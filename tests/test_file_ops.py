"""Tests for move, isolated per-partition trash, restore, and secure shred."""

import json
import os
from pathlib import Path

import pytest
from galeria.core.file_ops import (
    empty_trash,
    list_trash,
    move_files,
    restore_from_trash,
    shred_file,
    trash_files,
)
from galeria.core.scanner import scan_volume


def test_move_files_handles_collisions(tmp_path: Path):
    src_dir = tmp_path / "origem"
    dst_dir = tmp_path / "destino"
    src_dir.mkdir()
    dst_dir.mkdir()

    f1 = src_dir / "foto.jpg"
    f1.write_bytes(b"new-data")
    existing = dst_dir / "foto.jpg"
    existing.write_bytes(b"old-data")

    moved = move_files([str(f1)], str(dst_dir))
    assert len(moved) == 1
    assert not f1.exists()
    assert existing.read_bytes() == b"old-data"
    assert (dst_dir / "foto (1).jpg").read_bytes() == b"new-data"


def test_isolated_trash_and_restore(tmp_path: Path):
    mp = tmp_path / "vol"
    img = mp / "album" / "a.png"
    img.parent.mkdir(parents=True)
    img.write_bytes(b"png-bytes")

    trashed = trash_files(str(mp), [str(img)])
    assert trashed == [str(img)]
    assert not img.exists()
    assert (mp / ".galeria_trash").is_dir()

    # Scanner must never expose .galeria_trash even when show_hidden=True
    scan_res = scan_volume(str(mp), show_hidden=True)
    assert scan_res.total_images == 0

    entries = list_trash(str(mp))
    assert len(entries) == 1
    assert entries[0].name == "a.png"

    restored = restore_from_trash(str(mp), [entries[0].trash_id])
    assert len(restored) == 1
    assert img.exists()
    assert img.read_bytes() == b"png-bytes"
    assert list_trash(str(mp)) == []


def test_shred_file_and_empty_trash(tmp_path: Path):
    mp = tmp_path / "vol"
    f1 = mp / "secret1.jpg"
    f2 = mp / "secret2.jpg"
    mp.mkdir()
    f1.write_bytes(b"A" * 4096)
    f2.write_bytes(b"B" * 4096)

    assert shred_file(str(f1)) is True
    assert not f1.exists()
    assert shred_file(str(f1)) is False

    trash_files(str(mp), [str(f2)])
    assert len(list_trash(str(mp))) == 1
    count = empty_trash(str(mp))
    assert count == 1
    assert list_trash(str(mp)) == []
    assert not (mp / ".galeria_trash" / "index.json").exists()


def test_trash_index_write_failure_leaves_original_in_place(tmp_path: Path, monkeypatch):
    from galeria.core import file_ops

    original = tmp_path / "original.png"
    original.write_bytes(b"foto")

    def fail(*_args):
        raise OSError("Falha simulada ao gravar o índice")

    monkeypatch.setattr(file_ops, "_save_trash_meta", fail)
    with pytest.raises(OSError, match="Falha simulada"):
        trash_files(str(tmp_path), [str(original)])

    assert original.read_bytes() == b"foto"
    assert list_trash(str(tmp_path)) == []


def test_trash_keeps_completed_items_recoverable_if_batch_is_interrupted(tmp_path: Path, monkeypatch):
    from galeria.core import file_ops

    first, second = tmp_path / "a.png", tmp_path / "b.png"
    first.write_bytes(b"a")
    second.write_bytes(b"b")
    rename = file_ops.rename_new

    def fail_second(source, destination):
        if source == str(second):
            raise OSError("Falha simulada")
        rename(source, destination)

    monkeypatch.setattr(file_ops, "rename_new", fail_second)
    with pytest.raises(OSError, match="Falha simulada"):
        trash_files(str(tmp_path), [str(first), str(second)])

    entries = list_trash(str(tmp_path))
    assert [entry.name for entry in entries] == [first.name]
    assert second.read_bytes() == b"b"
    assert restore_from_trash(str(tmp_path), [entries[0].trash_id]) == [str(first)]
    assert first.read_bytes() == b"a"


def test_trash_can_read_legacy_index_and_restore_without_overwriting(tmp_path: Path):
    original = tmp_path / "foto.png"
    original.write_bytes(b"foto nova")
    trash = tmp_path / ".galeria_trash"
    trash.mkdir()
    (trash / "a1.png").write_bytes(b"foto antiga")
    (trash / "index.json").write_text(json.dumps({
        "a1": {"stored_name": "a1.png", "original_path": str(original), "name": original.name}
    }), encoding="utf-8")

    restored = restore_from_trash(str(tmp_path), ["a1"])
    assert restored == [str(tmp_path / "foto (1).png")]
    assert Path(restored[0]).read_bytes() == b"foto antiga"
    assert original.read_bytes() == b"foto nova"


def test_trash_can_use_home_on_the_same_volume_when_root_is_not_writable(tmp_path, monkeypatch):
    volume = tmp_path / "volume"
    home = volume / "home"
    home.mkdir(parents=True)
    original = home / "foto.png"
    original.write_bytes(b"foto")
    monkeypatch.setenv("HOME", str(home))
    original_access = os.access
    monkeypatch.setattr(
        os, "access",
        lambda path, mode: False if path == str(volume) else original_access(path, mode),
    )

    assert trash_files(str(volume), [str(original)]) == [str(original)]
    entries = list_trash(str(volume))
    assert Path(entries[0].trashed_path).parent == home / ".galeria_trash"
    assert restore_from_trash(str(volume), [entries[0].trash_id]) == [str(original)]
    assert original.read_bytes() == b"foto"

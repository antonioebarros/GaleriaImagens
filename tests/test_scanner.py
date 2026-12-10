"""Tests for isolated folder & image scanner with hidden-file filtering."""

from pathlib import Path
from galeria.core.scanner import scan_volume


def _touch(path: Path, data: bytes = b"img") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def test_scan_volume_hides_dot_entries_by_default(tmp_path: Path):
    _touch(tmp_path / "fotos" / "praia.jpg", b"1234")
    _touch(tmp_path / "fotos" / ".secreta.png", b"1234")
    _touch(tmp_path / ".privado" / "oculta.webp", b"123456")
    _touch(tmp_path / "fotos" / "notas.txt", b"ignored")

    res_hidden_off = scan_volume(str(tmp_path), show_hidden=False)
    assert res_hidden_off.total_images == 1
    assert len(res_hidden_off.folders) == 1
    assert res_hidden_off.folders[0].display_name == "fotos"
    assert res_hidden_off.folders[0].images[0].name == "praia.jpg"

    res_hidden_on = scan_volume(str(tmp_path), show_hidden=True)
    assert res_hidden_on.total_images == 3
    assert len(res_hidden_on.folders) == 2
    folder_names = {f.display_name for f in res_hidden_on.folders}
    assert folder_names == {"fotos", ".privado"}


def test_scan_volume_ignores_symlinks(tmp_path: Path):
    real_img = tmp_path / "real" / "ok.png"
    _touch(real_img, b"abc")
    link_img = tmp_path / "real" / "link.png"
    link_img.symlink_to(real_img)

    res = scan_volume(str(tmp_path), show_hidden=False)
    assert res.total_images == 1
    assert res.folders[0].images[0].name == "ok.png"


def test_scan_volume_skips_dev_junk_dirs(tmp_path: Path):
    _touch(tmp_path / "fotos" / "ok.jpg", b"123")
    _touch(tmp_path / ".venv" / "icon.png", b"123")
    _touch(tmp_path / "proj" / "node_modules" / "logo.png", b"123")

    res = scan_volume(str(tmp_path), show_hidden=True)
    assert res.total_images == 1
    assert res.folders[0].display_name == "fotos"


def test_scan_volume_respects_custom_scan_roots(tmp_path: Path):
    _touch(tmp_path / "Imagens" / "a.jpg", b"1")
    _touch(tmp_path / "Steam" / "icon.png", b"2")

    res = scan_volume(str(tmp_path), scan_roots=[str(tmp_path / "Imagens")])
    assert res.total_images == 1
    assert len(res.folders) == 1
    assert res.folders[0].display_name == "Imagens"


def test_scan_rejects_external_linked_and_internal_metadata_roots(tmp_path: Path):
    root = tmp_path / "volume"
    elsewhere = tmp_path / "vizinha"
    _touch(elsewhere / "vizinha.png")
    _touch(root / ".oculta" / "oculta.png")
    _touch(root / ".galeria_collections" / "interna.png")
    (root / "atalho").symlink_to(elsewhere, target_is_directory=True)
    roots = [str(path) for path in (
        elsewhere, root / "atalho", root / ".oculta", root / ".galeria_collections",
    )]

    assert scan_volume(str(root), scan_roots=roots).total_images == 0
    result = scan_volume(str(root), show_hidden=True, scan_roots=roots)
    assert result.total_images == 1
    assert result.folders[0].images[0].is_hidden

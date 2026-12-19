"""Check supported extensions through scan, thumbnail, viewer and editor."""

import pytest
from PIL import Image

from galeria.core.image_document import ImageDocument
from galeria.core.scanner import IMAGE_EXTENSIONS, scan_volume
from galeria.ui.image_loader import read_image


@pytest.mark.parametrize("ext", sorted(IMAGE_EXTENSIONS - {".psd"}))
def test_format_round_trip(tmp_path, ext):
    fmt = Image.registered_extensions()[ext]
    path = tmp_path / ("foto" + ext.upper())
    mode = {".pbm": "1", ".pgm": "L"}.get(ext, "RGB")
    Image.new(mode, (32, 32), "white").save(path, format=fmt)
    assert scan_volume(str(tmp_path)).total_images == 1
    assert read_image(str(path), 16).width() == 16
    assert read_image(str(path)).width() == 32
    assert ImageDocument(str(path)).image.size == (32, 32)


def test_unreadable_image_returns_empty_preview(tmp_path):
    path = tmp_path / "incompleta.pcx"
    path.write_bytes(b"not an image")
    assert read_image(str(path)).isNull()


def test_flat_psd(tmp_path):
    from struct import pack

    # PSD v1, RGB, no resource or layer blocks, uncompressed planes.
    header = pack(">4sH6xHIIHH", b"8BPS", 1, 3, 20, 32, 8, 3)
    path = tmp_path / "composicao.psd"
    path.write_bytes(header + bytes(14) + bytes([255]) * 640 + bytes(1280))
    assert scan_volume(str(tmp_path)).total_images == 1
    assert read_image(str(path), 16).width() == 16
    assert read_image(str(path)).pixelColor(0, 0).name() == "#ff0000"
    assert ImageDocument(str(path)).image.size == (32, 20)

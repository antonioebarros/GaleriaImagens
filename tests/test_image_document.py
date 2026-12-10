import pytest
from PIL import Image

from galeria.core.image_document import EXPORT_FORMATS, ImageDocument, paint_stroke, resize_image


def test_edit_history_and_branching_leave_original_unchanged(tmp_path):
    source = tmp_path / "foto.png"
    Image.new("RGBA", (25, 20), "red").save(source)
    original = source.read_bytes()
    document = ImageDocument(str(source))
    document.apply(lambda pixels: resize_image(pixels, 10, 10))
    document.apply(lambda pixels: paint_stroke(pixels, [(1, 1)], 1, (0, 0, 0, 0)))
    assert document.image.getpixel((1, 1)) == (0, 0, 0, 0)
    document.undo()
    assert document.image.getpixel((1, 1)) == (255, 0, 0, 255)
    document.redo()
    assert document.image.getpixel((1, 1)) == (0, 0, 0, 0)
    document.undo()
    document.apply(lambda pixels: pixels.crop((0, 0, 5, 5)))
    assert not document.can_redo
    assert source.read_bytes() == original


@pytest.mark.parametrize("format_name,ext", EXPORT_FORMATS.items())
def test_export_keeps_the_original_and_removes_exif_by_default(tmp_path, format_name, ext):
    source = tmp_path / "original.jpg"
    original = Image.new("RGB", (10, 8), "green")
    exif = Image.Exif()
    exif[0x010E] = "Descrição privada"
    exif[0x0112] = 6
    original.save(source, exif=exif)
    original_bytes = source.read_bytes()
    document = ImageDocument(str(source))
    destination = tmp_path / ("cópia" + ext)
    document.export(str(destination), format_name)
    with Image.open(destination) as saved:
        assert saved.format == format_name
        assert saved.size == (8, 10)
        assert 0x010E not in saved.getexif()
        assert 0x0112 not in saved.getexif()
    assert source.read_bytes() == original_bytes


def test_export_rejects_a_destination_created_during_encoding(tmp_path):
    source = tmp_path / "original.png"
    destination = tmp_path / "cópia.png"
    Image.new("RGB", (3, 5)).save(source)
    document = ImageDocument(str(source))
    calls = 0

    def validate():
        nonlocal calls
        calls += 1
        if calls == 2:
            destination.write_bytes(b"arquivo concorrente")

    with pytest.raises(FileExistsError):
        document.export(str(destination), "PNG", validate_destination=validate)
    assert destination.read_bytes() == b"arquivo concorrente"
    assert list(tmp_path.glob(".galeria-export-*")) == []

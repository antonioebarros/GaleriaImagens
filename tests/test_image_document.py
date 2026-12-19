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


def test_layers_selection_and_saved_revision(tmp_path):
    source = tmp_path / "base.png"
    Image.new("RGBA", (10, 8), "red").save(source)
    doc = ImageDocument(str(source))
    doc.layer_action("new")
    doc.selection = (2, 1, 6, 4)
    doc.apply(lambda image: Image.new("RGBA", image.size, "blue"), "Pintar")
    assert doc.image.getpixel((1, 1)) == (255, 0, 0, 255)
    assert doc.image.getpixel((2, 1)) == (0, 0, 255, 255)
    doc.layer_action("toggle")
    assert doc.image.getpixel((2, 1)) == (255, 0, 0, 255)
    doc.undo()
    doc.export(str(tmp_path / "copy.png"), "PNG")
    assert not doc.dirty
    doc.layer_action("down")
    assert doc.dirty and not doc.can_redo
    assert doc.image.getpixel((2, 1)) == (255, 0, 0, 255)
    doc.undo()
    assert not doc.dirty
    doc.apply(lambda im: im.crop((0, 0, 1, 8)), "Recorte", whole=True)
    assert doc.selection is None
    assert all(layer.pixels.size == (1, 8) for layer in doc.current.layers)
    doc.jump(0)
    assert len(doc.current.layers) == 1
    doc.redo()
    assert len(doc.current.layers) == 2


def test_layer_extraction_and_delete(tmp_path):
    path = tmp_path / "long.png"
    Image.new("RGBA", (1, 500), "green").save(path)
    doc = ImageDocument(str(path))
    doc.selection = (0, 10, 1, 20)
    doc.layer_action("extract")
    assert doc.current.layers[1].pixels.getbbox() == doc.selection
    doc.layer_action("duplicate")
    doc.layer_action("delete")
    doc.undo()
    assert len(doc.current.layers) == 3
    doc.redo()
    assert len(doc.current.layers) == 2


@pytest.mark.parametrize("format_name,ext", EXPORT_FORMATS.items())
def test_clean_export_strips_private_fields(tmp_path, format_name, ext):
    from PIL.PngImagePlugin import PngInfo
    source = tmp_path / "foto.png"
    fields = PngInfo()
    fields.add_text("Comment", "comentario-privado")
    fields.add_itxt("XML:com.adobe.xmp", "xmp-privado")
    exif = Image.Exif()
    exif[315] = "autor-privado"
    exif[34853] = {1: "N", 2: (10, 15, 20)}
    Image.new("RGBA", (16, 16), "blue").save(source, pnginfo=fields, exif=exif)
    before = source.read_bytes()
    doc = ImageDocument(str(source))
    doc.image.info["icc_profile"] = b"perfil-privado"
    doc.image.info["exif"] = exif.tobytes()
    dest = tmp_path / ("limpa" + ext)
    doc.export(str(dest), format_name)
    with Image.open(dest) as saved:
        assert not {34853, 315}.intersection(saved.getexif())
        assert not {"icc_profile", "exif", "xmp", "Comment"}.intersection(saved.info)
        assert not getattr(saved, "text", {})
    assert b"privado" not in dest.read_bytes()
    assert source.read_bytes() == before


def test_failed_metadata_verification_leaves_no_copy(tmp_path, monkeypatch):
    source = tmp_path / "foto.png"
    Image.new("RGB", (4, 4)).save(source)
    doc = ImageDocument(str(source))
    doc.layer_action("new")

    def reject(path):
        raise ValueError("Metadados encontrados")

    monkeypatch.setattr("galeria.core.image_document._verify_clean_copy", reject)
    with pytest.raises(ValueError, match="Metadados"):
        doc.export(str(tmp_path / "destino.png"), "PNG")
    assert doc.dirty
    assert list(tmp_path.iterdir()) == [source]

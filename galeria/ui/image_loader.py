"""Common decoding for the gallery, thumbnails and standalone viewer."""

from pathlib import Path

from PIL import Image, ImageOps
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QImageReader

from galeria.core.image_document import validate_size
from galeria.core.scanner import IMAGE_EXTENSIONS


def read_image(path: str, edge: int | None = None) -> QImage:
    suffix = Path(path).suffix.lower()
    # Qt reads the first ICO frame. Pillow chooses the largest available icon.
    if suffix == ".ico":
        icon = _read_pillow(path, suffix, edge)
        if not icon.isNull():
            return icon
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    if edge:
        size = reader.size()
        if size.isValid() and max(size.width(), size.height()) > edge:
            reader.setScaledSize(size.scaled(edge, edge, Qt.KeepAspectRatio))
    image = reader.read()
    if not image.isNull() or suffix not in IMAGE_EXTENSIONS or suffix == ".ico":
        return image

    return _read_pillow(path, suffix, edge)


def _read_pillow(path: str, suffix: str, edge: int | None) -> QImage:
    # Restrict the fallback to the expected decoder and the editor's pixel limit.
    fmt = Image.registered_extensions().get(suffix)
    if not fmt:
        return QImage()
    try:
        with Image.open(path, formats=[fmt]) as source:
            validate_size(*source.size)
            if edge:
                source.thumbnail((edge, edge), Image.Resampling.LANCZOS)
            rgba = ImageOps.exif_transpose(source).convert("RGBA")
            return QImage(rgba.tobytes(), rgba.width, rgba.height, rgba.width * 4,
                          QImage.Format_RGBA8888).copy()
    except (OSError, ValueError, SyntaxError, MemoryError, Image.DecompressionBombError):
        return QImage()

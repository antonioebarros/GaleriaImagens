"""In-memory image editing and export to a new file."""

from __future__ import annotations

import os
import tempfile
from collections import deque
from collections.abc import Callable, Sequence

from PIL import Image, ImageDraw, ImageEnhance, ImageOps

from galeria.core.local_files import rename_new

MAX_PIXELS = 20_000_000
HISTORY_BYTES = 128 * 1024 * 1024
EXPORT_FORMATS = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp", "BMP": ".bmp", "TIFF": ".tiff"}
FORMAT_SUFFIXES = {
    "PNG": (".png",), "JPEG": (".jpg", ".jpeg"), "WEBP": (".webp",),
    "BMP": (".bmp",), "TIFF": (".tiff", ".tif"),
}


def validate_size(width: int, height: int) -> None:
    if width < 1 or height < 1 or width * height > MAX_PIXELS:
        raise ValueError("O tamanho deve ficar entre 1 pixel e 20 megapixels.")


def _memory(image: Image.Image) -> int:
    return image.width * image.height * 4


class ImageDocument:
    def __init__(self, path: str) -> None:
        with Image.open(path) as source:
            validate_size(*source.size)
            self.first_frame_only = getattr(source, "n_frames", 1) > 1
            oriented = ImageOps.exif_transpose(source)
            self.exif = oriented.info.get("exif", b"")
            self.image = oriented.convert("RGBA")
            self.image.info.clear()
        self._undos: deque[Image.Image] = deque()
        self._redos: list[Image.Image] = []
        self._undo_bytes = 0

    @property
    def can_undo(self) -> bool:
        return bool(self._undos)

    @property
    def can_redo(self) -> bool:
        return bool(self._redos)

    def _push_undo(self) -> None:
        self._undos.append(self.image)
        self._undo_bytes += _memory(self.image)
        while self._undo_bytes > HISTORY_BYTES:
            self._undo_bytes -= _memory(self._undos.popleft())

    def apply(self, operation: Callable[[Image.Image], Image.Image]) -> None:
        edited = operation(self.image)
        validate_size(*edited.size)
        self._push_undo()
        self._redos.clear()
        self.image = edited

    def undo(self) -> None:
        if self._undos:
            self._redos.append(self.image)
            self.image = self._undos.pop()
            self._undo_bytes -= _memory(self.image)

    def redo(self) -> None:
        if self._redos:
            self._push_undo()
            self.image = self._redos.pop()

    def export(
        self,
        destination: str,
        format_name: str,
        *,
        quality: int = 92,
        include_exif: bool = False,
        validate_destination: Callable[[], None] | None = None,
    ) -> None:
        if format_name not in EXPORT_FORMATS:
            raise ValueError("Formato de exportação inválido.")
        if not destination.lower().endswith(FORMAT_SUFFIXES[format_name]):
            raise ValueError("A extensão precisa corresponder ao formato selecionado.")
        if os.path.lexists(destination):
            raise FileExistsError("Já existe um arquivo com esse nome. Escolha outro destino.")
        if validate_destination is not None:
            validate_destination()

        pixels = self.image
        if format_name in ("JPEG", "BMP"):
            pixels = Image.new("RGB", self.image.size, "white")
            pixels.paste(self.image, mask=self.image.getchannel("A"))
        options = {}
        if format_name in ("JPEG", "WEBP"):
            options["quality"] = quality
        if include_exif and self.exif and format_name != "BMP":
            options["exif"] = self.exif

        # Use the destination directory so publishing the copy is atomic.
        fd, temporary = tempfile.mkstemp(prefix=".galeria-export-", dir=os.path.dirname(destination) or ".")
        try:
            with os.fdopen(fd, "wb") as stream:
                pixels.save(stream, format=format_name, **options)
                stream.flush()
                os.fsync(stream.fileno())
            if validate_destination is not None:
                validate_destination()
            rename_new(temporary, destination)
        finally:
            if os.path.lexists(temporary):
                os.unlink(temporary)


def resize_image(image: Image.Image, width: int, height: int) -> Image.Image:
    validate_size(width, height)
    return image.resize((width, height), Image.Resampling.LANCZOS)


def adjust_image(image: Image.Image, brightness: float, contrast: float, saturation: float) -> Image.Image:
    adjusted = ImageEnhance.Brightness(image).enhance(brightness)
    adjusted = ImageEnhance.Contrast(adjusted).enhance(contrast)
    return ImageEnhance.Color(adjusted).enhance(saturation)


def paint_stroke(
    image: Image.Image, points: Sequence[tuple[int, int]], size: int, color: str | tuple[int, int, int, int]
) -> Image.Image:
    painted = image.copy()
    draw = ImageDraw.Draw(painted)
    if size == 1 and len(points) == 1:
        draw.point(points[0], fill=color)
        return painted
    draw.line(points, fill=color, width=size, joint="curve")
    for x, y in (points[0], points[-1]):
        left, top = x - size // 2, y - size // 2
        draw.ellipse((left, top, left + size - 1, top + size - 1), fill=color)
    return painted


def place_text(image: Image.Image, overlay: Image.Image, position: tuple[int, int]) -> Image.Image:
    edited = image.copy()
    edited.alpha_composite(overlay, dest=position)
    return edited

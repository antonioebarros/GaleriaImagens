"""In-memory image editing and export to a new file."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, replace
from collections.abc import Callable, Sequence

from PIL import Image, ImageDraw, ImageEnhance, ImageOps, features

from galeria.core.local_files import rename_new

MAX_PIXELS = 20_000_000
HISTORY_BYTES = 128 * 1024 * 1024
EXPORT_FORMATS = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp", "BMP": ".bmp", "TIFF": ".tiff"}
FORMAT_SUFFIXES = {
    "PNG": (".png",), "JPEG": (".jpg", ".jpeg"), "WEBP": (".webp",),
    "BMP": (".bmp",), "TIFF": (".tiff", ".tif"),
}


if "avif" in features.get_supported():
    EXPORT_FORMATS["AVIF"] = ".avif"
    FORMAT_SUFFIXES["AVIF"] = (".avif",)


def _verify_clean_copy(path: str) -> None:
    """Reject private metadata before publishing. TIFF also stores structural tags in EXIF."""
    with Image.open(path) as saved:
        private = {"exif", "xmp", "icc_profile", "comment", "photoshop", "iptc"}
        # Author, description, equipment, date, GPS, embedded metadata and maker notes.
        tags = {269, 270, 271, 272, 285, 305, 306, 315, 316, 700, 33432, 33723,
                34377, 34665, 34675, 34853, 37500, 37510}
        if (private.intersection(saved.info) or tags.intersection(saved.getexif())
                or getattr(saved, "text", {})):
            raise ValueError("A verificação encontrou metadados. A cópia não foi salva.")


def validate_size(width: int, height: int) -> None:
    if width < 1 or height < 1 or width * height > MAX_PIXELS:
        raise ValueError("O tamanho deve ficar entre 1 pixel e 20 megapixels.")


def _memory(image: Image.Image) -> int:
    return image.width * image.height * 4


@dataclass(frozen=True)
class Layer:
    name: str
    pixels: Image.Image
    visible: bool = True


@dataclass(frozen=True)
class Revision:
    label: str
    layers: tuple[Layer, ...]
    active: int
    thumbnail: Image.Image
    token: object


def composite(layers: tuple[Layer, ...]) -> Image.Image:
    visible = [layer.pixels for layer in layers if layer.visible]
    if not visible:
        return Image.new("RGBA", layers[0].pixels.size)
    result = visible[0]
    for pixels in visible[1:]:
        result = Image.alpha_composite(result, pixels)
    return result


class ImageDocument:
    def __init__(self, path: str) -> None:
        with Image.open(path) as source:
            validate_size(*source.size)
            self.first_frame_only = getattr(source, "n_frames", 1) > 1
            oriented = ImageOps.exif_transpose(source)
            self.exif = oriented.info.get("exif", b"")
            pixels = oriented.convert("RGBA")
            pixels.info.clear()
        self.history: list[Revision] = []
        self.index = -1
        self.selection: tuple[int, int, int, int] | None = None
        self._next_layer = 1
        self._commit("Original", (Layer("Fundo", pixels),), 0)
        self._saved = self.current.token

    @property
    def current(self) -> Revision:
        return self.history[self.index]

    @property
    def dirty(self) -> bool:
        return self.current.token is not self._saved

    @property
    def can_undo(self) -> bool:
        return self.index > 0

    @property
    def can_redo(self) -> bool:
        return self.index + 1 < len(self.history)

    def _commit(self, label: str, layers: tuple[Layer, ...], active: int) -> None:
        image = composite(layers)
        scale = min(64 / image.width, 48 / image.height, 1)
        thumbnail = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))))
        revision = Revision(label, layers, active, thumbnail, object())
        # Unchanged layers share pixels across revisions. Count each buffer only once.
        seen = {id(layer.pixels) for layer in layers}
        used = 0
        start = self.index + 1
        for i in range(self.index, max(-1, self.index - 99), -1):
            for layer in self.history[i].layers:
                if id(layer.pixels) not in seen:
                    used += _memory(layer.pixels)
                    seen.add(id(layer.pixels))
            if used > HISTORY_BYTES and i != self.index:
                break
            start = i
        self.history = self.history[start:self.index + 1] + [revision]
        self.index = len(self.history) - 1
        self.image = image

    def select_layer(self, index: int) -> None:
        if 0 <= index < len(self.current.layers):
            self.history[self.index] = replace(self.current, active=index)

    def layer_action(self, action: str) -> None:
        layers = list(self.current.layers)
        i = self.current.active
        layer = layers[i]
        if action in ("new", "duplicate", "extract"):
            if len(layers) >= 32 or _memory(self.image) * (len(layers) + 1) > 512 * 1024**2:
                raise ValueError("Limite de camadas atingido para esta imagem.")
            pixels = layer.pixels if action == "duplicate" else Image.new("RGBA", self.image.size)
            if action == "extract":
                if not self.selection:
                    return
                pixels.paste(layer.pixels.crop(self.selection), self.selection[:2])
            i += 1
            layers.insert(i, Layer(f"Camada {self._next_layer}", pixels))
            self._next_layer += 1
            label = {"new": "Nova camada", "duplicate": "Duplicar camada", "extract": "Copiar seleção"}[action]
        elif action == "delete" and len(layers) > 1:
            layers.pop(i)
            i = min(i, len(layers) - 1)
            label = "Excluir camada"
        elif action == "toggle":
            layers[i] = replace(layer, visible=not layer.visible)
            label = "Ocultar camada" if layer.visible else "Mostrar camada"
        elif action in ("up", "down"):
            j = i + (1 if action == "up" else -1)
            if not 0 <= j < len(layers):
                return
            layers[i], layers[j] = layers[j], layers[i]
            i = j
            label = "Mover camada"
        else:
            return
        self._commit(label, tuple(layers), i)

    def apply(self, operation: Callable[[Image.Image], Image.Image], label: str = "Edição",
              *, whole: bool = False) -> None:
        layers = list(self.current.layers)
        i = self.current.active
        if whole:
            first = operation(layers[0].pixels)
            validate_size(*first.size)
            if _memory(first) * len(layers) > 512 * 1024**2:
                raise ValueError("Reduza o tamanho ou o número de camadas.")
            layers[0] = replace(layers[0], pixels=first)
            for j in range(1, len(layers)):
                layers[j] = replace(layers[j], pixels=operation(layers[j].pixels))
        else:
            layer = layers[i]
            if not layer.visible:
                raise ValueError("Mostre a camada ativa antes de editar.")
            edited = operation(layer.pixels)
            if edited.size != self.image.size and len(layers) > 1:
                raise ValueError("Redimensione todas as camadas juntas.")
            if self.selection and edited.size == self.image.size:
                clipped = layer.pixels.copy()
                clipped.paste(edited.crop(self.selection), self.selection[:2])
                edited = clipped
            if edited == layer.pixels:
                return
            layers[i] = replace(layer, pixels=edited)
        validate_size(*layers[i].pixels.size)
        clear = whole or layers[i].pixels.size != self.image.size
        self._commit(label, tuple(layers), i)
        if clear:
            self.selection = None

    def jump(self, index: int) -> None:
        if 0 <= index < len(self.history) and index != self.index:
            image = composite(self.history[index].layers)
            if image.size != self.image.size:
                self.selection = None
            self.index = index
            self.image = image

    def undo(self) -> None:
        self.jump(self.index - 1)

    def redo(self) -> None:
        self.jump(self.index + 1)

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
        elif not include_exif:
            # Rebuild from pixels only, excluding source info, TIFF tags and PNG text.
            pixels = Image.new("RGBA", self.image.size)
            pixels.paste(self.image)
        options = {}
        if format_name in ("JPEG", "WEBP", "AVIF"):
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
            if not include_exif:
                _verify_clean_copy(temporary)
            if validate_destination is not None:
                validate_destination()
            rename_new(temporary, destination)
            self._saved = self.current.token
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

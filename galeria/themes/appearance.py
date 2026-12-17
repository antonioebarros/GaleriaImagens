"""Pixora's local appearance preferences."""

import json
from dataclasses import dataclass, replace

from PySide6.QtCore import QSettings

from galeria.themes import CALMA_GRAFITE, THEMES, Theme

COLORS = {
    "Menta": "#96E6BC", "Gelo": "#99D5FF", "Lavanda": "#C6B4FF",
    "Rosa": "#FFADCA", "Damasco": "#FFBE93", "Mel": "#F1D581", "Prata": "#DEDDE0",
}
KEY = "fosforo.aparencia.v1"


@dataclass(frozen=True)
class Appearance:
    palette: str = "Fósforo"
    color: str = "Menta"
    brightness: int = 50

    def theme(self) -> Theme:
        if self.palette in THEMES:
            return THEMES[self.palette]
        accent = COLORS[self.color]
        return replace(
            CALMA_GRAFITE, name="fosforo", bg_base="#101113", bg_panel="#1C1D20",
            bg_card="#292A2E", bg_hover="#393A3E", bg_selected="#343539",
            border="#38393C", border_active=accent, text_primary="#F5F3ED",
            text_secondary="#B3B3B6", text_muted="#B3B3B6", accent_blue=accent,
            accent_green=accent, accent_cyan=accent, brightness=self.brightness,
        )

    @classmethod
    def load(cls):
        try:
            data = json.loads(QSettings("Pixora", "Pixora").value(KEY, "{}"))
            palette = data.get("tema", "Fósforo")
            color, brightness = data["cor"], data["brilho"]
            if (palette == "Fósforo" or palette in THEMES) and color in COLORS:
                if type(brightness) is int and 0 <= brightness <= 100:
                    return cls(palette, color, brightness)
        except (ValueError, TypeError, KeyError, AttributeError, OSError):
            pass
        return cls()

    def save(self):
        data = {"tema": self.palette, "cor": self.color, "brilho": self.brightness}
        QSettings("Pixora", "Pixora").setValue(KEY, json.dumps(data))

"""Theme palettes and the shared Qt stylesheet."""

from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Theme:
    """Color and typography tokens for the interface."""

    name: str
    bg_base: str
    bg_panel: str
    bg_card: str
    bg_hover: str
    bg_selected: str
    border: str
    border_active: str
    text_primary: str
    text_secondary: str
    text_muted: str
    accent_blue: str
    accent_green: str
    accent_cyan: str
    accent_amber: str
    accent_red: str
    font_family: str | None
    flat_controls: bool = False


TERMINAL_DARK = Theme(
    name="terminal_dark",
    bg_base="#0f1319",
    bg_panel="#131820",
    bg_card="#181f29",
    bg_hover="#1d2633",
    bg_selected="#19283e",
    border="#252e3b",
    border_active="#4c8bf5",
    text_primary="#e6edf3",
    text_secondary="#9aa4b2",
    text_muted="#6b7482",
    accent_blue="#58a6ff",
    accent_green="#3fb950",
    accent_cyan="#39c5cf",
    accent_amber="#d29922",
    accent_red="#f85149",
    font_family='"JetBrains Mono", "Fira Code", "Cascadia Code", "DejaVu Sans Mono", monospace',
)

CALMA_GRAFITE = Theme(
    name="calma_grafite",
    bg_base="#121415",
    bg_panel="#181a1c",
    bg_card="#1d2023",
    bg_hover="#24282c",
    bg_selected="#2a323a",
    border="#2d3135",
    border_active="#718797",
    text_primary="#e6e8ea",
    text_secondary="#c2c8cd",
    text_muted="#9ca5ac",
    accent_blue="#bfd2e0",
    accent_green="#a3b9a9",
    accent_cyan="#c2c8cd",
    accent_amber="#d5bb95",
    accent_red="#e1a2a2",
    font_family=None,
    flat_controls=True,
)

LIGHT = replace(
    TERMINAL_DARK,
    name="light",
    bg_base="#f6f7f8", bg_panel="#ffffff", bg_card="#e9edf2",
    bg_hover="#e0e7ee", bg_selected="#d1e2f5", border="#c4ced9", border_active="#2b5e97",
    text_primary="#182939", text_secondary="#3d5367", text_muted="#52697f",
    accent_blue="#194c80", accent_green="#21663e", accent_cyan="#17616b",
    accent_amber="#795015", accent_red="#9f2832",
)

FOREST = replace(
    TERMINAL_DARK,
    name="forest",
    bg_base="#101917", bg_panel="#17221e", bg_card="#1d2c25",
    bg_hover="#283c32", bg_selected="#294539", border="#3a5045", border_active="#76c69f",
    text_primary="#e6f3ec", text_secondary="#b9d2c5", text_muted="#93ae9e",
    accent_blue="#a0d5ff", accent_green="#91dfa2", accent_cyan="#8bdecb",
    accent_amber="#edcd89", accent_red="#ffa5a0",
)

THEMES = {
    "Calma Grafite": CALMA_GRAFITE,
    "Terminal escuro": TERMINAL_DARK,
    "Claro": LIGHT,
    "Floresta": FOREST,
}


def build_stylesheet(t: Theme = TERMINAL_DARK) -> str:
    """Generate the application QSS stylesheet from theme tokens."""
    typography = f"font-family: {t.font_family}; font-size: 12px;" if t.font_family else ""
    button_background = "transparent" if t.flat_controls else t.bg_card
    button_border = "transparent" if t.flat_controls else t.border
    return f"""
    QMainWindow, QWidget {{
        background-color: {t.bg_base};
        color: {t.text_primary};
        {typography}
    }}
    QLabel {{
        background: transparent;
    }}

    QFrame#TopBar {{
        background-color: {t.bg_panel};
        border-bottom: 1px solid {t.border};
    }}

    QFrame#StatusBar {{
        background-color: {t.bg_panel};
        border-top: 1px solid {t.border};
    }}

    QFrame#SidebarPanel, QFrame#HardwarePanel {{
        background-color: {t.bg_panel};
        border-right: 1px solid {t.border};
    }}

    QFrame#HardwarePanel {{
        border-top: 1px solid {t.border};
    }}

    QLabel#SectionTitle {{
        color: {t.text_muted};
        font-size: 11px;
        font-weight: 600;
        letter-spacing: 0.8px;
    }}

    QLabel#HeaderTitle {{
        color: {t.text_primary};
        font-size: 15px;
        font-weight: 600;
    }}

    QLabel#MutedText, QLabel#ViewerDetails {{
        color: {t.text_secondary};
        font-size: 11px;
    }}
    QLabel#QuietText {{
        color: {t.text_muted};
        font-size: 11px;
    }}
    QLabel#Breadcrumb, QLabel#ZoomValue {{
        color: {t.accent_cyan};
        font-weight: 600;
    }}
    QLabel#EncryptedVolume {{
        color: {t.accent_green};
        font-size: 11px;
        font-weight: 600;
    }}
    QLabel#ViewerTitle {{
        font-weight: 600;
    }}
    QFrame#ViewerToolbar {{
        background-color: {t.bg_panel};
        border-bottom: 1px solid {t.border};
    }}
    QFrame#ViewerFooter, QFrame#GalleryActions {{
        background-color: {t.bg_panel};
        border-top: 1px solid {t.border};
    }}

    QPushButton, QToolButton {{
        background-color: {button_background};
        color: {t.text_primary};
        border: 1px solid {button_border};
        border-radius: 4px;
        padding: 5px 11px;
    }}
    QPushButton:hover, QToolButton:hover {{
        background-color: {t.bg_hover};
        border-color: {t.border if t.flat_controls else t.text_muted};
    }}
    QPushButton:pressed, QToolButton:pressed {{
        background-color: {t.bg_selected};
    }}
    QPushButton[accent="primary"], QPushButton:checked {{
        background-color: {t.bg_selected};
        border-color: {t.border_active};
        color: {t.accent_blue};
    }}
    QPushButton[accent="danger"] {{
        color: {t.accent_red};
        border-color: {t.accent_red};
    }}
    QPushButton:disabled, QToolButton:disabled, QMenu::item:disabled {{
        color: {t.text_muted};
        border-color: {t.border};
        background-color: {t.bg_panel};
    }}
    QMenu::item {{
        padding: 5px 16px;
    }}
    QMenu::item:selected {{
        background-color: {t.bg_selected};
    }}

    QComboBox {{
        background-color: {t.bg_card};
        color: {t.text_primary};
        border: 1px solid {t.border};
        border-radius: 4px;
        padding: 4px 10px;
    }}
    QComboBox:hover {{
        border-color: {t.text_muted};
    }}
    QComboBox QAbstractItemView {{
        background-color: {t.bg_panel};
        color: {t.text_primary};
        border: 1px solid {t.border};
        selection-background-color: {t.bg_selected};
    }}

    QLineEdit {{
        background-color: {t.bg_panel};
        color: {t.text_primary};
        border: 1px solid {t.border};
        border-radius: 4px;
        padding: 5px 9px;
        selection-background-color: {t.bg_selected};
    }}
    QLineEdit:focus, QPushButton:focus, QToolButton:focus, QComboBox:focus {{
        border-color: {t.border_active};
    }}

    QListWidget, QTreeWidget {{
        background-color: transparent;
        border: none;
        outline: none;
    }}
    QListWidget::item {{
        border-radius: 4px;
        padding: 4px 6px;
        margin: 1px 0px;
    }}
    QListWidget::item:hover {{
        background-color: {t.bg_hover};
    }}
    QListWidget::item:selected {{
        background-color: {t.bg_selected};
        border: 1px solid {t.border_active};
    }}

    QSplitter::handle {{
        background-color: {t.border};
    }}
    QSplitter::handle:hover {{
        background-color: {t.border_active};
    }}

    QScrollBar:vertical {{
        background: {t.bg_base};
        width: 9px;
        margin: 0px;
    }}
    QScrollBar::handle:vertical {{
        background: {t.border};
        min-height: 24px;
        border-radius: 4px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {t.text_muted};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    QScrollBar:horizontal {{
        background: {t.bg_base};
        height: 9px;
        margin: 0px;
    }}
    QScrollBar::handle:horizontal {{
        background: {t.border};
        min-width: 24px;
        border-radius: 4px;
    }}
    QScrollBar::handle:horizontal:hover {{
        background: {t.text_muted};
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0px;
    }}
    """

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
    brightness: int = 0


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
    header = t.bg_panel
    primary = t.bg_selected
    ink = t.accent_blue
    if t.name == "fosforo":
        typography = "font-size: 15px;"
        primary, ink = t.accent_blue, "#111315"
        # Keep the light at the edge, away from the toolbar commands.
        if t.brightness:
            rgb = tuple(int(primary[i:i+2], 16) for i in (1, 3, 5))
            glow = f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, {round(t.brightness * 1.94)})"
            header = (f"qradialgradient(cx:0.04, cy:-0.24, radius:0.66, fx:0.04, fy:-0.24, "
                      f"stop:0 {glow}, stop:1 {t.bg_panel})")
    return f"""
    QMainWindow, QWidget {{
        background-color: {t.bg_base};
        color: {t.text_primary};
        {typography}
    }}
    QLabel {{
        background: transparent;
    }}

    QLabel#Brand {{
        font-size: 24px;
        font-weight: 600;
    }}
    QFrame#TopBar {{
        background: {header};
        border-bottom: 1px solid {t.border};
    }}

    QTabWidget::pane {{
        border: none;
    }}
    QTabBar::tab {{
        font-size: 14px;
        padding: 8px 10px;
        color: {t.text_secondary};
        background: transparent;
        border-bottom: 2px solid transparent;
    }}
    QTabBar::tab:hover {{
        background: {t.bg_hover};
    }}
    QTabBar::tab:selected {{
        color: {t.accent_blue};
        border-bottom-color: {t.accent_blue};
    }}
    QFrame#EditorPanel {{
        background: {t.bg_panel};
        border-radius: 12px;
    }}
    QFrame#EditorPanel QToolButton {{
        font-size: 13px;
        padding: 4px;
    }}
    QFrame#EditorPanel QToolButton:checked {{
        background: {t.bg_selected};
        color: {t.accent_blue};
    }}
    QFrame#EditorPanel QSpinBox, QFrame#EditorPanel QPlainTextEdit {{
        background: {t.bg_base};
        border: 1px solid {t.border};
        border-radius: 8px;
        padding: 5px;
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

    QFrame#SidebarPanel QListWidget {{
        font-size: 13px;
    }}
    QLabel#SectionTitle {{
        color: {t.text_muted};
        font-size: 12px;
        font-weight: 600;
        letter-spacing: 0.8px;
        text-transform: uppercase;
    }}

    QLabel#HeaderTitle {{
        color: {t.text_primary};
        font-size: 22px;
        font-weight: 600;
    }}

    QLabel#MutedText, QLabel#ViewerDetails {{
        color: {t.text_secondary};
        font-size: 12px;
    }}
    QLabel#QuietText {{
        font-family: monospace;
        color: {t.text_muted};
        font-size: 12px;
    }}
    QLabel#Breadcrumb, QLabel#ZoomValue {{
        color: {t.accent_cyan};
        font-weight: 600;
    }}
    QLabel#EncryptedVolume {{
        color: {t.accent_green};
        font-size: 12px;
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
        background: transparent;
        color: {t.text_primary};
        border: 2px solid transparent;
        border-radius: 9px;
        padding: 5px 8px;
        outline: none;
    }}
    QPushButton:hover, QToolButton:hover {{
        background: {t.bg_hover};
        color: {t.accent_blue};
    }}
    QPushButton:checked, QToolButton:checked {{
        background: {t.bg_selected};
        color: {t.accent_blue};
        font-weight: 600;
    }}
    QPushButton[accent="primary"] {{
        background: {primary};
        color: {ink};
        font-weight: 600;
    }}
    QPushButton[accent="primary"]:hover {{
        background: {t.text_primary};
        color: {t.bg_base};
    }}
    QPushButton[accent="danger"] {{
        color: {t.accent_red};
    }}
    QPushButton:pressed, QToolButton:pressed, QPushButton[accent="primary"]:pressed {{
        background: {t.accent_blue};
        color: {t.bg_base};
    }}
    QPushButton:disabled, QToolButton:disabled, QMenu::item:disabled {{
        color: {t.text_muted};
        background: transparent;
    }}
    QSlider:horizontal {{
        min-height: 24px;
        border: 2px solid transparent;
        border-radius: 9px;
    }}
    QSlider::groove:horizontal {{
        height: 4px;
        background: {t.border};
    }}
    QSlider::sub-page:horizontal, QSlider::handle:horizontal {{
        background: {t.accent_blue};
    }}
    QSlider::handle:horizontal {{
        width: 16px;
        margin: -6px 0;
        border-radius: 8px;
    }}
    QMenu {{
        background: {t.bg_panel};
        border: 1px solid {t.border};
        padding: 4px;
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
        border-radius: 9px;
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
        background-color: {t.bg_base};
        color: {t.text_primary};
        border: 1px solid {t.border};
        border-radius: 9px;
        padding: 5px 9px;
        selection-background-color: {t.bg_selected};
    }}
    QLineEdit:focus, QPushButton[keyboardFocus="true"]:focus, QToolButton[keyboardFocus="true"]:focus, QComboBox:focus, QSlider:focus {{
        border-color: {t.border_active};
    }}

    QPushButton[accent="primary"][keyboardFocus="true"]:focus {{ border-color: {t.text_primary}; }}
    QListWidget, QTreeWidget {{
        background-color: transparent;
        border: none;
        outline: none;
    }}
    QListWidget#ImageGrid {{
        background: {t.bg_panel};
        border: 1px solid {t.border};
        border-radius: 16px;
        padding: 8px;
        font-size: 13px;
    }}
    QListWidget#ImageGrid::item {{
        border-radius: 9px;
    }}
    QListWidget::item {{
        border: 1px solid transparent;
        border-radius: 4px;
        padding: 4px 6px;
        margin: 1px 0px;
    }}
    QListWidget::item:hover {{
        background-color: {t.bg_hover};
    }}
    QListWidget::item:selected {{
        background-color: {t.bg_selected};
        color: {t.text_primary};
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

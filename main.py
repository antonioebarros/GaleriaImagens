"""Entry point for Galeria de Imagens (100% offline, RAM-only cache)."""

from __future__ import annotations

import sys
from PySide6.QtGui import QPixmapCache
from PySide6.QtWidgets import QApplication

from galeria.ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("GaleriaImagens")
    # Disable Qt's global pixmap cache so nothing lingers outside our controlled RamCache
    QPixmapCache.setCacheLimit(0)

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

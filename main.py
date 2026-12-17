"""Entry point for Pixora (offline, RAM-only cache)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QIcon, QPixmapCache
from PySide6.QtWidgets import QApplication, QMessageBox

from galeria import APP_NAME


def local_path(location: str) -> Path:
    if location.startswith("file:/") or ("://" in location and not location.startswith("/")):
        url = QUrl(location)
        if not url.isLocalFile() or url.host() not in ("", "localhost"):
            raise ValueError("Escolha uma imagem local.")
        if url.host():
            url.setHost("")
        location = url.toLocalFile()
    return Path(location).absolute()


def main() -> int:
    parser = argparse.ArgumentParser(description=f"{APP_NAME}, galeria e visualizador de imagens locais.")
    parser.add_argument("imagem", nargs="?", help="arquivo de imagem para abrir no visualizador")
    args = parser.parse_args()
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(QIcon(str(Path(__file__).resolve().with_name("icone2.png"))))
    app.setDesktopFileName("galeria-imagens")
    # Disable Qt's global pixmap cache so nothing lingers outside our controlled RamCache
    QPixmapCache.setCacheLimit(0)

    if args.imagem is None:
        from galeria.ui.main_window import MainWindow

        window = MainWindow()
    else:
        from galeria.ui.single_image_window import SingleImageWindow

        try:
            window = SingleImageWindow(local_path(args.imagem))
        except (OSError, ValueError, RuntimeError):
            QMessageBox.warning(None, APP_NAME, "Não foi possível abrir a imagem local.")
            return 1
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

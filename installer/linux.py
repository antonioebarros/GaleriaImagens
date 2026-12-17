"""Install the Linux desktop application into the current user's home."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

APP_NAME = "Pixora"
# Keep the installed identifier and marker for upgrades and existing MIME associations.
APP_ID = "galeria-imagens"
MANAGED = "# Galeria de Imagens: arquivo gerenciado pelo instalador."
IMAGE_MIME_TYPES = (
    "image/jpeg;image/png;image/webp;image/gif;image/bmp;image/tiff;image/avif;image/apng;"
    "image/vnd.microsoft.icon;image/x-tga;image/x-pcx;image/vnd.adobe.photoshop;image/jp2;"
    "image/x-portable-bitmap;image/x-portable-graymap;image/x-portable-pixmap;image/x-portable-anymap;"
)
SOURCE = Path(__file__).resolve().parents[1]
REQUIREMENTS = SOURCE / "requirements-linux.txt"
ICON = SOURCE / "icone2.png"
QT_CHECK = r"""
from PIL import features
from PySide6.QtCore import QLibrary, QLibraryInfo
from PySide6.QtGui import QImageReader
from PySide6.QtWidgets import QApplication
from galeria.ui.main_window import MainWindow
from pathlib import Path
import os

app = QApplication([])
formats = {bytes(fmt).decode().lower() for fmt in QImageReader.supportedImageFormats()}
missing = {"png", "jpeg", "webp", "gif", "bmp", "tiff"} - formats
if missing:
    raise SystemExit("Formatos ausentes no Qt: " + ", ".join(sorted(missing)))
if not all(features.check(fmt) for fmt in ("jpg", "webp", "libtiff")):
    raise SystemExit("O Pillow precisa oferecer JPEG, WebP e TIFF.")

plugins = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath)) / "platforms"
candidates = []
if os.environ.get("DISPLAY") or not os.environ.get("WAYLAND_DISPLAY"):
    candidates.extend(plugins.glob("libqxcb.so"))
if os.environ.get("WAYLAND_DISPLAY") or not os.environ.get("DISPLAY"):
    candidates.extend(plugins.glob("libqwayland*.so"))
errors = []
for plugin in candidates:
    library = QLibrary(str(plugin))
    if library.load():
        break
    errors.append(library.errorString())
else:
    details = "\n".join(errors) or "Nenhum plug-in gráfico encontrado."
    raise SystemExit("Qt precisa de um plug-in X11 ou Wayland funcional.\n" + details)
"""


def atomic_write(path: Path, content: str, mode: int = 0o644) -> None:
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".galeria-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            os.fchmod(file.fileno(), mode)
            file.write(content)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def managed_file(path: Path) -> bool:
    if path.is_symlink() or not path.is_file():
        return False
    with path.open("rb") as file:
        return MANAGED.encode() in file.read(512).splitlines()


def desktop_exec(path: Path) -> str:
    value = str(path).replace("%", "%%")
    for character in ('\\', '"', '$', '`'):
        value = value.replace(character, '\\' + character)
    return ('"' + value + '"').replace('\\', '\\\\')


def desktop_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")


def update_desktop_cache(directory: Path) -> None:
    updater = shutil.which("update-desktop-database")
    if updater:
        try:
            subprocess.run([updater, "-q", str(directory)], check=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            print("O cache de aplicativos do ambiente gráfico não pôde ser atualizado.", file=sys.stderr)


def system_hint() -> str:
    if shutil.which("apt-get"):
        return "Debian, Ubuntu e Mint: python3-venv, util-linux, libgl1, libegl1, libxcb-cursor0 e libxkbcommon-x11-0"
    if shutil.which("dnf"):
        return "Fedora: python3, util-linux, libglvnd-glx, libglvnd-egl, xcb-util-cursor e libxkbcommon-x11"
    if shutil.which("pacman"):
        return "Arch e Manjaro: python, util-linux, libglvnd, xcb-util-cursor e libxkbcommon-x11"
    if shutil.which("zypper"):
        return "openSUSE: Python com venv e pip, util-linux, libglvnd, libxcb-cursor0 e libxkbcommon-x11-0"
    return "Consulte os pacotes da sua distribuição para Python com venv, util-linux e bibliotecas gráficas do Qt 6."


@contextmanager
def install_lock(data_home: Path):
    fd = os.open(data_home, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def prepare_runtime(root: Path, wheelhouse: Path | None) -> tuple[Path, bool]:
    # Keep the venv at its original path so its entry points remain usable.
    signature = hashlib.sha256(REQUIREMENTS.read_bytes())
    signature.update(os.fsencode(str(Path(sys.executable).resolve())))
    signature.update(sys.version.encode())
    if wheelhouse is not None:
        for wheel in sorted(wheelhouse.glob("*.whl")):
            signature.update(os.fsencode(wheel.name))
    runtime = root / "python" / signature.hexdigest()[:16]
    if (runtime / ".ready").is_file():
        return runtime, False
    if runtime.exists():
        shutil.rmtree(runtime)
    runtime.mkdir(parents=True, mode=0o700)
    try:
        subprocess.run([sys.executable, "-E", "-s", "-m", "venv", str(runtime)], check=True)
        index = (["--no-index", "--find-links", str(wheelhouse)] if wheelhouse is not None
                 else ["--index-url", "https://pypi.org/simple"])
        subprocess.run([
            str(runtime / "bin/python"), "-E", "-s", "-m", "pip", "--isolated", "install",
            "--disable-pip-version-check", "--no-cache-dir", "--only-binary=:all:", *index,
            "-r", str(REQUIREMENTS),
        ], check=True)
    except BaseException:
        shutil.rmtree(runtime)
        raise
    return runtime, True


def install(root: Path, launcher: Path, desktop: Path, wheelhouse: Path | None) -> None:
    if not all(path.is_file() for path in (REQUIREMENTS, ICON, SOURCE / "galeria/__init__.py")):
        raise ValueError("Extraia a pasta inteira do instalador antes de executar install.sh.")
    if not shutil.which("lsblk"):
        raise ValueError("Instale o util-linux, que fornece o comando lsblk.")
    for destination in (launcher, desktop):
        if os.path.lexists(destination) and not managed_file(destination):
            raise ValueError(f"Já existe um arquivo fora desta instalação em {destination}.")
    if not root.exists():
        root.mkdir(mode=0o700)
        atomic_write(root / ".managed", MANAGED + "\n")
    releases = root / "releases"
    releases.mkdir(exist_ok=True)

    runtime, new_runtime = prepare_runtime(root, wheelhouse)
    python = runtime / "bin/python"
    release = Path(tempfile.mkdtemp(dir=releases, prefix="app-"))
    current = root / "current"
    try:
        shutil.copy2(SOURCE / "main.py", release / "main.py")
        shutil.copyfile(ICON, release / ICON.name)
        for module in (SOURCE / "galeria").rglob("*.py"):
            if module.is_file() and not module.is_symlink():
                destination = release / module.relative_to(SOURCE)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(module, destination)
        smoke_env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
        for variable in ("QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH"):
            smoke_env.pop(variable, None)
        subprocess.run([str(python), "-E", "-s", "-B", "-c", QT_CHECK], cwd=release,
                       env=smoke_env, check=True, timeout=30)
        if new_runtime:
            (runtime / ".ready").touch()
        atomic_write(release / "run", f"#!/bin/sh\nexec {shlex.quote(str(python))} -E -s -B "
                     f"{shlex.quote(str(release / 'main.py'))} \"$@\"\n", 0o755)

        launcher.parent.mkdir(parents=True, exist_ok=True)
        desktop.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(launcher, f"#!/bin/sh\n{MANAGED}\nexec "
                     f"{shlex.quote(str(current / 'run'))} \"$@\"\n", 0o755)
        atomic_write(desktop, f"{MANAGED}\n[Desktop Entry]\n"
                     f"Type=Application\nName={APP_NAME}\n"
                     "Comment=Organize e edite imagens locais\n"
                     f"Exec={desktop_exec(launcher)} -- %u\n"
                     f"MimeType={IMAGE_MIME_TYPES}\n"
                     f"Icon={desktop_string(str(current / ICON.name))}\n"
                     "Terminal=false\nCategories=Graphics;Photography;\n")
        with tempfile.TemporaryDirectory(dir=root, prefix=".activate-") as staging:
            link = Path(staging) / "current"
            link.symlink_to(release)
            os.replace(link, current)
        update_desktop_cache(desktop.parent)
    finally:
        if not current.is_symlink() or current.readlink() != release:
            shutil.rmtree(release)
            if new_runtime and not (runtime / ".ready").is_file():
                shutil.rmtree(runtime)


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="install.sh", description=f"Instala o {APP_NAME} para o usuário atual no Linux.",
    )
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--uninstall", action="store_true", help="remove o app e seu atalho")
    actions.add_argument("--wheelhouse", type=Path, metavar="PASTA",
                         help="instala usando wheels já baixados, sem consultar o PyPI")
    args = parser.parse_args()
    if sys.platform != "linux" or sys.version_info < (3, 10):
        parser.error("Use Linux com Python 3.10 ou mais recente.")
    if os.geteuid() == 0:
        parser.error("Execute com seu usuário normal, sem sudo.")

    home = Path.home()
    data_home = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share")
    if not data_home.is_absolute():
        data_home = home / ".local/share"
    root = data_home / APP_ID
    launcher = home / ".local/bin" / APP_ID
    desktop = data_home / "applications" / f"{APP_ID}.desktop"
    if args.uninstall and not data_home.exists():
        print(f"O {APP_NAME} já está desinstalado.")
        return 0
    try:
        wheelhouse = args.wheelhouse.resolve(strict=True) if args.wheelhouse else None
        if wheelhouse is not None and not wheelhouse.is_dir():
            raise ValueError("Informe uma pasta com wheels em --wheelhouse.")
        data_home.mkdir(parents=True, exist_ok=True)
        with install_lock(data_home):
            if os.path.lexists(root) and (root.is_symlink() or not managed_file(root / ".managed")):
                raise ValueError(f"A pasta {root} pertence a outra instalação.")
            if args.uninstall:
                remove_desktop = managed_file(desktop)
                for target in (launcher, desktop):
                    if managed_file(target):
                        target.unlink()
                if remove_desktop:
                    update_desktop_cache(desktop.parent)
                if root.exists():
                    shutil.rmtree(root)
                print(f"{APP_NAME} removido. As imagens, álbuns, favoritos e lixeiras permanecem nos volumes.")
            else:
                install(root, launcher, desktop, wheelhouse)
                print(f"{APP_NAME} instalado. Abra “{APP_NAME}” no menu de aplicativos.")
                print(f"Comando: {shlex.quote(str(launcher))}")
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        if isinstance(exc, subprocess.CalledProcessError):
            detail = f"uma etapa terminou com código {exc.returncode}. Confira a mensagem acima."
        elif isinstance(exc, subprocess.TimeoutExpired):
            detail = "o teste de inicialização do Qt excedeu o tempo limite."
        else:
            detail = str(exc)
        print(f"Falha no instalador: {detail}", file=sys.stderr)
        if isinstance(exc, subprocess.SubprocessError) or "lsblk" in str(exc):
            print(f"Dependências do sistema · {system_hint()}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

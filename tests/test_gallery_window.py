import os
from pathlib import Path
from time import monotonic

import pytest
from PIL import Image
from PySide6.QtCore import QPoint, QThreadPool, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QFileDialog, QInputDialog, QMessageBox

from galeria.core.collections import CollectionStore
from galeria.core.file_ops import list_trash
from galeria.core.volumes import DiskInfo, VolumeInfo
from galeria.themes import CALMA_GRAFITE
from galeria.ui.main_window import MainWindow
from galeria.ui.single_image_window import SingleImageWindow


@pytest.fixture(scope="module")
def application():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    return app


def _wait_until(condition):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        if condition():
            return
        QTest.qWait(10)
    assert condition()


def test_system_viewer_opens_only_the_given_folder_and_supports_fullscreen(application, tmp_path):
    from main import local_path

    original = tmp_path / "Árvore à beira-mar.png"
    for path in (original, tmp_path / "z.png", tmp_path / ".oculta.png"):
        Image.new("RGB", (64, 32), "red").save(path)
    nested = tmp_path / "outra"
    nested.mkdir()
    Image.new("RGB", (64, 32), "blue").save(nested / "ignorada.png")
    (tmp_path / "Atalho.png").symlink_to(original)
    window = SingleImageWindow(local_path(original.as_uri()))
    window.show()
    application.processEvents()
    try:
        assert window.windowTitle() == f"{original.name} — Pixora"
        assert CALMA_GRAFITE.bg_base in window.styleSheet()
        assert set(window._paths) == {original, tmp_path / "z.png"}
        window._advance(-1)
        assert window.windowTitle() == "z.png — Pixora"
        window._advance(1)
        assert window.windowTitle() == f"{original.name} — Pixora"
        window._toggle_fullscreen()
        assert window.isFullScreen() and window._footer.isHidden()
        window._escape()
        assert not window.isFullScreen() and not window._footer.isHidden()
    finally:
        window.close()


def test_system_viewer_releases_the_image_when_its_mount_changes(application, tmp_path, monkeypatch):
    path = tmp_path / "a.png"
    Image.new("RGB", (32, 32)).save(path)
    mounts = {str(tmp_path): ("11",)}
    monkeypatch.setattr("galeria.ui.single_image_window.read_mount_ids", lambda: mounts)
    window = SingleImageWindow(path)
    window.show()
    mounts[str(tmp_path)] = ("12",)
    assert not window._check_mount()
    assert not window.isVisible()


@pytest.fixture
def gallery_window(application, tmp_path, monkeypatch):
    for file_name in ("a.png", "b.png", ".oculta.png"):
        Image.new("RGB", (64, 32), "red").save(tmp_path / file_name)
    volume = VolumeInfo(
        name="teste", device_path="/dev/teste", mountpoint=str(tmp_path), fstype="ext4",
        size_bytes=1000, total_bytes=1000, used_bytes=500, free_bytes=500, used_percent=50,
        is_encrypted=True, label=None, disk_name="teste", disk_model="Teste", disk_media="SSD",
        disk_tran="USB",
    )
    disk = DiskInfo("teste", "/dev/teste", "Teste", "SSD", "USB", 1000, [volume])
    disks = [disk]
    monkeypatch.setattr("galeria.ui.main_window.discover_disks", lambda: disks)
    window = MainWindow()
    window.show()
    try:
        _wait_until(lambda: window._gallery._scan_result is not None)
        yield window, disks
    finally:
        window.close()
        QThreadPool.globalInstance().waitForDone(2000)
        application.processEvents()


def test_collections_themes_and_nested_panels(gallery_window, tmp_path, monkeypatch):
    window, _ = gallery_window
    gallery = window._gallery
    gallery._activate_item(gallery._grid.item(0))
    gallery._grid.item(0).setSelected(True)
    collections = gallery._collection_bar
    collections._favorite.trigger()
    collections._selector.setCurrentIndex(1)
    assert gallery._grid.count() == 1
    assert gallery._grid.item(0).text().startswith("★ a.png")

    monkeypatch.setattr(QInputDialog, "getText", lambda *_args, **_kwargs: ("Viagem", True))
    next(action for action in collections._commands.menu().actions() if action.text() == "Criar álbum…").trigger()
    assert collections._selector.currentData() == ("album", "Viagem")
    collections._selector.setCurrentIndex(0)
    gallery._activate_item(gallery._grid.item(0))
    gallery._grid.item(1).setSelected(True)
    monkeypatch.setattr(QInputDialog, "getItem", lambda *_args, **_kwargs: ("Viagem", True))
    collections._add.trigger()
    assert CollectionStore(str(tmp_path)).load().albums == {"Viagem": {"b.png"}}

    viewer = window._viewer
    gallery._activate_item(gallery._grid.item(0))
    viewer._split_right.trigger()
    gallery._activate_item(gallery._grid.item(1))
    viewer._split_below.trigger()
    gallery._activate_item(gallery._grid.item(0))
    viewer._swap_previous.trigger()
    viewer._swap_previous.trigger()
    assert [Path(panel.current_path()).name for panel in viewer._panels(viewer._root)] == [
        "a.png", "a.png", "b.png",
    ]
    viewer._active.close_viewer()
    assert [Path(panel.current_path()).name for panel in viewer._panels(viewer._root)] == ["a.png", "b.png"]
    themes = next(combo for combo in window.findChildren(QComboBox) if combo.accessibleName() == "Tema")
    assert themes.currentText() == "Calma Grafite"
    themes.setCurrentIndex(themes.findText("Claro"))
    assert window._theme.name == "light"
    themes.setCurrentIndex(themes.findText("Calma Grafite"))
    assert window._theme == CALMA_GRAFITE

    window._on_purge_ram()
    assert window._cache.stats()[0] == 0
    assert viewer._root is None
    assert all(gallery._grid.item(i).icon().cacheKey() == gallery._placeholder_icon.cacheKey()
               for i in range(gallery._grid.count()))


def test_editor_crops_and_saves_copy_then_closes_when_volume_is_removed(
    gallery_window, tmp_path, monkeypatch
):
    window, disks = gallery_window
    gallery = window._gallery
    gallery._activate_item(gallery._grid.item(0))
    gallery._activate_item(gallery._grid.item(0))
    window._viewer._active._edit_btn.click()
    editor = window._editor
    assert editor is not None
    _wait_until(lambda: editor.isVisible() and editor._canvas.viewport().width() > 100)
    editor._mode.setCurrentIndex(1)
    canvas = editor._canvas
    first = canvas.mapFromScene(4, 4)
    last = canvas.mapFromScene(40, 20)
    QTest.mousePress(canvas.viewport(), Qt.LeftButton, pos=first)
    QTest.mouseMove(canvas.viewport(), last)
    QTest.mouseRelease(canvas.viewport(), Qt.LeftButton, pos=last)
    assert editor._document.image.size == (36, 16)

    original = (tmp_path / "a.png").read_bytes()
    destination = tmp_path / "cópia.png"
    monkeypatch.setattr(QFileDialog, "exec", lambda _dialog: QDialog.Accepted)
    monkeypatch.setattr(QFileDialog, "selectedFiles", lambda _dialog: [str(destination)])
    editor._export()
    with Image.open(destination) as exported:
        assert exported.size == (36, 16)
    assert (tmp_path / "a.png").read_bytes() == original

    disks.clear()
    window._refresh_volumes()
    assert window._editor is None
    assert editor._document is None
    assert window._active_volume is None
    assert window._viewer._root is None
    assert gallery._collection_bar._store is None
    assert gallery._grid.count() == 0


def test_remount_at_the_same_path_releases_old_panes(gallery_window, tmp_path, monkeypatch):
    window, disks = gallery_window
    gallery = window._gallery
    mountpoint = str(tmp_path)
    gallery._activate_item(gallery._grid.item(0))
    gallery._activate_item(gallery._grid.item(0))
    assert window._viewer._root is not None

    device = disks[0].volumes[0].device_path
    window._known_mounts[mountpoint] = (device, ("11",))
    escaped_mountpoint = mountpoint.replace(" ", r"\040")
    signature = f"12 1 8:1 / {escaped_mountpoint} rw - ext4 {device} rw\n"
    monkeypatch.setattr("galeria.ui.main_window.read_proc_mounts_signature", lambda: signature)
    monkeypatch.setattr("galeria.core.volumes.read_proc_mounts_signature", lambda: signature)
    window._check_mounts_changed()

    assert window._viewer._root is None
    assert window._known_mounts[mountpoint] == (device, ("12",))
    assert window._active_volume is disks[0].volumes[0]


def _open_editor(window):
    gallery = window._gallery
    gallery._activate_item(gallery._grid.item(0))
    gallery._activate_item(gallery._grid.item(0))
    window._viewer._active._edit_btn.click()
    editor = window._editor
    _wait_until(lambda: editor.isVisible() and editor._canvas.viewport().width() > 100)
    return editor


def test_text_preview_can_be_dragged_before_applying(gallery_window):
    window, _ = gallery_window
    editor = _open_editor(window)
    editor._mode.setCurrentIndex(editor._mode.findData("text"))
    QTest.qWait(20)
    canvas = editor._canvas
    QTest.mouseClick(canvas.viewport(), Qt.LeftButton, pos=canvas.mapFromScene(5, 5))
    editor._text_tool._size.setValue(12)
    editor._text_tool._angle.setValue(20)
    editor._hex.setText("#00FF55")
    editor._text_tool._content.setPlainText("Oi")
    preview = editor._text_preview
    assert preview is not None
    assert canvas.text_anchor == (5, 5)
    initial = editor._document.image.copy()
    assert not editor._document.can_undo

    first = canvas.mapFromScene(7, 7)
    last = canvas.mapFromScene(33, 18)
    QTest.mousePress(canvas.viewport(), Qt.LeftButton, pos=first)
    QTest.mouseMove(canvas.viewport(), last)
    QTest.mouseRelease(canvas.viewport(), Qt.LeftButton, pos=last)
    assert canvas.text_anchor == (31, 16)
    assert editor._document.image.tobytes() == initial.tobytes()

    expected = initial.copy()
    expected.alpha_composite(preview, dest=(31, 16))
    editor._text_tool._apply.click()
    assert editor._document.image.tobytes() == expected.tobytes()
    assert editor._text_preview is None
    editor._undo_edit()
    assert editor._document.image.tobytes() == initial.tobytes()
    editor._text_tool._content.setPlainText("Rascunho")
    editor._cancel_text()
    assert canvas.text_anchor is None
    assert editor._document.image.tobytes() == initial.tobytes()


@pytest.mark.parametrize(("tool", "color"), [
    ("brush", (0, 255, 85, 255)),
    ("eraser", (0, 0, 0, 0)),
])
def test_stroke_preview_starts_at_the_mouse_press(gallery_window, tool, color):
    window, _ = gallery_window
    editor = _open_editor(window)
    editor._mode.setCurrentIndex(editor._mode.findData(tool))
    editor._hex.setText("#00FF55")
    editor._size.setValue(3)
    QTest.qWait(20)
    canvas = editor._canvas
    first = canvas.mapFromScene(30, 14)
    last = canvas.mapFromScene(45, 19)
    QTest.mousePress(canvas.viewport(), Qt.LeftButton, pos=first)
    QTest.mouseMove(canvas.viewport(), last)
    path = canvas._overlay.path()
    assert (path.elementAt(0).x, path.elementAt(0).y) == (30, 14)
    assert (path.elementAt(1).x, path.elementAt(1).y) == (45, 19)
    QTest.mouseRelease(canvas.viewport(), Qt.LeftButton, pos=last)
    assert canvas._overlay is None
    assert editor._document.image.getpixel((0, 0)) == (255, 0, 0, 255)
    assert editor._document.image.getpixel((30, 14)) == color


@pytest.mark.parametrize("mode", ["pan", "brush", "text"])
def test_middle_button_drags_the_canvas_without_applying_an_edit(gallery_window, mode):
    window, _ = gallery_window
    editor = _open_editor(window)
    editor._mode.setCurrentIndex(editor._mode.findData(mode))
    QTest.qWait(20)
    canvas = editor._canvas
    canvas.scale(3, 3)
    bar = canvas.horizontalScrollBar()
    assert bar.maximum() > 200
    bar.setValue(bar.maximum() // 2)
    before = bar.value()
    point = canvas.viewport().rect().center()

    QTest.mousePress(canvas.viewport(), Qt.MiddleButton, pos=point)
    QTest.mouseMove(canvas.viewport(), point + QPoint(75, 0))
    QTest.mouseRelease(canvas.viewport(), Qt.MiddleButton, pos=point + QPoint(75, 0))

    assert bar.value() == before - 75
    assert canvas._pan_position is None
    assert not editor._document.can_undo
    assert editor._mode.currentData() == mode


def test_trash_buttons_move_and_permanently_remove_only_the_selected_item(
    gallery_window, tmp_path, monkeypatch
):
    window, _ = gallery_window
    gallery = window._gallery
    gallery._activate_item(gallery._grid.item(0))
    gallery._grid.item(0).setSelected(True)
    assert gallery._to_trash_btn.isVisible() and gallery._to_trash_btn.isEnabled()
    gallery._to_trash_btn.click()
    _wait_until(lambda: gallery._grid.count() == 1)
    assert not (tmp_path / "a.png").exists()

    gallery._grid.item(0).setSelected(True)
    gallery._to_trash_btn.click()
    assert not (tmp_path / "b.png").exists()
    gallery._trash_btn.click()
    assert gallery._shred_trash_btn.isVisible()
    assert not gallery._shred_trash_btn.isEnabled()

    items = list_trash(str(tmp_path))
    removed = next(entry for entry in items if entry.name == "a.png")
    row = next(i for i in range(gallery._grid.count())
               if gallery._grid.item(i).data(Qt.UserRole)[1].trash_id == removed.trash_id)
    gallery._grid.item(row).setSelected(True)
    window._cache.put(str(tmp_path), removed.trashed_path, b"cached")
    monkeypatch.setattr(QMessageBox, "warning", lambda *_args: QMessageBox.No)
    gallery._shred_trash_btn.click()
    assert Path(removed.trashed_path).exists()

    monkeypatch.setattr(QMessageBox, "warning", lambda *_args: QMessageBox.Yes)
    gallery._shred_trash_btn.click()
    assert [entry.name for entry in list_trash(str(tmp_path))] == ["b.png"]
    assert not Path(removed.trashed_path).exists()
    assert window._cache.get(str(tmp_path), removed.trashed_path) is None
    assert not gallery._restore_btn.isEnabled()


def test_editor_can_send_its_original_to_the_volume_trash(gallery_window, tmp_path, monkeypatch):
    window, _ = gallery_window
    editor = _open_editor(window)
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.No)
    editor._confirm_trash()
    assert (tmp_path / "a.png").exists()
    assert window._editor is editor

    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.Yes)
    editor._confirm_trash()
    assert window._editor is None
    assert window._viewer._root is None
    assert not (tmp_path / "a.png").exists()
    assert [entry.name for entry in list_trash(str(tmp_path))] == ["a.png"]

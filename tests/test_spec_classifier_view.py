"""Executable form of docs/specs/SPEC-003-classifier-view.md (CV-1)."""
import json
import time

import pytest
from PIL import Image
from PyQt6.QtCore import QStandardPaths, Qt
from PyQt6.QtTest import QTest

REQUIRES = ["CV-1", "CV-2", "CV-3", "CV-4", "CV-10", "CV-11", "CV-12", "CV-13"]


def _wait(qapp, cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.005)
    return False


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    import image_classifier.app as app_module

    QStandardPaths.setTestModeEnabled(True)
    config = tmp_path / "viewer_config.json"
    config.write_text(json.dumps({"last_seen_version": app_module.__version__}))
    monkeypatch.setattr(app_module, "get_config_file", lambda: str(config))
    photos = tmp_path / "photos"
    photos.mkdir()
    Image.new("RGB", (1600, 1000), (90, 120, 150)).save(photos / "a.jpg")
    win = app_module.PhotoViewer()
    win.resize(900, 650)
    win.show()
    win.load_directory(str(photos), start_at_first=True)
    viewer = win.image_viewer
    assert _wait(qapp, lambda: viewer._shown_load_id == viewer.current_load_id and viewer.full_resolution_ready
                 and viewer.full_loader is None and not viewer._full_request_timer.isActive())
    yield win
    win.image_viewer._cancel_pending_loads()
    win._cancel_preloads()
    win._marked_save_timer.stop()
    win.close()


@pytest.mark.parametrize("key", [Qt.Key.Key_0, Qt.Key.Key_Backspace])
def test_cv1_zero_or_backspace_fits_the_photo_again(window, qapp, key):
    """CV-1: after zooming in and panning, 0 / Backspace restores the fitted, centred view."""
    viewer = window.image_viewer
    fit_scale = viewer.transform().m11()
    viewer._manual_zoom(zoom_in=True)
    viewer._manual_zoom(zoom_in=True)
    viewer.horizontalScrollBar().setValue(viewer.horizontalScrollBar().value() + 40)
    qapp.processEvents()
    assert viewer.transform().m11() > fit_scale * 1.1
    QTest.keyClick(window, key)
    qapp.processEvents()
    assert viewer.auto_fit
    assert viewer.transform().m11() == pytest.approx(fit_scale, rel=1e-3)
    rect = viewer.pixmap_item.sceneBoundingRect()
    centre = viewer.mapToScene(viewer.viewport().rect().center())
    assert abs(centre.x() - rect.center().x()) <= 2 and abs(centre.y() - rect.center().y()) <= 2


def test_cv1_help_lists_both_keys():
    """CV-1: Help shows Backspace and 0 for the fit action, EN and ES."""
    from image_classifier.i18n.translations import translations

    assert translations["en"]["shortcut_doubleclick_key"].startswith("Backspace / 0")
    assert translations["es"]["shortcut_doubleclick_key"].startswith("Retroceso / 0")


@pytest.mark.parametrize("key,mods,grows", [
    (Qt.Key.Key_Plus, Qt.KeyboardModifier.NoModifier, True),
    (Qt.Key.Key_Equal, Qt.KeyboardModifier.ControlModifier, True),
    (Qt.Key.Key_Plus, Qt.KeyboardModifier.KeypadModifier, True),
    (Qt.Key.Key_Minus, Qt.KeyboardModifier.NoModifier, False),
    (Qt.Key.Key_Minus, Qt.KeyboardModifier.ControlModifier, False),
    (Qt.Key.Key_Minus, Qt.KeyboardModifier.KeypadModifier, False),
])
def test_cv2_plus_minus_zoom_like_up_down(window, qapp, key, mods, grows):
    """CV-2: + zooms in and - zooms out in the classifier (also Ctrl and numpad)."""
    viewer = window.image_viewer
    viewer._manual_zoom(zoom_in=True)  # start zoomed so '-' has room to go out
    qapp.processEvents()
    before = viewer.transform().m11()
    QTest.keyClick(window, key, mods)
    qapp.processEvents()
    after = viewer.transform().m11()
    assert (after > before * 1.01) if grows else (after < before * 0.99)


def test_cv2_ctrl_zero_fits_and_arrows_still_zoom(window, qapp):
    """CV-2: Ctrl+0 fits like 0; Up still zooms in."""
    viewer = window.image_viewer
    fit = viewer.transform().m11()
    QTest.keyClick(window, Qt.Key.Key_Up)
    qapp.processEvents()
    assert viewer.transform().m11() > fit * 1.01
    QTest.keyClick(window, Qt.Key.Key_0, Qt.KeyboardModifier.ControlModifier)
    qapp.processEvents()
    assert viewer.transform().m11() == pytest.approx(fit, rel=1e-3)


def _zoomed_in(window, qapp):
    viewer = window.image_viewer
    for _ in range(8):
        viewer._manual_zoom(zoom_in=True)
    qapp.processEvents()
    viewer.horizontalScrollBar().setValue(viewer.horizontalScrollBar().maximum() // 2)
    viewer.verticalScrollBar().setValue(viewer.verticalScrollBar().maximum() // 2)
    qapp.processEvents()
    return viewer


def _state(viewer):
    return viewer.horizontalScrollBar().value(), viewer.verticalScrollBar().value(), viewer.transform().m11()


@pytest.mark.parametrize("cached_full", [True, False])
@pytest.mark.parametrize("input_method", ["keyboard", "wheel"])
def test_cv4_navigation_does_not_compound_preview_zoom(window, qapp, monkeypatch, cached_full, input_method):
    """CV-4: repeated preview/full navigation preserves comparison zoom and pan."""
    from PyQt6.QtGui import QImage, QPixmap
    from image_classifier.imaging.loader import ImageLoaderRunnable, ImageFrame

    viewer = window.image_viewer
    full = QImage(3200, 2000, QImage.Format.Format_RGB32)
    full.fill(Qt.GlobalColor.gray)
    ImageLoaderRunnable.seed_preview("camera-regression.jpg", 1024, full)
    preview = ImageLoaderRunnable.get_cached_preview("camera-regression.jpg", 1024)
    viewer.onImageLoaded(QPixmap.fromImage(full), True, False, viewer.current_load_id)
    for _ in range(12):
        if input_method == "keyboard":
            viewer.zoom_in()
        else:
            from tests.test_spec_classifier_camera import _wheel
            _wheel(viewer)
    viewer.centerOn(1400, 900)
    expected = viewer.transform().m11()
    center = viewer.mapToScene(viewer.viewport().rect().center())
    monkeypatch.setattr(ImageLoaderRunnable, "get_cached_preview", classmethod(lambda cls, *args: preview))
    monkeypatch.setattr(ImageLoaderRunnable, "get_cached_image", classmethod(lambda cls, *args: full if cached_full else None))
    pending = []
    monkeypatch.setattr(ImageLoaderRunnable, "start", lambda worker, *args: pending.append(worker))
    for path in ["b.jpg", "a.jpg"] * 3:
        viewer.setImage(path, reset_zoom=False)
        if not cached_full:
            viewer.request_full_resolution()
            worker = pending.pop()
            worker.signals.fullReady.emit(ImageFrame(path, full, True))
            viewer.request_full_resolution()
        assert viewer.transform().m11() == pytest.approx(expected)
        actual = viewer.mapToScene(viewer.viewport().rect().center())
        assert abs(actual.x() - center.x()) <= 2
        assert abs(actual.y() - center.y()) <= 2
    viewer.setImage("b.jpg", reset_zoom=True)
    assert viewer.auto_fit
    assert viewer.transform().m11() * viewer.pixmap_item.sceneBoundingRect().width() <= viewer.viewport().width()


def test_cv3_ctrl_up_down_zoom_like_up_down(window, qapp):
    """CV-3: Ctrl+Up zooms in and Ctrl+Down zooms out, sent to the focused photo view."""
    viewer = _zoomed_in(window, qapp)
    target = qapp.focusWidget() or viewer
    before = viewer.transform().m11()
    QTest.keyClick(target, Qt.Key.Key_Up, Qt.KeyboardModifier.ControlModifier)
    qapp.processEvents()
    zoomed = viewer.transform().m11()
    assert zoomed > before * 1.01
    QTest.keyClick(target, Qt.Key.Key_Down, Qt.KeyboardModifier.ControlModifier)
    qapp.processEvents()
    assert viewer.transform().m11() < zoomed * 0.99


@pytest.mark.parametrize("key,mods,axis,sign", [
    (Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier, 1, 1),
    (Qt.Key.Key_Up, Qt.KeyboardModifier.ShiftModifier, 1, -1),
    (Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier, 0, 1),
    (Qt.Key.Key_Right, Qt.KeyboardModifier.ControlModifier, 0, 1),
    (Qt.Key.Key_Left, Qt.KeyboardModifier.ControlModifier, 0, -1),
])
def test_cv3_shift_arrows_and_ctrl_left_right_still_move(window, qapp, key, mods, axis, sign):
    """CV-3: Shift+arrows and Ctrl+Left/Right keep moving the zoomed photo without zooming."""
    viewer = _zoomed_in(window, qapp)
    target = qapp.focusWidget() or viewer
    before = _state(viewer)
    QTest.keyClick(target, key, mods)
    qapp.processEvents()
    after = _state(viewer)
    assert (after[axis] - before[axis]) * sign > 0
    assert after[2] == pytest.approx(before[2])


def test_cv3_help_shows_ctrl_up_down_as_zoom_not_move():
    """CV-3: Help lists Ctrl+Up/Down with the zoom keys and not as a move alternative, EN and ES."""
    from image_classifier.i18n.translations import translations

    for lang in ("en", "es"):
        t = translations[lang]
        assert "Ctrl+⬆️" in t["shortcut_zoom_in_key"] and "Ctrl+⬇️" in t["shortcut_zoom_out_key"]
        assert "Ctrl+⬆️" not in t["shortcut_pan_up_desc"] and "Ctrl+⬇️" not in t["shortcut_pan_down_desc"]


@pytest.mark.parametrize("key", [Qt.Key.Key_Right, Qt.Key.Key_Left, Qt.Key.Key_Down, Qt.Key.Key_Up])
def test_cv10_moving_never_leaves_the_photo(window, qapp, key):
    """CV-10: holding Shift+arrow stops when the window centre reaches the photo edge."""
    viewer = _zoomed_in(window, qapp)
    target = qapp.focusWidget() or viewer
    for _ in range(400):
        QTest.keyClick(target, key, Qt.KeyboardModifier.ShiftModifier)
    qapp.processEvents()
    centre = viewer.mapToScene(viewer.viewport().rect().center())
    photo = viewer.pixmap_item.sceneBoundingRect()
    assert photo.adjusted(-2, -2, 2, 2).contains(centre)


def test_cv11_starting_index_is_always_valid():
    """CV-11: a stale saved last_index never points outside the image list."""
    from types import SimpleNamespace
    from image_classifier.app import PhotoViewer

    f = PhotoViewer._starting_image_index
    for last, expected in ((99, 2), (-5, 0), (1, 1), ("x", 0)):
        stub = SimpleNamespace(image_files=["a", "b", "c"], last_index=last)
        assert f(stub) == expected


def test_cv12_show_image_survives_out_of_range_index(window):
    """CV-12: show_image limits a bad current_index instead of raising."""
    n = len(window.image_files)
    window.current_index = n + 50
    window.show_image()
    assert window.current_index == n - 1


def test_cv13_startup_failure_sets_config_aside_and_retries(qapp, tmp_path, monkeypatch):
    """CV-13: a failing first start moves the config to .bad and starts again."""
    import image_classifier.app as app_module

    config = tmp_path / "viewer_config.json"
    config.write_text("{}")
    monkeypatch.setattr(app_module, "get_config_file", lambda: str(config))
    calls = []

    def fake_viewer():
        calls.append(config.exists())
        if len(calls) == 1:
            raise IndexError("list index out of range")
        return "window"

    monkeypatch.setattr(app_module, "PhotoViewer", fake_viewer)
    assert app_module.create_viewer() == "window"
    assert calls == [True, False]
    assert (tmp_path / "viewer_config.json.bad").exists()

"""Modal viewing window and localized slideshow preferences."""
import ctypes
import math
import time
from dataclasses import replace
import os
from PyQt6.QtCore import QEvent, QSize, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QKeySequence, QPalette, QShortcut, QSurfaceFormat
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QDialog, QDialogButtonBox,
                            QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout, QLabel,
                            QPushButton, QSpinBox, QVBoxLayout, QWidget)
from image_classifier.i18n.translations import translations
from image_classifier.imaging.loader import preview_dimension_for
from image_classifier.ui.fullscreen_border import enable_border_in_fullscreen, handle_frame_message
from image_classifier.ui.icons import IconFactory
from .controller import SlideshowController
from .loading import SlideLoader
from .settings import SlideshowSettings
from .settings_dialog import SettingsDialog
from .surface import SlideSurface
from .vsync import VBlankPacer


def whole_pixel_inset(length, dpr, limit=8):
    """Logical pixels to leave uncovered so that ``length - inset`` is a whole number of device pixels (SG-1)."""
    for inset in range(min(limit, max(1, length))):
        device = (length - inset) * dpr
        if abs(device - round(device)) < 1e-6:
            return inset
    return 0


HIDE_CONTROLS_MS = 3000
FIRST_HIDE_CONTROLS_MS = 1500  # first hide after the slideshow starts (SPEC-002 SC-5)


WINDOWED_SIZE = (1280, 820)  # leaving fullscreen on a window that never had a normal size (SC-6)


class PlayerWindow(QDialog):
    settingsChanged = pyqtSignal(object)
    # photo on screen when the slideshow closes, with its unrotated frame, emitted while the window is
    # still visible so the classifier can switch before it disappears (SPEC-002 SX-1, SX-3)
    closedOnPhoto = pyqtSignal(str, object)

    def __init__(self, playlist, starting_image, settings, parent=None, *, language="en", raster=False):
        super().__init__(parent)
        self.language = language
        self.t = translations.get(language, translations["en"])
        self.setWindowTitle(self.t["slideshow_title"])
        self.setObjectName("slideshowPlayer")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setMinimumSize(480,320)
        self.resize(1000,700)
        # Start directly in the wanted state so the window never flashes at normal size first.
        if settings.fullscreen:
            self.setWindowState(Qt.WindowState.WindowFullScreen)
        elif settings.maximized:
            self.setWindowState(Qt.WindowState.WindowMaximized)
        self.setStyleSheet("""
            QDialog#slideshowPlayer { background: black; }
            QWidget#slideshowOverlay { background: transparent; }
            QFrame#slideshowBar { background: rgba(24, 27, 33, 230);
                border: 1px solid rgba(213, 224, 242, 38); border-radius: 18px; }
            QLabel#slideshowCaption { color: #d4dae4; font-size: 12px;
                background: rgba(14, 16, 20, 190); border-radius: 8px; padding: 5px 10px; }
            QPushButton { background: transparent; border: 1px solid transparent; border-radius: 10px; }
            QPushButton:hover { background: rgba(255, 255, 255, 22); }
            QPushButton:pressed { background: rgba(255, 255, 255, 36); }
            QPushButton:focus { border-color: #b9c9df; }
            QPushButton#slideshowPlay { background: #edf1f7; border-radius: 22px; }
            QPushButton#slideshowPlay:hover { background: white; }
            QPushButton#slideshowClose { background: rgba(24, 27, 33, 210); border-radius: 18px; }
        """)
        self._closing = False
        self._rotations = {}  # path -> degrees clockwise, this slideshow only (SPEC-002 SR-2)
        self._cursor_hidden = False
        self._fs_icon_state = None
        self._editing_settings = False
        self._fullscreen_change = False
        self._sleep_active = False
        self._last_presented = None
        self._frozen_progress = 0
        self._frozen_strength = settings.strength
        self._applied_mode = (settings.fullscreen, settings.maximized)
        self._notice = ""
        self._status = self.t["slideshow_loading"]
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor("black"))
        self.setPalette(palette)
        self.setAutoFillBackground(True)
        # SG-2: on Windows frames follow the compositor's refresh; the timers only stand in without it.
        # The GL swap must not also wait for vsync (measured: frames then reached DWM at its deadline),
        # so windows created while the slideshow is open get swap interval 0, restored on close.
        self.pacer = VBlankPacer(self)
        self._restore_format = None
        if self.pacer.available:
            fmt = QSurfaceFormat.defaultFormat()
            if fmt.swapInterval() != 0:
                self._restore_format = QSurfaceFormat(fmt)
                fmt.setSwapInterval(0)
                QSurfaceFormat.setDefaultFormat(fmt)
        self.surface = SlideSurface(self, raster=raster)
        # Never show the native window's white before the first frame: stay invisible until
        # the surface has painted (black or a photo), with a safety net if nothing paints.
        self.setWindowOpacity(0.0)
        self.surface.framePainted.connect(self._first_frame)
        QTimer.singleShot(700, self._first_frame)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.addWidget(self.surface)
        self.controls = QWidget(self)
        self.controls.setObjectName("slideshowOverlay")
        controls_layout = QVBoxLayout(self.controls)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        controls_layout.setSpacing(10)
        self.message = QLabel(self.t["slideshow_loading"])
        self.message.setObjectName("slideshowCaption")
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        controls_layout.addWidget(self.message, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.toast = QLabel(self)
        self.toast.setObjectName("slideshowCaption")
        self.toast.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.toast.setStyleSheet("font-size: 15px; padding: 8px 16px;")
        self.toast.hide()
        self.toast_timer = QTimer(self)
        self.toast_timer.setSingleShot(True)
        self.toast_timer.setInterval(1500)
        self.toast_timer.timeout.connect(self.toast.hide)
        self.control_bar = QFrame(self.controls)
        self.control_bar.setObjectName("slideshowBar")
        row = QHBoxLayout(self.control_bar)
        row.setContentsMargins(10, 8, 10, 8)
        row.setSpacing(4)
        controls_layout.addWidget(self.control_bar, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.buttons = {}
        for key, action in (("previous", self.previous), ("play", self.toggle_pause),
                            ("next", self.next), ("settings", self.open_settings),
                            ("fullscreen", self.toggle_fullscreen), ("close", self.close)):
            button = QPushButton(self if key == "close" else self.control_bar)
            button.setAccessibleName(self.t["slideshow_"+key])
            hint = {"previous": "←", "play": "␣", "next": "→", "fullscreen": "F11", "close": "Esc"}.get(key, "")
            button.setToolTip(self.t["slideshow_"+key] + ("  " + hint if hint else ""))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedSize(44, 44) if key == "play" else button.setFixedSize(36, 36)
            button.setIconSize(QSize(22, 22))
            icon = "play_dark" if key == "play" else key
            button.setIcon(IconFactory.get_icon("slideshow_" + icon, 48))
            button.clicked.connect(action)
            self.buttons[key] = button
            if key == "play":
                button.setObjectName("slideshowPlay")
            elif key == "settings":
                divider = QFrame(self.control_bar)
                divider.setFixedSize(1, 22)
                divider.setStyleSheet("background: rgba(213, 224, 242, 38); border: none;")
                row.addSpacing(8)
                row.addWidget(divider)
                row.addSpacing(8)
            if key == "close":
                button.setObjectName("slideshowClose")
            else:
                row.addWidget(button)
        self.control_bar.setFixedSize(self.control_bar.sizeHint())
        self.loader = SlideLoader(self)
        self.controller = SlideshowController(tuple(playlist), starting_image, settings, self.loader, parent=self)
        self.controller.presented.connect(self._present)
        self.controller.frameUpdated.connect(self._frame_updated)
        self.controller.stateChanged.connect(self._state_changed)
        self.controller.updated.connect(self._refresh)
        self.controller.skipped.connect(lambda p: self._show_notice(self.t["slideshow_skipped"].format(path=os.path.basename(p))))
        self.controller.error.connect(lambda code: self._show_notice(self.t["slideshow_"+code], persistent=True))
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self._timer_tick)
        self.pacer.tick.connect(self._on_vblank)
        self.decode_refresh_timer = QTimer(self)
        self.decode_refresh_timer.setSingleShot(True)
        self.decode_refresh_timer.setInterval(200)
        self.decode_refresh_timer.timeout.connect(self._refresh_decode)
        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.setInterval(HIDE_CONTROLS_MS)
        self.hide_timer.timeout.connect(self._hide_controls)
        self.notice_timer = QTimer(self)
        self.notice_timer.setSingleShot(True)
        self.notice_timer.setInterval(5000)
        self.notice_timer.timeout.connect(self._clear_notice)
        for key, callback in (("Space", self.toggle_pause), ("Left", lambda: self.previous(reveal=False)),
                              ("Right", lambda: self.next(reveal=False)),
                              ("Up", lambda: self.change_speed(longer=True)),
                              ("Down", lambda: self.change_speed(longer=False)),
                              ("F11", self.toggle_fullscreen), ("Escape", self.close),
                              ("R", self.rotate_current),
                              ("Backspace", self.reset_view), ("0", self.reset_view), ("Ctrl+0", self.reset_view)):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(callback)
        # Ctrl+arrows: smooth panning driven per frame (SPEC-002 SP-1)
        self._pan_held = set()
        self._pan_target = (0.0, 0.0)
        self._zoom_target = 1.0  # mouse wheel zoom (SPEC-002 SZ-1)
        self._zoom_held = {}  # key -> +1/-1 while a keyboard zoom key is held (SZ-9)
        self._view_ease = 0.07  # QUICK_EASE; the softer PAN_EASE / ZOOM_KEY_EASE for the keys (SP-1, SZ-9)
        self._drag = None  # (start pointer, start pan) while dragging the photo (SM-1)
        self._pan_last = 0.0
        self._pan_lag = 0.0  # real time not yet animated, in seconds (SP-6)
        self.pan_timer = QTimer(self)
        self.pan_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.pan_timer.setInterval(16)
        self.pan_timer.timeout.connect(self._request_view_frame)
        self.surface.before_paint = self._advance_view  # positions computed per painted frame (SP-6)
        self.surface.fallbackActivated.connect(self._install_tracking)
        self._install_tracking()
        QApplication.instance().aboutToQuit.connect(self._shutdown)
        # Fullscreen keeps a 1px border so Windows never blacks out the screen (SPEC-001 FS-7)
        enable_border_in_fullscreen(self)
        QTimer.singleShot(0, self._start)

    def _first_frame(self):
        if self._closing or self.windowOpacity() >= 1.0:
            return
        QTimer.singleShot(0, lambda: None if self._closing else self.setWindowOpacity(1.0))

    def _install_tracking(self):
        for widget in (self, *self.findChildren(QWidget)):
            widget.setMouseTracking(True)
            widget.installEventFilter(self)

    def _start(self):
        if self._closing:
            return
        self._apply_mode(self.controller.settings)
        self._update_decode_size()
        self.controller.start()
        self.setFocus()
        self.timer.start()
        self.pacer.start()
        self.reveal_controls()
        self.hide_timer.setInterval(FIRST_HIDE_CONTROLS_MS)  # quicker the first time (SC-5)
        self.hide_timer.start()

    def _update_decode_size(self):
        dimension = preview_dimension_for(self.width()*2, self.height()*2, self.devicePixelRatioF())
        if self.loader.dimension != dimension:
            self.loader.dimension = dimension
            if hasattr(self, "decode_refresh_timer"):
                self.decode_refresh_timer.start()

    def _refresh_decode(self):
        if self._closing or self.controller.entry is None:
            return
        if self.controller._waiting:
            self.decode_refresh_timer.start()
        else:
            self.controller.refresh_image()

    def _present(self, entry, frame):
        self._last_presented = entry
        self._pan_target = (0.0, 0.0)  # every presentation starts framed by its motion (SP-3, SZ-3, SM-3)
        if self._drag is not None:
            self._drag = (self._drag[0], (0.0, 0.0))
        self._zoom_target = 1.0
        self.surface.reset_pan()
        self.surface.present(entry, frame, self._rotations.get(entry.path, 0))
        self._message(os.path.basename(entry.path))

    def _frame_updated(self, frame):
        # Full-resolution frame for the current photo: keep its temporary rotation (SR-3)
        entry = self.controller.entry
        if entry is not None:
            self.surface.present(entry, frame, self._rotations.get(entry.path, 0))

    def rotate_current(self):
        """R: turn the photo on screen 90° to the right, for this slideshow only (SPEC-002 SR-1/SR-2).

        Uses the photo the surface is showing, not ``controller.entry``: the controller moves on
        before the next photo has loaded, and R in that gap must turn what the user sees."""
        entry = self.surface.entry
        if entry is None or self._closing:
            return
        angle = (self._rotations.get(entry.path, 0) + 90) % 360
        if angle:
            self._rotations[entry.path] = angle
        else:
            self._rotations.pop(entry.path, None)
        self.surface.set_rotation(angle)

    # Smooth panning (SPEC-002 SP-1): the target moves (tap nudge, or continuously while held) and the
    # photo eases toward it every frame, so taps and holds both glide instead of jumping.
    PAN_TAP = 0.05    # fraction of the window a tap moves the target
    PAN_SPEED = 0.4   # fraction of the window per second while held
    PAN_EASE = 0.16   # seconds: how closely the photo follows the target for the keys (soft glide)
    QUICK_EASE = 0.07  # seconds: wheel zoom, drag catch-up and Backspace reset stay responsive
    _PAN_KEYS = {Qt.Key.Key_Left: (1, 0), Qt.Key.Key_Right: (-1, 0), Qt.Key.Key_Up: (0, 1), Qt.Key.Key_Down: (0, -1)}

    ZOOM_STEP = 1.25  # per wheel notch (SZ-1)
    ZOOM_MAX = 5.0
    ZOOM_MIN = 0.5  # below the normal framing: the photo smaller, centred, black around it (SZ-8)
    ZOOM_KEY_STEP = 1.1        # per keyboard tap (SZ-9)
    ZOOM_KEY_SPEED = 1.8       # zoom factor per second while a zoom key is held (SZ-9)
    ZOOM_KEY_EASE = 0.16       # seconds: the softer glide for keyboard zoom (SZ-9)

    def _clamp_pan(self, x, y, zoom=None):
        zoom = self._zoom_target if zoom is None else zoom
        limit_x, limit_y = self.surface.width() * zoom / 2, self.surface.height() * zoom / 2  # grows with zoom (SZ-4)
        return max(-limit_x, min(limit_x, x)), max(-limit_y, min(limit_y, y))

    def _start_view_animation(self):
        if not self.pan_timer.isActive():
            self._pan_last = time.monotonic()
            self._pan_lag = 0.0
            self.pan_timer.start()

    def _handle_wheel(self, event):
        """Mouse wheel (or Ctrl+wheel): smooth zoom around the pointer (SZ-1, SZ-2)."""
        if self._closing or self.surface.entry is None:
            return True
        notches = event.angleDelta().y() / 120
        if not notches:
            return True
        z0 = self._zoom_target
        z1 = max(self.ZOOM_MIN, min(self.ZOOM_MAX, z0 * self.ZOOM_STEP ** notches))
        if z1 == z0:
            return True
        point = self.surface.mapFromGlobal(event.globalPosition().toPoint())
        self._view_ease = self.QUICK_EASE
        self._zoom_to(z1, point.x() - self.surface.width() / 2, point.y() - self.surface.height() / 2)
        return True

    def _zoom_to(self, z1, mx=0.0, my=0.0):
        """Animate to zoom ``z1`` keeping the photo point at offset (mx, my) from the centre in place."""
        z0 = self._zoom_target
        px, py = self._pan_target
        ratio = z1 / z0
        # keep the photo point under the anchor where it is: p1 = m - (m - p0) * z1 / z0
        self._zoom_target = z1
        self._pan_target = self._clamp_pan(mx - (mx - px) * ratio, my - (my - py) * ratio, z1)
        self._start_view_animation()

    _ZOOM_KEYS = {Qt.Key.Key_Plus: 1, Qt.Key.Key_Equal: 1, Qt.Key.Key_Minus: -1, Qt.Key.Key_Underscore: -1}

    def _handle_zoom_key(self, event, pressed=True):
        """+ / - (also Ctrl, numpad): zoom toward the screen centre (SZ-6, SZ-9). True when consumed."""
        direction = self._ZOOM_KEYS.get(event.key())
        if direction is None:
            return False
        if not pressed or event.isAutoRepeat():
            return self._zoom_key_hold(event, direction, pressed)
        allowed = (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
                   | Qt.KeyboardModifier.KeypadModifier)
        if event.modifiers() & ~allowed:
            return False
        return self._zoom_key_hold(event, direction, True)

    def _zoom_key_hold(self, event, direction, pressed):
        """Keyboard zoom key press / release (SZ-9): a tap glides x1.1, holding zooms every frame;
        auto-repeat is ignored. A release (or repeat) of a held key is consumed whatever the modifiers,
        so letting go of Ctrl first neither changes the speed nor keeps zooming."""
        key = event.key()
        if not pressed:
            return self._zoom_held.pop(key, None) is not None
        if event.isAutoRepeat():
            return True
        if self._closing or self.surface.entry is None:
            return True
        self._zoom_held[key] = direction
        self._zoom_step(direction)
        return True

    def _zoom_step(self, direction):
        """One keyboard zoom tap toward the screen centre, with the soft glide (SZ-6, SZ-7, SZ-9)."""
        self._view_ease = self.ZOOM_KEY_EASE
        z1 = max(self.ZOOM_MIN, min(self.ZOOM_MAX, self._zoom_target * self.ZOOM_KEY_STEP ** direction))
        if z1 != self._zoom_target:
            self._zoom_to(z1)

    def _handle_pan_key(self, event, pressed):
        """True when the key event belongs to Shift/Ctrl+arrow panning or Ctrl+Up/Down zoom (consumed)."""
        direction = self._PAN_KEYS.get(event.key())
        if direction is None:
            return False
        modifiers = event.modifiers()
        if direction[0] == 0 and (event.key() in self._zoom_held
                                  or (pressed and modifiers & Qt.KeyboardModifier.ControlModifier)):
            # Ctrl+Up / Ctrl+Down zoom in / out; holding zooms continuously (SZ-7, SZ-9)
            return self._zoom_key_hold(event, direction[1], pressed)
        if direction[0] == 0 and not pressed and modifiers & Qt.KeyboardModifier.ControlModifier:
            return True  # release of a Ctrl+Up/Down that started while closing or without a photo
        pan_modifiers = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier  # SP-5
        if pressed and not event.modifiers() & pan_modifiers:
            return False
        if not pressed and direction not in self._pan_held:
            return False
        if event.isAutoRepeat() or self._closing or self.surface.entry is None:
            return True
        if pressed:
            self._view_ease = self.PAN_EASE
            self._pan_held.add(direction)
            w, h = self.surface.width(), self.surface.height()
            self._pan_target = self._clamp_pan(self._pan_target[0] + direction[0] * w * self.PAN_TAP,
                                               self._pan_target[1] + direction[1] * h * self.PAN_TAP)
            self._start_view_animation()
        else:
            self._pan_held.discard(direction)
        return True

    def _frame_period(self):
        """Seconds per screen refresh for the screen the window is on (SP-6); 60 Hz if unknown."""
        screen = self.screen()
        rate = screen.refreshRate() if screen is not None else 0
        return 1.0 / rate if 20 <= rate <= 500 else 1.0 / 60

    def _request_view_frame(self):
        """Pan timer: only asks for the next frame; the paint advances the glide (SP-6). With the
        compositor pacer running the refresh tick asks instead, so frames stay on the beat (SG-2)."""
        if not self.pacer.running:
            self.surface.canvas.update()

    def _timer_tick(self):
        if not self.pacer.running:
            self.controller.tick()

    def _on_vblank(self):
        """One screen refresh (SG-2): advance the motion clock and the view glide, then paint once."""
        if self._closing:
            return
        if self.timer.isActive():
            self.controller.tick()
        if self.timer.isActive() and self.controller.playing or self.pan_timer.isActive():
            # Paint now, early in the refresh: a deferred update() was measured landing ~15.6 ms
            # later, right at the next composition, where frames sometimes missed it.
            self.surface.canvas.repaint()

    def _advance_view(self):
        if self.pan_timer.isActive():
            self._pan_tick()

    def _pan_tick(self):
        now = time.monotonic()
        # SP-6: advance in whole screen refreshes. Paint times wobble by a few ms around the refresh,
        # but the screen shows frames at a fixed rate, so raw intervals made uneven steps (measured).
        period = self._frame_period()
        self._pan_lag = min(3 * period, self._pan_lag + max(0.0, now - self._pan_last))
        self._pan_last = now
        dt = round(self._pan_lag / period) * period
        self._pan_lag -= dt
        w, h = self.surface.width(), self.surface.height()
        vx = sum(d[0] for d in self._pan_held) * w * self.PAN_SPEED
        vy = sum(d[1] for d in self._pan_held) * h * self.PAN_SPEED
        zoom_dir = sum(self._zoom_held.values())
        if zoom_dir:  # held zoom key: the target grows every frame, anchored at the centre (SZ-9)
            z0 = self._zoom_target
            z1 = max(self.ZOOM_MIN, min(self.ZOOM_MAX, z0 * self.ZOOM_KEY_SPEED ** (zoom_dir * dt)))
            self._zoom_target = z1
            self._pan_target = (self._pan_target[0] * z1 / z0, self._pan_target[1] * z1 / z0)
        tx, ty = self._clamp_pan(self._pan_target[0] + vx * dt, self._pan_target[1] + vy * dt)
        self._pan_target = (tx, ty)
        follow = 1 - math.exp(-dt / self._view_ease) if dt else 0
        cx, cy = self.surface.pan
        cx += (tx - cx) * follow
        cy += (ty - cy) * follow
        zt, zc = self._zoom_target, self.surface.zoom
        zc = math.exp(math.log(zc) + (math.log(zt) - math.log(zc)) * follow)  # eased in log space: even feel
        if not self._pan_held and not self._zoom_held and abs(tx - cx) < 0.5 and abs(ty - cy) < 0.5 and abs(zt - zc) < 0.002:
            self.surface.set_zoom(zt)
            self.surface.set_pan((tx, ty))
            self.pan_timer.stop()
            return
        self.surface.set_zoom(zc)
        self.surface.set_pan((cx, cy))

    def reset_view(self):
        """Backspace / 0: glide back to the motion's own framing, zoom 1x and no pan (SPEC-002 SV-4)."""
        if self._closing or self.surface.entry is None:
            return
        self._pan_held.clear()
        self._zoom_held.clear()
        self._end_drag()
        self._view_ease = self.QUICK_EASE
        self._pan_target = (0.0, 0.0)
        self._zoom_target = 1.0
        self._start_view_animation()

    def _stop_pan_keys(self):
        self._pan_held.clear()
        self._zoom_held.clear()
        self._end_drag()

    def _handle_drag(self, obj, event):
        """Left-drag on the photo moves it 1:1 with the pointer (SM-1). Returns True when consumed."""
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton \
                and obj in (self.surface, self.surface.canvas) and self.surface.entry is not None and not self._closing:
            self._drag = (event.globalPosition(), self._pan_target)
            return False  # a click without movement does nothing else (SM-2)
        if self._drag is None:
            return False
        if kind == QEvent.Type.MouseMove:
            if not event.buttons() & Qt.MouseButton.LeftButton:
                self._end_drag()
                return False
            start, (px, py) = self._drag
            delta = event.globalPosition() - start
            if abs(delta.x()) + abs(delta.y()) >= 2:
                self.surface.canvas.setCursor(Qt.CursorShape.ClosedHandCursor)
            target = self._clamp_pan(px + delta.x(), py + delta.y())
            self._pan_target = target
            self._view_ease = self.QUICK_EASE  # the photo stays close under the pointer
            if not self.pan_timer.isActive():
                self.surface.set_pan(target)  # direct: the photo stays under the pointer
            return False
        if kind == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            self._end_drag()
        return False

    def _end_drag(self):
        if self._drag is not None:
            self._drag = None
            self.surface.canvas.setCursor(Qt.CursorShape.BlankCursor if self._cursor_hidden else Qt.CursorShape.ArrowCursor)

    def _message(self, text):
        self._status = text
        width = min(480, max(200, self.width()-40))
        caption = self._notice+"\n"+text if self._notice else self.message.fontMetrics().elidedText(text, Qt.TextElideMode.ElideMiddle, width-24)
        self.message.setText(caption)
        self.message.setToolTip(text)
        self._position_controls()

    def _show_notice(self, text, *, persistent=False):
        self._notice = text
        self._message(self._status)
        self.reveal_controls()
        self.notice_timer.stop()
        if not persistent:
            self.notice_timer.start()

    def _clear_notice(self):
        self._notice = ""
        self._message(self._status)

    def _refresh(self):
        fade = self.controller.playing  # a paused or finished slide is never drawn faded out (SE-1)
        if self.controller._waiting:
            self.surface.refresh(self._frozen_progress, self._frozen_strength, fade)
        else:
            self._frozen_progress = self.controller.progress
            self._frozen_strength = self.controller.active_settings.strength
            self.surface.refresh(self._frozen_progress, self._frozen_strength, fade)

    def _state_changed(self, state):
        label = self.t["slideshow_pause" if self.controller.playing else "slideshow_play"]
        self.buttons["play"].setAccessibleName(label)
        self.buttons["play"].setToolTip(label + "  ␣")
        self.buttons["play"].setIcon(IconFactory.get_icon("slideshow_pause_dark" if self.controller.playing else "slideshow_play_dark", 48))
        self._prevent_sleep(self.controller.playing)
        if state == "loading":
            self._message(self.t["slideshow_loading"])
        if state in ("paused", "stopped"):
            self.reveal_controls()

    def _prevent_sleep(self, active):
        if os.name == "nt" and active != self._sleep_active:
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000003 if active else 0x80000000)
        self._sleep_active = active

    def toggle_pause(self):
        self.reveal_controls()
        self.controller.pause() if self.controller.playing else self.controller.resume()

    def next(self, reveal=True):
        if reveal:
            self.reveal_controls()
        self.controller.next()

    def previous(self, reveal=True):
        if reveal:
            self.reveal_controls()
        self.controller.previous()

    def change_speed(self, longer):
        """Up = more seconds per photo (slower), Down = fewer (faster); ~20% per press, at least 1 s."""
        current = self.controller.active_settings.duration
        step = max(1, round(current * 0.2))
        duration = self.controller.set_duration(current + step if longer else current - step)
        self.settingsChanged.emit(self.controller.settings)
        seconds = f"{duration:g}"
        self.toast.setText(self.t["slideshow_speed_notice"].format(seconds=seconds))
        self.toast.adjustSize()
        self.toast.move((self.width() - self.toast.width()) // 2, 24)
        self.toast.show()
        self.toast.raise_()
        self.toast_timer.start()

    def open_settings(self):
        was_playing = self.controller.playing
        self._editing_settings = True
        self.controller.pause()
        # Show where the window really is now (F11, double-click or the button may have changed it).
        fullscreen = self.isFullScreen()
        current = replace(self.controller.settings, fullscreen=fullscreen,
                          maximized=self.isMaximized() and not fullscreen)
        dialog = SettingsDialog(current, self.language, self, playback=True)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.controller.set_settings(dialog.settings())
            self._apply_mode(self.controller.settings)
            self.settingsChanged.emit(self.controller.settings)
        self._editing_settings = False
        if was_playing:
            self.controller.resume()

    def _apply_mode(self, settings):
        self._applied_mode = (settings.fullscreen, settings.maximized)
        wanted = (Qt.WindowState.WindowFullScreen if settings.fullscreen
                  else Qt.WindowState.WindowMaximized if settings.maximized
                  else Qt.WindowState.WindowNoState)
        current = self.windowState() & (Qt.WindowState.WindowFullScreen | Qt.WindowState.WindowMaximized)
        if current == wanted:
            self._update_fullscreen_control()
            return
        self._fullscreen_change = True
        self.setUpdatesEnabled(False)  # no half-resized frames while the window changes state
        try:
            if current & Qt.WindowState.WindowFullScreen and wanted == Qt.WindowState.WindowMaximized:
                self.showNormal()  # Qt drops a direct fullscreen -> maximized change
            self.setWindowState((self.windowState() & ~(Qt.WindowState.WindowFullScreen | Qt.WindowState.WindowMaximized)) | wanted)
            self.show()
            if wanted == Qt.WindowState.WindowNoState:
                self._fit_windowed_geometry()
        finally:
            self.setUpdatesEnabled(True)
            self._fullscreen_change = False
        self._update_decode_size()
        self._update_fullscreen_control()

    def _fit_windowed_geometry(self):
        """A window opened fullscreen has no normal size of its own: Qt restores it as big as the
        screen, so leaving fullscreen looked like nothing happened (SPEC-002 SC-6)."""
        screen = self.screen()
        if screen is None:
            return
        area = screen.availableGeometry()
        if self.width() < area.width() * 0.9 or self.height() < area.height() * 0.9:
            return
        width = min(WINDOWED_SIZE[0], int(area.width() * 0.8))
        height = min(WINDOWED_SIZE[1], int(area.height() * 0.8))
        self.setGeometry(area.x() + (area.width() - width) // 2, area.y() + (area.height() - height) // 2, width, height)

    def toggle_fullscreen(self):
        self._fullscreen_change = True
        if self.isFullScreen():
            self.showNormal()
            self._fit_windowed_geometry()
        else:
            self.showFullScreen()
        self._fullscreen_change = False
        self._update_decode_size()
        self._update_fullscreen_control()

    def _set_idle_cursor(self, hidden):
        self._cursor_hidden = hidden
        shape = Qt.CursorShape.BlankCursor if hidden else Qt.CursorShape.ArrowCursor
        for widget in (self, self.surface, self.surface.canvas):
            widget.setCursor(shape)

    def _update_fullscreen_control(self):
        # Only touch widgets whose state really changed: setIcon/raise_ repaint even when nothing differs.
        fullscreen = self.isFullScreen()
        if self._fs_icon_state != fullscreen:
            self._fs_icon_state = fullscreen
            icon = "slideshow_restore" if fullscreen else "slideshow_fullscreen"
            self.buttons["fullscreen"].setIcon(IconFactory.get_icon(icon, 48))
        close_visible = fullscreen and not self.controls.isHidden()
        if self.buttons["close"].isVisible() != close_visible:
            self.buttons["close"].setVisible(close_visible)
            if close_visible:
                self.buttons["close"].raise_()

    def _position_controls(self):
        width = min(480, max(200, self.width()-40))
        self.controls.setFixedWidth(width)
        self.message.setMaximumWidth(width)
        height = self.controls.layout().totalHeightForWidth(width)
        if height < 0:
            height = self.controls.sizeHint().height()
        self.controls.setGeometry((self.width()-width)//2, max(12, self.height()-height-24), width, height)
        self.buttons["close"].move(self.width()-56, 20)

    def reveal_controls(self):
        if self._closing:
            return
        if not self.controls.isHidden() and not self._cursor_hidden:
            # Already on screen (this runs on every mouse move): only keep it alive.
            self.hide_timer.start()
            return
        self._set_idle_cursor(False)
        self.controls.show()
        self.controls.raise_()
        self._position_controls()
        self._update_fullscreen_control()
        self.buttons["close"].raise_()
        self.hide_timer.start()

    def _hide_controls(self):
        self.hide_timer.setInterval(HIDE_CONTROLS_MS)
        focus = QApplication.focusWidget()
        focused = focus and (focus is self.controls or self.controls.isAncestorOf(focus) or focus is self.buttons["close"])
        if self.controller.playing and not focused:
            self.controls.hide()
            self.buttons["close"].hide()
            if self.isFullScreen() or self.isMaximized():
                self._set_idle_cursor(True)
        else:
            self.hide_timer.start()

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            if self._handle_pan_key(event, event.type() == QEvent.Type.KeyPress):
                return True
            if self._handle_zoom_key(event, event.type() == QEvent.Type.KeyPress):
                return True
        elif event.type() == QEvent.Type.Wheel:
            return self._handle_wheel(event)
        elif event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease):
            self._handle_drag(obj, event)
        elif event.type() in (QEvent.Type.WindowDeactivate, QEvent.Type.FocusOut) and obj is self:
            self._stop_pan_keys()  # a key released while another window had focus must not keep panning
        if event.type() in (QEvent.Type.MouseMove, QEvent.Type.FocusIn):
            self.reveal_controls()
        elif event.type() == QEvent.Type.MouseButtonDblClick and obj in (self.surface, self.surface.canvas):
            self.toggle_fullscreen()
            return True
        return super().eventFilter(obj, event)

    def nativeEvent(self, event_type, message):
        # Fullscreen frame painted black instead of Windows grey (SPEC-001 FS-8)
        handled = handle_frame_message(self, message, "#000000")
        if handled is not None:
            return handled
        return False, 0

    def changeEvent(self, event):
        super().changeEvent(event)
        if hasattr(self, "controller") and not self._closing and not self._editing_settings and not self._fullscreen_change:
            if event.type() == QEvent.Type.ActivationChange and not self.isActiveWindow():
                self.controller.pause()
            elif event.type() == QEvent.Type.WindowStateChange and self.isMinimized():
                self.controller.pause()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_surface_to_pixels()
        if hasattr(self, "buttons") and "close" in self.buttons:
            self._position_controls()
        if hasattr(self, "loader"):
            self._update_decode_size()

    def event(self, event):
        result = super().event(event)
        if event.type() == getattr(QEvent.Type, "DevicePixelRatioChange", None):
            self._fit_surface_to_pixels()
            if hasattr(self, "loader"):
                self._update_decode_size()
        return result

    def _fit_surface_to_pixels(self):
        """SPEC-002 SG-1: never let the GL surface end half-way through a device pixel.

        With the FS-7 border at 150% the window is e.g. 2559 logical = 3838.5 device px wide; the
        last screen column then kept a stale earlier frame (measured). Leaving the last logical
        pixel to the black window background makes the surface end on a whole pixel."""
        layout = self.layout()
        if layout is None:
            return
        dpr = self.devicePixelRatioF()
        right, bottom = whole_pixel_inset(self.width(), dpr), whole_pixel_inset(self.height(), dpr)
        margins = layout.contentsMargins()
        if (margins.right(), margins.bottom()) != (right, bottom):
            layout.setContentsMargins(0, 0, right, bottom)

    def done(self, result):
        self._shutdown()
        super().done(result)

    def closeEvent(self, event):
        self._shutdown()
        super().closeEvent(event)

    def _shutdown(self):
        if self._closing:
            return
        self._closing = True
        shown = self.surface.entry
        if shown is not None:
            source = self.surface._source
            self.closedOnPhoto.emit(shown.path, source.toImage() if source is not None else None)
        self.timer.stop()
        self.pacer.stop()
        if self._restore_format is not None:
            QSurfaceFormat.setDefaultFormat(self._restore_format)
            self._restore_format = None
        self.hide_timer.stop()
        self.decode_refresh_timer.stop()
        self.notice_timer.stop()
        self.toast_timer.stop()
        self.pan_timer.stop()
        self.controller.close()
        self.surface.release()
        self._prevent_sleep(False)

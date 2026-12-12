"""The corner widget (design section 8)."""
from __future__ import annotations

import random
import time
from typing import Callable, Optional

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QActionGroup, QColor, QFont, QFontDatabase, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect, QHBoxLayout, QMenu, QMessageBox, QSlider, QToolButton,
    QWidget, QWidgetAction,
)

from . import sim
from .audio import GUITAR_TRACKS, AudioEngine
from .config import Config
from .credits import CREDITS
from .render import render

CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right")
SNAP_DIST = 48
FPS_MS = 83  # 12 fps (SOW allows 12-18; lowest keeps CPU under 3 %)
HIDDEN_MS = 250
TYPE_MS = 26
BUBBLE_S = 3.0
TEXT_H = 16
SCENE_W, SCENE_H = 160, 90
COMPACT_W, COMPACT_H = 80, 60
HOVER_OPACITY = 0.85
HOVER_FADE_S = 0.15
FIRE_SOUNDS = ("beach", "night", "off")

BG = QColor("#0f0c22")
BORDER = QColor("#4a3a66")
TEXT = QColor("#f3e9dc")
EMBER = QColor("#ff7a2a")


def corner_pos(avail: QRect, size: QSize, corner: str, margin: int) -> QPoint:
    left = avail.left() + margin
    right = avail.left() + avail.width() - size.width() - margin
    top = avail.top() + margin
    bottom = avail.top() + avail.height() - size.height() - margin
    x = left if corner.endswith("left") else right
    y = top if corner.startswith("top") else bottom
    return QPoint(x, y)


def nearest_corner(avail: QRect, frame: QRect, margin: int, dist: int = SNAP_DIST) -> Optional[str]:
    best, best_d = None, None
    for c in CORNERS:
        p = corner_pos(avail, frame.size(), c, margin)
        d = max(abs(p.x() - frame.x()), abs(p.y() - frame.y()))
        if d <= dist and (best_d is None or d < best_d):
            best, best_d = c, d
    return best


def widget_size(scale: int, compact: bool) -> QSize:
    if compact:
        return QSize(COMPACT_W * scale, COMPACT_H * scale)
    return QSize(SCENE_W * scale, (SCENE_H + TEXT_H) * scale)


def screen_key(screen) -> str:
    """Config id of a screen: its name, plus ``@x,y`` when another screen shares the name."""
    from PySide6.QtGui import QGuiApplication
    name = screen.name()
    if sum(1 for s in QGuiApplication.screens() if s.name() == name) > 1:
        tl = screen.geometry().topLeft()
        return f"{name}@{tl.x()},{tl.y()}"
    return name


def find_screen(key: str):
    """Screen for a stored key (see ``screen_key``); falls back to a plain name match."""
    from PySide6.QtGui import QGuiApplication
    if not key:
        return None
    screens = QGuiApplication.screens()
    for s in screens:
        if screen_key(s) == key:
            return s
    base = key.rsplit("@", 1)[0] if "@" in key else key
    for s in screens:
        if s.name() == key or s.name() == base:
            return s
    return None


class CampfireWidget(QWidget):
    config_changed = Signal()
    quit_requested = Signal()

    def __init__(self, cfg: Config, audio: AudioEngine, state: sim.SimState, tuning: sim.Tuning,
                 idle_seconds: Callable[[], float], rng: Optional[random.Random] = None):
        super().__init__()
        self.cfg = cfg
        self.audio = audio
        self.state = state
        self.tuning = tuning
        self.idle_seconds = idle_seconds
        self.rng = rng or random.Random()
        self._render_rng = random.Random()
        self._t_ms = 0.0
        self._last_wall = time.monotonic()
        self._msg = ""
        self._msg_ms = 0.0
        self._hover = False
        self._opacity = 0.0
        self._drag: Optional[QPoint] = None
        self._about: Optional[QMessageBox] = None
        self.last_frame: Optional[QImage] = None
        self.render_count = 0

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.setWindowTitle("campfire")
        self._font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        self._apply_flags()
        self._build_strip()
        self._apply_size()
        self.place()

        self.timer = QTimer(self)
        self.timer.setInterval(FPS_MS)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.audio.start(cfg)

    # -- window flags / geometry -------------------------------------------

    def _apply_flags(self) -> None:
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self.cfg.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        if self.cfg.click_through:
            flags |= Qt.WindowType.WindowTransparentForInput
        was_visible = self.isVisible()
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, bool(self.cfg.click_through))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        # macOS hides Qt.Tool windows whenever the app is not active, so the
        # widget vanished as soon as the user clicked any other app.
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow, True)
        if was_visible:
            self.show()

    def _scene_size(self) -> QSize:
        s = self.cfg.scale
        if self.cfg.compact:
            return QSize(COMPACT_W * s, COMPACT_H * s)
        return QSize(SCENE_W * s, SCENE_H * s)

    def _apply_size(self) -> None:
        self.setFixedSize(widget_size(self.cfg.scale, self.cfg.compact))
        self._layout_strip()

    def _screen_geometry(self) -> QRect:
        from PySide6.QtGui import QGuiApplication
        screen = find_screen(self.cfg.screen)
        screen = screen or QGuiApplication.primaryScreen()
        return screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)

    def place(self) -> None:
        avail = self._screen_geometry()
        size = self.size()
        if self.cfg.corner in CORNERS:
            pos = corner_pos(avail, size, self.cfg.corner, self.cfg.margin)
        else:
            x = min(max(self.cfg.pos_x, avail.left()), avail.right() - size.width() + 1)
            y = min(max(self.cfg.pos_y, avail.top()), avail.bottom() - size.height() + 1)
            pos = QPoint(x, y)
        self.move(pos)

    def _changed(self) -> None:
        self.config_changed.emit()

    # -- hover strip --------------------------------------------------------

    def _build_strip(self) -> None:
        self.strip = QWidget(self)
        self.strip.setAutoFillBackground(False)
        lay = QHBoxLayout(self.strip)
        lay.setContentsMargins(1, 1, 1, 1)
        lay.setSpacing(1)

        def mk(text: str, tip: str, fn) -> QToolButton:
            b = QToolButton(self.strip)
            b.setText(text)
            b.setToolTip(tip)
            b.setAutoRaise(False)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _=False: fn())
            lay.addWidget(b)
            return b

        self.btn_log = mk("Log", "Toss a log on", self.add_log)
        self.btn_poke = mk("Poke", "Poke the fire", self.poke)
        self.btn_fox = mk("Fox", "Invite the fox", self.fox)
        self.btn_guitar = mk("Guitar", "Change guitar", self.change_guitar)
        self.btn_mute = mk("Mute", "Mute", self.toggle_mute)
        self.strip_effect = QGraphicsOpacityEffect(self.strip)
        self.strip_effect.setOpacity(0.0)
        self.strip.setGraphicsEffect(self.strip_effect)
        self.strip.hide()
        self._style_strip()
        self._refresh_strip()

    def _style_strip(self) -> None:
        px = max(4, 5 * self.cfg.scale)
        self.strip.setStyleSheet(
            "QWidget{background:#0f0c22;}"
            "QToolButton{background:#241a3d;color:#f3e9dc;border:1px solid #4a3a66;"
            "font-size:%dpx;padding:0px 2px;}"
            "QToolButton:hover{background:#4a3a66;}"
            "QToolButton:disabled{color:#7d74b0;}" % px)

    def _layout_strip(self) -> None:
        sc = self._scene_size()
        h = max(10, 7 * self.cfg.scale)
        self.strip.setGeometry(0, sc.height() - h, sc.width(), h)
        self._style_strip()

    def _refresh_strip(self) -> None:
        label = sim.fox_button_label(self.state)
        compact = self.cfg.compact
        self.btn_fox.setText("Fox" if compact else label)
        self.btn_fox.setToolTip(label)
        self.btn_fox.setEnabled(sim.fox_button_enabled(self.state))
        self.btn_mute.setText("Unmute" if self.cfg.muted else "Mute")
        self.btn_mute.setToolTip("Unmute" if self.cfg.muted else "Mute")
        if compact:
            self.btn_log.setText("L")
            self.btn_poke.setText("P")
            self.btn_guitar.setText("G")
            self.btn_mute.setText("M")
        else:
            self.btn_log.setText("Log")
            self.btn_poke.setText("Poke")
            self.btn_guitar.setText("Guitar")

    def hover_opacity(self) -> float:
        return self._opacity

    def _set_opacity(self, v: float) -> None:
        self._opacity = max(0.0, min(HOVER_OPACITY, v))
        self.strip_effect.setOpacity(self._opacity)
        if self._opacity <= 0.0 and not self._hover:
            self.strip.hide()
        elif self.strip.isHidden():
            self.strip.show()

    def _fade(self, dt: float) -> None:
        target = HOVER_OPACITY if self._hover else 0.0
        if abs(self._opacity - target) < 1e-9:
            return
        step = HOVER_OPACITY * dt / HOVER_FADE_S
        v = self._opacity + step if target > self._opacity else self._opacity - step
        if (target > self._opacity) != (v < target):
            v = target
        self._set_opacity(v)

    def enterEvent(self, e) -> None:  # noqa: N802
        self._hover = True
        self._refresh_strip()
        self._set_opacity(max(self._opacity, 0.05))
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:  # noqa: N802
        self._hover = False
        super().leaveEvent(e)

    # -- actions --------------------------------------------------------------

    def _dispatch(self, events) -> None:
        for ev in events:
            if ev.text:
                self.say(ev.text)
            if ev.sound:
                self.audio.play_sound(ev.sound, ev.pan)

    def add_log(self) -> None:
        self._dispatch(sim.add_log(self.state, self.rng))
        self._changed()

    def poke(self) -> None:
        self._dispatch(sim.poke(self.state, self.rng))
        self._changed()

    def fox(self) -> None:
        self._dispatch(sim.fox_button(self.state, self.rng))
        self._refresh_strip()
        self._changed()

    def change_guitar(self) -> None:
        i = self.audio.next_track(self.cfg.guitar_track)
        self.cfg.guitar_track = i
        self.audio.play_track(i, True)
        self._dispatch([sim.guitar_message(GUITAR_TRACKS[i].name)])
        self._changed()

    def toggle_mute(self) -> None:
        self.cfg.muted = not self.cfg.muted
        self.audio.set_muted(self.cfg.muted)
        self._refresh_strip()
        self._changed()

    def set_corner(self, c: str) -> None:
        if c not in CORNERS:
            return
        self.cfg.corner = c
        self.place()
        self._changed()

    def set_scale(self, s: int) -> None:
        self.cfg.scale = s if s in (1, 2, 3) else 2
        self._apply_size()
        self.place()
        self.update()
        self._changed()

    def set_compact(self, on: bool) -> None:
        self.cfg.compact = bool(on)
        self._apply_size()
        self._refresh_strip()
        self.place()
        self.update()
        self._changed()

    def set_fire_sound(self, n: str) -> None:
        if n not in FIRE_SOUNDS:
            return
        self.cfg.fire_sound = n
        self.audio.set_fire_sound(n)
        self._changed()

    def set_track(self, i: int) -> None:
        i %= len(GUITAR_TRACKS)
        if i not in self.audio.installed_tracks():
            return
        self.cfg.guitar_track = i
        self.audio.play_track(i, True)
        self._dispatch([sim.guitar_message(GUITAR_TRACKS[i].name)])
        self._changed()

    def set_volume(self, v: float) -> None:
        self.cfg.volume = max(0.0, min(1.0, float(v)))
        self.audio.set_volume(self.cfg.volume)
        self._changed()

    def set_guitar_on(self, on: bool) -> None:
        self.cfg.guitar_on = bool(on)
        self.audio.set_guitar_on(self.cfg.guitar_on)
        self._changed()

    def set_always_on_top(self, on: bool) -> None:
        self.cfg.always_on_top = bool(on)
        self._apply_flags()
        self._changed()

    def set_click_through(self, on: bool) -> None:
        self.cfg.click_through = bool(on)
        self._apply_flags()
        self._changed()

    # -- about ----------------------------------------------------------------

    def about_text(self) -> str:
        lines = ["Campfire. Audio credits:", ""]
        for c in CREDITS:
            lines.append("%s: %s (%s)" % (c.file, c.source, c.license))
            if c.notes:
                lines.append("    %s" % c.notes)
        lines += ["", "Code: MIT. Audio files have their own licenses (see ASSETS.md)."]
        return "\n".join(lines)

    def show_about(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle("About campfire")
        box.setText(self.about_text())
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        box.setWindowModality(Qt.WindowModality.NonModal)
        self._about = box
        box.show()

    # -- text line ------------------------------------------------------------

    def say(self, text: str) -> None:
        self._msg = text
        self._msg_ms = 0.0

    def visible_text(self) -> str:
        n = int(self._msg_ms / TYPE_MS + 1e-6)
        return self._msg[:n]

    def _bubble_active(self) -> bool:
        if not self._msg:
            return False
        done = len(self._msg) * TYPE_MS
        return self._msg_ms <= done + BUBBLE_S * 1000.0

    # -- frame ----------------------------------------------------------------

    def tick(self, dt: Optional[float] = None) -> None:
        now = time.monotonic()
        if dt is None:
            dt = now - self._last_wall
        self._last_wall = now
        dt = max(0.0, dt)
        self._t_ms += dt * 1000.0
        self._msg_ms += dt * 1000.0
        events = sim.step(self.state, dt, self.idle_seconds(), self.rng, self.tuning)
        self._dispatch(events)
        self.audio.set_fuel_ratio(sim.fuel_ratio(self.state.fuel))
        if self.audio.strum_due():
            sim.trigger_strum(self.state)
        self._fade(dt)
        if self._hover:
            self._refresh_strip()
        if self.isVisible() and not self.isMinimized():
            self.update()

    def showEvent(self, e) -> None:  # noqa: N802
        self.timer.setInterval(FPS_MS)
        self._last_wall = time.monotonic()
        super().showEvent(e)

    def hideEvent(self, e) -> None:  # noqa: N802
        self.timer.setInterval(HIDDEN_MS)
        super().hideEvent(e)

    def _font_for(self, px: int) -> QFont:
        cache = self.__dict__.setdefault("_font_cache", {})
        f = cache.get(px)
        if f is None:
            f = QFont(self._font)
            f.setPixelSize(px)
            f.setStyleHint(QFont.StyleHint.Monospace)
            cache[px] = f
        return f

    def paintEvent(self, e) -> None:  # noqa: N802
        s = self.cfg.scale
        compact = self.cfg.compact
        img = render(self.state, self._t_ms, self._render_rng, compact=compact)
        self.last_frame = img
        self.render_count += 1
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        sc = self._scene_size()
        p.drawImage(QRect(0, 0, sc.width(), sc.height()), img)
        w, h = self.width(), self.height()
        if not compact:
            p.fillRect(0, sc.height(), w, h - sc.height(), BG)
            p.fillRect(0, sc.height(), w, s, BORDER)
            p.setPen(EMBER)
            p.setFont(self._font_for(6 * s))
            p.drawText(QRect(2 * s, sc.height() + s, 7 * s, h - sc.height() - s),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, "▸")
            p.setPen(TEXT)
            p.drawText(QRect(9 * s, sc.height() + s, w - 11 * s, h - sc.height() - s),
                       int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop) | int(Qt.TextFlag.TextWordWrap),
                       self.visible_text())
        elif self._bubble_active() and self.visible_text():
            f = self._font_for(5 * s)
            p.setFont(f)
            rect = QRect(2 * s, 2 * s, w - 4 * s, 22 * s)
            br = p.boundingRect(rect, int(Qt.TextFlag.TextWordWrap), self.visible_text())
            box = br.adjusted(-2 * s, -s, 2 * s, s)
            p.fillRect(box, BG)
            p.setPen(QPen(BORDER, 1))
            p.drawRect(box)
            p.setPen(TEXT)
            p.drawText(rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop) | int(Qt.TextFlag.TextWordWrap),
                       self.visible_text())
        p.setPen(QPen(BORDER, 1))
        p.drawRect(0, 0, w - 1, h - 1)
        p.end()

    # -- mouse / drag ---------------------------------------------------------

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            e.accept()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self._drag is not None and (e.buttons() & Qt.MouseButton.LeftButton):
            self.move(e.globalPosition().toPoint() - self._drag)
            e.accept()
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if self._drag is not None and e.button() == Qt.MouseButton.LeftButton:
            self._drag = None
            self.finish_drag()
        super().mouseReleaseEvent(e)

    def finish_drag(self) -> None:
        from PySide6.QtGui import QGuiApplication
        screen = QGuiApplication.screenAt(self.frameGeometry().center()) or self.screen()
        if screen is not None:
            self.cfg.screen = screen_key(screen)
        avail = self._screen_geometry()
        c = nearest_corner(avail, self.frameGeometry(), self.cfg.margin)
        if c:
            self.cfg.corner = c
            self.place()
        else:
            self.cfg.corner = "free"
            self.cfg.pos_x, self.cfg.pos_y = self.x(), self.y()
        self._changed()

    # -- context menu ---------------------------------------------------------

    def build_menu(self) -> QMenu:
        m = QMenu(self)
        cm = m.addMenu("Corner")
        grp = QActionGroup(cm)
        for c in CORNERS:
            a = cm.addAction(c)
            a.setCheckable(True)
            a.setChecked(self.cfg.corner == c)
            grp.addAction(a)
            a.triggered.connect(lambda _=False, c=c: self.set_corner(c))
        sm = m.addMenu("Size")
        grp = QActionGroup(sm)
        for s in (1, 2, 3):
            a = sm.addAction("%dx" % s)
            a.setCheckable(True)
            a.setChecked(self.cfg.scale == s)
            grp.addAction(a)
            a.triggered.connect(lambda _=False, s=s: self.set_scale(s))
        a = m.addAction("Compact mode")
        a.setCheckable(True)
        a.setChecked(self.cfg.compact)
        a.triggered.connect(lambda on: self.set_compact(on))
        fm = m.addMenu("Fire sound")
        grp = QActionGroup(fm)
        for n in FIRE_SOUNDS:
            a = fm.addAction(n)
            a.setCheckable(True)
            a.setChecked(self.cfg.fire_sound == n)
            grp.addAction(a)
            a.triggered.connect(lambda _=False, n=n: self.set_fire_sound(n))
        gm = m.addMenu("Guitar")
        a = gm.addAction("Guitar on")
        a.setCheckable(True)
        a.setChecked(self.cfg.guitar_on)
        a.triggered.connect(lambda on: self.set_guitar_on(on))
        gm.addSeparator()
        grp = QActionGroup(gm)
        installed = self.audio.installed_tracks()
        for i, t in enumerate(GUITAR_TRACKS):
            a = gm.addAction(t.name if i in installed else f"{t.name} (not installed)")
            a.setEnabled(i in installed)
            a.setCheckable(True)
            a.setChecked(self.cfg.guitar_track % len(GUITAR_TRACKS) == i)
            grp.addAction(a)
            a.triggered.connect(lambda _=False, i=i: self.set_track(i))
        vm = m.addMenu("Volume")
        sl = QSlider(Qt.Orientation.Horizontal)
        sl.setRange(0, 100)
        sl.setValue(round(self.cfg.volume * 100))
        sl.setMinimumWidth(140)
        sl.valueChanged.connect(lambda v: self.set_volume(v / 100.0))
        wa = QWidgetAction(vm)
        wa.setDefaultWidget(sl)
        vm.addAction(wa)
        a = m.addAction("Always on top")
        a.setCheckable(True)
        a.setChecked(self.cfg.always_on_top)
        a.triggered.connect(lambda on: self.set_always_on_top(on))
        m.addSeparator()
        m.addAction("About & credits").triggered.connect(self.show_about)
        m.addAction("Quit").triggered.connect(self.quit_requested.emit)
        return m

    def contextMenuEvent(self, e) -> None:  # noqa: N802
        old = getattr(self, "_menu", None)
        if old is not None:
            old.hide()
            old.deleteLater()
        self._menu = self.build_menu()
        self._menu.popup(e.globalPos())

import random

import pytest
from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QImage

from campfire import sim, widget as W
from campfire.audio import GUITAR_TRACKS, AudioEngine
from campfire.config import Config, cache_dir
from campfire.credits import CREDITS
from campfire.render import render


@pytest.fixture
def make(qapp, tmp_path):
    made = []

    def _make(**kw):
        cfg = Config(**kw)
        eng = AudioEngine(tmp_path, cache_dir())
        w = W.CampfireWidget(cfg, eng, sim.SimState(fuel=20.0), sim.Tuning(), lambda: 0.0,
                             random.Random(3))
        made.append(w)
        return w

    yield _make
    for w in made:
        w.timer.stop()
        w.close()


def test_geometry_helpers():
    a = QRect(0, 0, 1920, 1080)
    s = QSize(320, 212)
    assert W.corner_pos(a, s, "bottom-right", 16) == QPoint(1584, 852)
    assert W.corner_pos(a, s, "top-left", 16) == QPoint(16, 16)
    assert W.corner_pos(a, s, "top-right", 16) == QPoint(1584, 16)
    assert W.corner_pos(a, s, "bottom-left", 16) == QPoint(16, 852)
    assert W.nearest_corner(a, QRect(QPoint(1600, 870), s), 16) == "bottom-right"
    assert W.nearest_corner(a, QRect(QPoint(800, 400), s), 16) is None
    assert W.nearest_corner(a, QRect(QPoint(16 + 49, 16), s), 16) is None
    assert W.widget_size(2, False) == QSize(320, 212)
    assert W.widget_size(2, True) == QSize(160, 120)


def test_flags(make):
    w = make()
    f = w.windowFlags()
    for fl in (Qt.WindowType.FramelessWindowHint, Qt.WindowType.WindowStaysOnTopHint, Qt.WindowType.Tool):
        assert f & fl
    assert w.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    w.set_always_on_top(False)
    assert not (w.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
    assert w.windowFlags() & Qt.WindowType.FramelessWindowHint


def test_grab_matches_render(make):
    w = make()
    w.show()
    w.tick(0.001)
    img = w.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    ref = w.last_frame
    assert ref is not None and ref.width() == 160
    nonblank = {img.pixel(x, y) for x in range(0, 320, 7) for y in range(0, 180, 7)}
    assert len(nonblank) > 5
    for x, y in [(10, 10), (80, 45), (132, 15), (71, 60), (150, 80), (5, 88)]:
        assert img.pixel(x * 2, y * 2) == ref.pixel(x, y)
        assert img.pixel(x * 2 + 1, y * 2 + 1) == ref.pixel(x, y)


def test_actions_update_cfg_and_emit(make):
    w = make(guitar_track=8)
    n = []
    w.config_changed.connect(lambda: n.append(1))
    w.add_log()
    w.poke()
    w.fox()
    assert len(n) == 3
    w.change_guitar()
    assert w.cfg.guitar_track == 0
    w.tick(0.001)
    assert "retunes" in w.visible_text() or "retunes" in w._msg
    w.toggle_mute()
    assert w.cfg.muted is True
    k = len(n)
    w.set_corner("top-left"); w.set_scale(3); w.set_compact(True); w.set_fire_sound("night")
    w.set_track(4); w.set_volume(0.3); w.set_guitar_on(False); w.set_always_on_top(False)
    assert len(n) == k + 8
    c = w.cfg
    assert (c.corner, c.scale, c.compact, c.fire_sound, c.guitar_track, c.volume, c.guitar_on,
            c.always_on_top) == ("top-left", 3, True, "night", 4, 0.3, False, False)
    assert w.size() == QSize(240, 180)


def test_typewriter(make):
    w = make()
    w.say("abcdefghij")
    assert w.visible_text() == ""
    for k in range(1, 6):
        w.tick(0.026)
        assert w.visible_text() == "abcdefghij"[:k]


def test_hover_strip_and_fox_button(make):
    w = make()
    w.show()
    assert not w.strip.isVisible()
    assert w.hover_opacity() == 0.0
    QEvent_enter = QEvent(QEvent.Type.Enter)
    w.event(QEvent_enter)
    assert w.strip.isVisible() and w.strip_effect.opacity() > 0
    for _ in range(5):
        w.tick(0.05)
    assert w.strip_effect.opacity() == pytest.approx(W.HOVER_OPACITY)
    assert w.btn_fox.text() == "Invite the fox" and w.btn_fox.isEnabled()
    w.state.fox.s = "enter"
    w.tick(0.001)
    assert not w.btn_fox.isEnabled()
    w.state.fox.s = "sit"
    w.tick(0.001)
    assert w.btn_fox.text() == "Wish the fox goodnight" and w.btn_fox.isEnabled()
    w.event(QEvent(QEvent.Type.Leave))
    for _ in range(5):
        w.tick(0.05)
    assert not w.strip.isVisible()


def test_menu(make):
    w = make()
    m = w.build_menu()
    top = {a.text(): a for a in m.actions() if a.text()}
    for name in ("Corner", "Size", "Compact mode", "Fire sound", "Guitar", "Volume",
                 "Always on top", "About & credits", "Quit"):
        assert name in top, name
    assert len(top["Corner"].menu().actions()) == 4
    assert len(top["Size"].menu().actions()) == 3
    assert len(top["Fire sound"].menu().actions()) == 3
    g = [a for a in top["Guitar"].menu().actions() if a.text()]
    assert len(g) == 1 + len(GUITAR_TRACKS) == 10
    quits = []
    w.quit_requested.connect(lambda: quits.append(1))
    top["Quit"].trigger()
    assert quits


def test_about_has_all_credits(make):
    w = make()
    t = w.about_text()
    for c in CREDITS:
        assert c.file in t and c.license in t
    assert "MIT" in t


def test_hidden_interval_and_no_render(make, monkeypatch):
    w = make()
    w.show()
    assert w.timer.interval() == W.FPS_MS
    w.hide()
    assert w.timer.interval() == 250
    calls = []
    monkeypatch.setattr(W, "render", lambda *a, **k: calls.append(1) or render(*a, **k))
    for _ in range(3):
        w.tick(0.055)
    assert calls == []
    w.show()
    w.tick(0.055)
    w.grab()
    assert calls
    assert w.timer.interval() == W.FPS_MS


def test_drag_snap(make):
    w = make()
    w.show()
    w.cfg.corner = "free"
    w.move(w.x() + 5, w.y() + 5)
    w.finish_drag()
    assert w.cfg.corner == "bottom-right" or w.cfg.corner in W.CORNERS
    w.move(400, 300)
    w.finish_drag()
    assert w.cfg.corner == "free" and (w.cfg.pos_x, w.cfg.pos_y) == (400, 300)


def test_tool_window_stays_visible_when_app_inactive(make):
    """macOS hides inactive Qt.Tool windows unless WA_MacAlwaysShowToolWindow is set."""
    w = make()
    assert w.testAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
    w.set_click_through(True)
    assert w.testAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)


def test_screen_key_disambiguates_identical_names(qapp, monkeypatch):
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QGuiApplication
    from campfire import widget as w

    class S:
        def __init__(self, name, x): self._n, self._x = name, x
        def name(self): return self._n
        def geometry(self):
            class G:
                def topLeft(_s): return QPoint(self._x, 0)
            return G()
    a, b, c = S("Dell", 0), S("Dell", 1920), S("Other", 3840)
    monkeypatch.setattr(QGuiApplication, "screens", staticmethod(lambda: [a, b, c]))
    assert w.screen_key(c) == "Other"
    assert w.screen_key(b) == "Dell@1920,0"
    assert w.find_screen("Dell@1920,0") is b
    assert w.find_screen("Dell@0,0") is a
    assert w.find_screen("Other") is c
    assert w.find_screen("Dell") is a  # legacy plain name
    assert w.find_screen("Gone") is None

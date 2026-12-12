import os
import subprocess
import sys
import os
import time
import uuid

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtNetwork import QLocalServer
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from campfire import app as appmod
from campfire import config, idle
from campfire.widget import corner_pos


@pytest.fixture(autouse=True)
def _instance(monkeypatch):
    monkeypatch.setenv("CAMPFIRE_INSTANCE_NAME", "cf-test-" + uuid.uuid4().hex)


def _quit(widget):
    widget.shell.quit()
    widget.close()


def test_build_places_widget(qapp):
    app, w, tray = appmod.build([])
    try:
        assert w.isVisible()
        flags = w.windowFlags()
        assert flags & Qt.WindowType.FramelessWindowHint
        assert flags & Qt.WindowType.WindowStaysOnTopHint
        avail = qapp.primaryScreen().availableGeometry()
        assert w.pos() == corner_pos(avail, w.size(), "bottom-right", w.cfg.margin)
    finally:
        _quit(w)


def test_single_instance(qapp):
    name = "cf-test-" + uuid.uuid4().hex
    first = appmod.ensure_single_instance(name)
    assert first is not None and first.isListening()
    got = []
    first.show_requested.connect(lambda: got.append(1))
    # a real second process, as when the user launches campfire twice
    code = ("import sys; from PySide6.QtCore import QCoreApplication; from campfire import app; "
            "a = QCoreApplication([]); sys.exit(0 if app.ensure_single_instance(sys.argv[1]) is None else 3)")
    second = subprocess.Popen([sys.executable, "-c", code, name],
                              env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)})
    deadline = time.monotonic() + 30.0
    while (not got or second.poll() is None) and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)
    assert second.wait(5) == 0
    assert got and b"show" in first.messages[0]
    first.close()


def test_second_build_returns_none(qapp):
    app, w, _ = appmod.build([])
    try:
        assert appmod.build([]) is None
    finally:
        _quit(w)


def test_persistence(qapp):
    app, w, _ = appmod.build([])
    w.toggle_mute()
    w.set_volume(0.35)
    w.set_corner("top-left")
    w.set_scale(3)
    w.set_track(2)
    w.state.fuel = 17.5
    w.shell.quit()
    w.close()
    app, w2, _ = appmod.build([])
    try:
        c = w2.cfg
        assert (c.muted, c.volume, c.corner, c.scale, c.guitar_track) == (True, 0.35, "top-left", 3, 2)
        assert w2.state.fuel == pytest.approx(17.5)
        assert config.load_state() == pytest.approx(17.5)
    finally:
        _quit(w2)


def test_idle_wiring(qapp, tmp_path):
    (tmp_path / "config.toml").write_text("[fire]\nidle_to_embers_s = 600.0\n")
    box = {"idle": 700.0}
    app, w, _ = appmod.build([], idle_seconds=lambda: box["idle"])
    try:
        w.state.fuel = 20.0
        for _ in range(18 * 600):
            w.tick(1 / 18)
        assert sim_level(w) == "embers"
        box["idle"] = 0.0
        for _ in range(18 * 20):
            w.tick(1 / 18)
        assert sim_level(w) == "cozy"
    finally:
        _quit(w)


def sim_level(w):
    from campfire import sim
    return sim.fire_level(w.state.fuel)


def test_tray_and_click_through(qapp):
    avail = QSystemTrayIcon.isSystemTrayAvailable()
    config.save_config(config.Config(click_through=True))
    app, w, tray = appmod.build([])
    try:
        if avail:
            labels = [a.text() for a in tray.contextMenu().actions() if a.text()]
            assert labels[1:] == ["Mute", "Click-through", "Quit"]
            assert labels[0] in ("Show", "Hide")
        else:
            assert tray is None
            assert w.cfg.click_through is False
    finally:
        _quit(w)


def test_no_tray_forces_click_through_off(qapp, monkeypatch):
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False))
    config.save_config(config.Config(click_through=True))
    app, w, tray = appmod.build([])
    try:
        assert tray is None and w.cfg.click_through is False
        assert not (w.windowFlags() & Qt.WindowType.WindowTransparentForInput)
    finally:
        _quit(w)


def test_event_filter_notes_activity(qapp, monkeypatch):
    calls = []
    monkeypatch.setattr(idle, "note_activity", lambda: calls.append(1))
    app, w, _ = appmod.build([])
    try:
        ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(5, 5), QPointF(5, 5),
                         Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(w, ev)
        assert calls
    finally:
        _quit(w)


def test_smoke_subprocess(tmp_path):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", CAMPFIRE_NO_AUDIO="1",
               CAMPFIRE_SMOKE_MS="500", CAMPFIRE_CONFIG_DIR=str(tmp_path),
               CAMPFIRE_INSTANCE_NAME="cf-smoke-" + uuid.uuid4().hex)
    src = os.path.join(os.path.dirname(__file__), "..", "src")
    env["PYTHONPATH"] = src
    r = subprocess.run([sys.executable, "-c", "import sys; from campfire.app import main; sys.exit(main([]))"],
                       env=env, timeout=60)
    assert r.returncode == 0

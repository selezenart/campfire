from __future__ import annotations

import ctypes
import sys

import pytest

from campfire import idle
from campfire.idle import fallback, macos, windows, x11
from campfire.idle import BackendUnavailable


def boom(*a, **k):
    raise BackendUnavailable("no")


class Fake:
    def __init__(self, name):
        self.name = name

    def seconds(self):
        return 1.0


def patch(monkeypatch, mod, **kw):
    for attr, cls in kw.items():
        monkeypatch.setattr(mod, attr, cls)


def test_select_darwin(monkeypatch):
    patch(monkeypatch, macos, CGBackend=lambda: Fake("cg"), IoregBackend=lambda: Fake("io"))
    assert idle.select_backend("darwin", {}).name == "cg"
    patch(monkeypatch, macos, CGBackend=boom)
    assert idle.select_backend("darwin", {}).name == "io"
    patch(monkeypatch, macos, IoregBackend=boom)
    assert idle.select_backend("darwin", {}).name == "widget-activity"


def test_select_linux(monkeypatch):
    env = {"DISPLAY": ":0"}
    patch(monkeypatch, x11, XssBackend=lambda: Fake("xss"),
          XprintidleBackend=lambda: Fake("xp"))
    assert idle.select_backend("linux", env).name == "xss"
    patch(monkeypatch, x11, XssBackend=boom)
    assert idle.select_backend("linux", env).name == "xp"
    patch(monkeypatch, x11, XprintidleBackend=boom)
    assert idle.select_backend("linux", env).name == "widget-activity"


def test_select_wayland(monkeypatch):
    patch(monkeypatch, x11, XssBackend=lambda: Fake("xss"))
    assert idle.select_backend(
        "linux", {"XDG_SESSION_TYPE": "wayland", "DISPLAY": ":0"}).name == "widget-activity"
    assert idle.select_backend(
        "linux", {"WAYLAND_DISPLAY": "wayland-0"}).name == "widget-activity"


def test_select_win32(monkeypatch):
    patch(monkeypatch, windows, Win32Backend=lambda: Fake("w32"))
    assert idle.select_backend("win32", {}).name == "w32"
    patch(monkeypatch, windows, Win32Backend=boom)
    assert idle.select_backend("win32", {}).name == "widget-activity"


def test_cg_math():
    class Lib:
        def CGEventSourceSecondsSinceLastEventType(self, a, b):
            assert (a, b) == (1, 0xFFFFFFFF)
            return 3.25
    assert macos.CGBackend(lib=Lib()).seconds() == 3.25


def test_cg_failure_unavailable():
    class Lib:
        def CGEventSourceSecondsSinceLastEventType(self, a, b):
            raise OSError
    with pytest.raises(BackendUnavailable):
        macos.CGBackend(lib=Lib())


def test_ioreg_parse_and_cache():
    calls = []
    t = [0.0]

    def run():
        calls.append(1)
        return '  | "HIDIdleTime" = 5000000000\n'
    b = macos.IoregBackend(run=run, clock=lambda: t[0])
    assert b.seconds() == 5.0
    t[0] = 0.5
    assert b.seconds() == pytest.approx(5.5)
    assert len(calls) == 1
    t[0] = 2.0
    assert b.seconds() == 5.0 and len(calls) == 2


def test_ioreg_bad_output():
    with pytest.raises(BackendUnavailable):
        macos.IoregBackend(run=lambda: "nothing")


def test_xss_math():
    class Info(ctypes.Structure):
        _fields_ = [("window", ctypes.c_ulong), ("state", ctypes.c_int),
                    ("kind", ctypes.c_int), ("til_or_since", ctypes.c_ulong),
                    ("idle", ctypes.c_ulong), ("eventMask", ctypes.c_ulong)]
    info = Info()
    info.idle = 1500

    class X11:
        def XOpenDisplay(self, n): return 1
        def XDefaultRootWindow(self, d): return 2

    class Xss:
        def XScreenSaverQueryExtension(self, d, a, b): return 1
        def XScreenSaverAllocInfo(self): return ctypes.pointer(info)
        def XScreenSaverQueryInfo(self, d, r, i): return 1
    assert x11.XssBackend(x11=X11(), xss=Xss()).seconds() == 1.5


def test_xss_no_display():
    class X11:
        def XOpenDisplay(self, n): return 0
    with pytest.raises(BackendUnavailable):
        x11.XssBackend(x11=X11(), xss=object())


def test_xprintidle_math():
    t = [0.0]
    b = x11.XprintidleBackend(run=lambda: "2500\n", clock=lambda: t[0])
    assert b.seconds() == 2.5


def test_xprintidle_missing():
    with pytest.raises(BackendUnavailable):
        x11.XprintidleBackend(which=lambda n: None)


def test_win32_wraparound():
    class Lib:
        def GetLastInputInfo(self, ref):
            ref._obj.dwTime = 0xFFFFFFF0
            return 1
        def GetTickCount(self): return 5
    assert windows.Win32Backend(lib=Lib()).seconds() == pytest.approx(0.021)


def test_fallback_clock():
    t = [100.0]
    b = fallback.FallbackBackend(clock=lambda: t[0])
    t[0] = 110.0
    assert b.seconds() == 10.0
    t[0] = 130.0
    assert b.seconds() == 30.0
    b.note_activity()
    assert b.seconds() == 0.0


def test_seconds_never_raises_or_none(monkeypatch):
    class Bad:
        name = "bad"
        def seconds(self): raise RuntimeError
    class NoneB:
        name = "none"
        def seconds(self): return None
    for b in (Bad(), NoneB()):
        monkeypatch.setattr(idle, "_backend", b)
        v = idle.seconds()
        assert isinstance(v, float) and v >= 0
    idle.note_activity()
    assert idle.seconds() < 1.0


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
def test_real_macos():
    b = idle.select_backend()
    assert b.name == "macos-cg"
    v = b.seconds()
    assert isinstance(v, float) and v >= 0


def test_xss_caches_between_ticks():
    calls = []
    info = x11.XScreenSaverInfo()
    info.idle = 1500
    class X11:
        def XOpenDisplay(self, n): return 1
        def XDefaultRootWindow(self, d): return 2
    class Xss:
        def XScreenSaverQueryExtension(self, d, a, b): return 1
        def XScreenSaverAllocInfo(self): return ctypes.pointer(info)
        def XScreenSaverQueryInfo(self, d, r, i): calls.append(1); return 1
    b = x11.XssBackend(x11=X11(), xss=Xss())
    n0 = len(calls)
    for _ in range(5):
        b.seconds()
    assert len(calls) - n0 == 1

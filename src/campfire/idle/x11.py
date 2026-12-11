"""X11 idle backends: libXss via ctypes, then the xprintidle tool."""
from __future__ import annotations

import shutil
import subprocess
import time
from typing import Callable


import ctypes


class XScreenSaverInfo(ctypes.Structure):
    _fields_ = [("window", ctypes.c_ulong), ("state", ctypes.c_int),
                ("kind", ctypes.c_int), ("til_or_since", ctypes.c_ulong),
                ("idle", ctypes.c_ulong), ("eventMask", ctypes.c_ulong)]


def _unavailable():
    from . import BackendUnavailable
    return BackendUnavailable


class XssBackend:
    name = "x11-xss"

    def __init__(self, x11=None, xss=None) -> None:
        try:
            import ctypes
            import ctypes.util  # noqa: F401
            if x11 is None or xss is None:
                x11 = ctypes.CDLL("libX11.so.6")
                xss = ctypes.CDLL("libXss.so.1")
                x11.XOpenDisplay.restype = ctypes.c_void_p
                x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
                x11.XDefaultRootWindow.restype = ctypes.c_ulong
                x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
                xss.XScreenSaverQueryExtension.argtypes = [
                    ctypes.c_void_p, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
                xss.XScreenSaverAllocInfo.restype = ctypes.POINTER(XScreenSaverInfo)
                xss.XScreenSaverQueryInfo.argtypes = [
                    ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p]
                xss.XScreenSaverQueryInfo.restype = ctypes.c_int
            self._x11, self._xss = x11, xss
            self._cached = None
            self._at = 0.0
            self._dpy = x11.XOpenDisplay(None)
            if not self._dpy:
                raise RuntimeError("cannot open X display")
            self._root = x11.XDefaultRootWindow(self._dpy)
            ev, err = ctypes.c_int(), ctypes.c_int()
            if not xss.XScreenSaverQueryExtension(self._dpy, ctypes.byref(ev), ctypes.byref(err)):
                raise RuntimeError("XScreenSaver extension missing")
            self._info = xss.XScreenSaverAllocInfo()
            if not self._info:
                raise RuntimeError("XScreenSaverAllocInfo failed")
            if self._query() is None:
                raise RuntimeError("XScreenSaverQueryInfo failed")
        except Exception as exc:
            raise _unavailable()(f"Xss unavailable: {exc}") from exc

    def _query(self) -> float | None:
        try:
            if not self._xss.XScreenSaverQueryInfo(self._dpy, self._root, self._info):
                return None
            info = self._info
            if hasattr(info, "contents"):
                info = info.contents
            elif isinstance(info, int):
                info = XScreenSaverInfo.from_address(info)
            return info.idle / 1000.0
        except Exception:
            return None

    def seconds(self) -> float | None:
        now = time.monotonic()
        if self._cached is not None and now - self._at < 0.2:
            return self._cached + (now - self._at)
        v = self._query()
        self._cached, self._at = v, now
        return v


class XprintidleBackend:
    name = "x11-xprintidle"

    def __init__(self, run: Callable | None = None, which: Callable = shutil.which,
                 clock: Callable[[], float] = time.monotonic) -> None:
        if run is None:
            if not which("xprintidle"):
                raise _unavailable()("xprintidle not found")
            run = self._default_run
        self._run = run
        self._clock = clock
        self._cached: float | None = None
        self._at = 0.0
        if self._query() is None:
            raise _unavailable()("xprintidle failed")

    @staticmethod
    def _default_run() -> str:
        return subprocess.run(["xprintidle"], capture_output=True, text=True,
                              timeout=1).stdout

    def _query(self) -> float | None:
        try:
            self._cached = int(self._run().strip()) / 1000.0
        except Exception:
            return None
        self._at = self._clock()
        return self._cached

    def seconds(self) -> float | None:
        now = self._clock()
        if self._cached is not None and now - self._at < 1.0:
            return self._cached + (now - self._at)
        return self._query()

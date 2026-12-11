"""macOS idle backends: CoreGraphics via ctypes, then ioreg."""
from __future__ import annotations

import re
import subprocess
import time
from typing import Callable

_APP_SERVICES = "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices"
_HID_ANY = 0xFFFFFFFF


def _unavailable():
    from . import BackendUnavailable
    return BackendUnavailable


class CGBackend:
    name = "macos-cg"

    def __init__(self, lib=None) -> None:
        try:
            if lib is None:
                import ctypes
                lib = ctypes.CDLL(_APP_SERVICES)
                fn = lib.CGEventSourceSecondsSinceLastEventType
                fn.restype = ctypes.c_double
                fn.argtypes = [ctypes.c_int32, ctypes.c_uint32]
            self._fn = lib.CGEventSourceSecondsSinceLastEventType
            self._probe = float(self._fn(1, _HID_ANY))
        except Exception as exc:
            raise _unavailable()(f"CoreGraphics idle unavailable: {exc}") from exc

    def seconds(self) -> float | None:
        try:
            v = float(self._fn(1, _HID_ANY))
        except Exception:
            return None
        return v if v >= 0 else None


class IoregBackend:
    name = "macos-ioreg"
    _RE = re.compile(r'"HIDIdleTime"\s*=\s*(\d+)')

    def __init__(self, run: Callable | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._run = run or self._default_run
        self._clock = clock
        self._cached: float | None = None
        self._at = 0.0
        if self._query() is None:
            raise _unavailable()("ioreg HIDIdleTime unavailable")

    @staticmethod
    def _default_run() -> str:
        out = subprocess.run(["ioreg", "-c", "IOHIDSystem", "-d", "4"],
                             capture_output=True, text=True, timeout=1)
        return out.stdout

    def _query(self) -> float | None:
        try:
            m = self._RE.search(self._run())
        except Exception:
            return None
        if not m:
            return None
        self._cached = int(m.group(1)) / 1e9
        self._at = self._clock()
        return self._cached

    def seconds(self) -> float | None:
        now = self._clock()
        if self._cached is not None and now - self._at < 1.0:
            return self._cached + (now - self._at)
        return self._query()

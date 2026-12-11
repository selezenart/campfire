"""Windows idle backend: GetLastInputInfo."""
from __future__ import annotations

import ctypes


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint32)]


class Win32Backend:
    name = "win32-lastinput"

    def __init__(self, lib=None) -> None:
        from . import BackendUnavailable
        try:
            if lib is None:
                user32 = ctypes.windll.user32  # type: ignore[attr-defined]
                kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
                kernel32.GetTickCount.restype = ctypes.c_uint32
                lib = type("W", (), {"GetLastInputInfo": user32.GetLastInputInfo,
                                     "GetTickCount": kernel32.GetTickCount})()
            self._lib = lib
            if self.seconds() is None:
                raise RuntimeError("GetLastInputInfo failed")
        except Exception as exc:
            raise BackendUnavailable(f"Win32 idle unavailable: {exc}") from exc

    def seconds(self) -> float | None:
        try:
            info = LASTINPUTINFO()
            info.cbSize = ctypes.sizeof(LASTINPUTINFO)
            if not self._lib.GetLastInputInfo(ctypes.byref(info)):
                return None
            tick = int(self._lib.GetTickCount())
            return ((tick - info.dwTime) & 0xFFFFFFFF) / 1000.0
        except Exception:
            return None

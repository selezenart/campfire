"""System-wide idle time with per-OS backends and a widget-activity fallback."""
from __future__ import annotations

import os
import sys
from typing import Mapping, Protocol

from . import fallback


class BackendUnavailable(Exception):
    pass


class Backend(Protocol):
    name: str

    def seconds(self) -> float | None: ...


def _try(factories) -> Backend:
    for make in factories:
        try:
            return make()
        except Exception:
            continue
    return fallback.shared


def select_backend(platform: str = sys.platform,
                   env: Mapping[str, str] = os.environ) -> Backend:
    # Modules are looked up at call time so tests can monkeypatch classes.
    if platform == "darwin":
        from . import macos
        return _try([lambda: macos.CGBackend(), lambda: macos.IoregBackend()])
    if platform.startswith("linux"):
        wayland = env.get("XDG_SESSION_TYPE") == "wayland" or (
            env.get("WAYLAND_DISPLAY") and not env.get("DISPLAY"))
        if wayland:
            return fallback.shared
        from . import x11
        return _try([lambda: x11.XssBackend(), lambda: x11.XprintidleBackend()])
    if platform == "win32":
        from . import windows
        return _try([lambda: windows.Win32Backend()])
    return fallback.shared


_backend: Backend | None = None


def _get() -> Backend:
    global _backend
    if _backend is None:
        try:
            _backend = select_backend()
        except Exception:
            _backend = fallback.shared
    return _backend


def seconds() -> float:
    try:
        v = _get().seconds()
        if v is not None:
            return float(v)
    except Exception:
        pass
    return fallback.seconds()


def note_activity() -> None:
    fallback.note_activity()


def backend_name() -> str:
    return _get().name

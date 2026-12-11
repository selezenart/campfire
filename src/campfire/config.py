"""Config and state persistence (TOML)."""
from __future__ import annotations

import os
import sys
import tempfile
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Dict, Optional, Union

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore

FUEL_START = 28.0
FUEL_MAX = 36.0
CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right", "free")
FIRE_SOUNDS = ("beach", "night", "off")


def config_dir() -> Path:
    env = os.environ.get("CAMPFIRE_CONFIG_DIR")
    if env:
        return Path(env)
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / "campfire"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "campfire"
    return Path.home() / ".config" / "campfire"


def config_path() -> Path:
    return config_dir() / "config.toml"


def state_path() -> Path:
    return config_dir() / "state.toml"


def cache_dir() -> Path:
    return config_dir() / "cache"


@dataclass
class Config:
    corner: str = "bottom-right"
    pos_x: int = 0
    pos_y: int = 0
    screen: str = ""
    margin: int = 16
    scale: int = 2
    compact: bool = False
    always_on_top: bool = True
    click_through: bool = False
    muted: bool = False
    volume: float = 0.8
    guitar_on: bool = True
    guitar_track: int = 0
    fire_sound: str = "beach"
    idle_to_embers_s: float = 600.0
    recover_s: float = 20.0


_SECTIONS = {
    "window": ("corner", "pos_x", "pos_y", "screen", "margin", "scale", "compact",
               "always_on_top", "click_through"),
    "audio": ("muted", "volume", "guitar_on", "guitar_track", "fire_sound"),
    "fire": ("idle_to_embers_s", "recover_s"),
}


def _read_toml(path: Path) -> dict:
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _coerce(name: str, value, default):
    """Return a validated value or the default."""
    try:
        if isinstance(default, bool):
            if not isinstance(value, bool):
                return default
            return value
        if isinstance(value, bool):
            return default
        if isinstance(default, int):
            if isinstance(value, float):
                if value != int(value):
                    return default
                value = int(value)
            if not isinstance(value, int):
                return default
            if name == "scale":
                return value if value in (1, 2, 3) else default
            if name == "margin":
                return max(0, value)
            if name == "guitar_track":
                return max(0, value)
            return value
        if isinstance(default, float):
            if not isinstance(value, (int, float)):
                return default
            value = float(value)
            if value != value or value in (float("inf"), float("-inf")):
                return default
            if name == "volume":
                return min(1.0, max(0.0, value))
            if value <= 0:
                return default
            return value
        if isinstance(default, str):
            if not isinstance(value, str):
                return default
            if name == "corner":
                return value if value in CORNERS else default
            if name == "fire_sound":
                return value if value in FIRE_SOUNDS else default
            return value
    except Exception:
        pass
    return default


def load_config(path: Optional[Path] = None) -> Config:
    path = Path(path) if path is not None else config_path()
    data = _read_toml(path)
    cfg = Config()
    defaults = Config()
    for section, names in _SECTIONS.items():
        table = data.get(section)
        if not isinstance(table, dict):
            continue
        for name in names:
            if name in table:
                setattr(cfg, name, _coerce(name, table[name], getattr(defaults, name)))
    return cfg


def _fmt(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        r = repr(value)
        return r
    s = str(value).replace("\\", "\\\\").replace('"', '\\"')
    s = s.replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
    return '"%s"' % s


def dumps_toml(tables: Dict[str, Dict[str, Union[str, int, float, bool]]]) -> str:
    out = []
    for name, table in tables.items():
        out.append("[%s]" % name)
        for k, v in table.items():
            out.append("%s = %s" % (k, _fmt(v)))
    return "\n".join(out) + "\n"


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def save_config(cfg: Config, path: Optional[Path] = None) -> None:
    path = Path(path) if path is not None else config_path()
    tables = {sec: {n: getattr(cfg, n) for n in names} for sec, names in _SECTIONS.items()}
    _atomic_write(path, dumps_toml(tables))


def load_state(path: Optional[Path] = None) -> float:
    path = Path(path) if path is not None else state_path()
    fire = _read_toml(path).get("fire")
    if isinstance(fire, dict):
        v = fire.get("fuel")
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v:
            return min(FUEL_MAX, max(0.0, float(v)))
    return FUEL_START


def save_state(fuel: float, path: Optional[Path] = None) -> None:
    path = Path(path) if path is not None else state_path()
    _atomic_write(path, dumps_toml({"fire": {"fuel": float(fuel)}}))

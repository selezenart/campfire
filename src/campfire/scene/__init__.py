"""Scene drawing helpers (background, fire, traveler, fox, particles)."""
from __future__ import annotations

import math

from PySide6.QtGui import QColor, QPainter


def px(p: QPainter, color: str, x: int, y: int, w: int = 1, h: int = 1) -> None:
    """Fill a pixel rectangle (demo R/B helper)."""
    p.fillRect(int(x), int(y), int(w), int(h), QColor(color))


def js_round(v: float) -> int:
    """JS Math.round."""
    return int(math.floor(v + 0.5))

"""Sparks and fireflies (demo:L264, L339-340)."""
from __future__ import annotations

import math

from PySide6.QtGui import QPainter

from . import px


def draw_sparks(p: QPainter, sparks) -> None:
    for s in sparks:
        px(p, "#ffd27a" if s.life > 14 else "#ff7a2a", int(s.x), int(s.y))


def draw_fireflies(p: QPainter, t_ms: float) -> None:
    for i in range(5):
        x, y = 18 + i * 31, 38 + i * 5
        ph = i * 1.7 + 0.03 * (t_ms / 55)
        if math.sin(t_ms / 300 + i * 3) > 0:
            px(p, "#d8ff7a", int(x + math.sin(ph) * 12), int(y + math.sin(ph * 1.7) * 6))

"""Scene renderer: render(state, t_ms, rng) -> QImage (design §6)."""
from __future__ import annotations

import math
import random

from PySide6.QtCore import QPointF, QRect
from PySide6.QtGui import QColor, QImage, QPainter, QRadialGradient

from .scene import px
from .scene.background import H, W, background
from .scene.fire import draw_embers, draw_flames, draw_logs, draw_stones
from .scene.fox import draw_fox
from .scene.particles import draw_fireflies, draw_sparks
from .scene.traveler import draw_traveler

COMPACT_RECT = QRect(34, 26, 80, 60)


def render(state, t_ms: float, rng: random.Random, *, compact: bool = False) -> QImage:
    fl = state.fuel / 36.0
    img = background()
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
    for i in range(6):
        if math.sin(t_ms / 400 + i * 2.3) > 0.7:
            px(p, "#ffffff", (i * 37 + 11) % W, (i * 13 + 5) % 44)
    draw_traveler(p, state.strum)
    draw_stones(p)
    draw_fox(p, state.fox, t_ms)

    fk = 1 + math.sin(t_ms / 110) * 0.03 + rng.random() * 0.04
    rad = (16 + fl * 60) * fk
    r1 = rad * 1.7 + 10
    g = QRadialGradient(QPointF(80, 66), r1)
    g.setColorAt(0.0, QColor(5, 3, 16, 0))
    g.setColorAt(min(1.0, rad * 0.3 / r1), QColor(5, 3, 16, 0))
    g.setColorAt(1.0, QColor(5, 3, 16, round(0.72 * 255)))
    p.fillRect(0, 0, W, H, g)

    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    g = QRadialGradient(QPointF(80, 68), rad)
    g.setColorAt(0.0, QColor(255, 120, 40, round((0.08 + 0.32 * fl) * 255)))
    g.setColorAt(1.0, QColor(255, 120, 40, 0))
    p.fillRect(0, 0, W, H, g)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

    draw_logs(p)
    draw_flames(p, state.fuel, t_ms)
    draw_embers(p, fl, rng)
    draw_sparks(p, state.sparks)
    draw_fireflies(p, t_ms)
    p.end()
    return img.copy(COMPACT_RECT) if compact else img

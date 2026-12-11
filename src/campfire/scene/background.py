"""Static background (demo:L222-236), drawn once and cached."""
from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter

from . import js_round, px

W, H = 160, 90


class DemoRand:
    """Demo PRNG: seed = seed*16807 % 2147483647."""

    def __init__(self, seed: int = 11) -> None:
        self.seed = seed

    def __call__(self) -> float:
        self.seed = self.seed * 16807 % 2147483647
        return self.seed / 2147483647


def _pine(p: QPainter, x: int, base: int, h: int, c: str) -> None:
    for i in range(h):
        w = 1 + 2 * math.floor((i % 6) * 0.45 + i * 0.16)
        px(p, c, x - (w >> 1), base - h + i, w, 1)
    px(p, c, x, base, 1, 3)


@lru_cache(maxsize=1)
def _build() -> QImage:
    img = QImage(W, H, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor(0, 0, 0, 0))
    p = QPainter(img)
    rand = DemoRand(11)
    g = QLinearGradient(QPointF(0, 0), QPointF(0, 62))
    g.setColorAt(0, QColor("#07061c"))
    g.setColorAt(1, QColor("#2a1d48"))
    p.fillRect(0, 0, W, 62, g)
    for _ in range(80):
        c = "#fff4d0" if rand() < 0.25 else "#7d74b0"
        x = int(rand() * W)
        y = int(rand() * 50)
        px(p, c, x, y)
    for y in range(-6, 7):
        for x in range(-6, 7):
            if x * x + y * y <= 34:
                px(p, "#f2e9c4", 132 + x, 15 + y)
    px(p, "#d6cba0", 129, 13, 2, 2)
    px(p, "#d6cba0", 134, 18, 2, 1)
    px(p, "#d6cba0", 135, 11)
    for x in range(W):
        h = 48 + js_round(4 * math.sin(x / 17) + 2 * math.sin(x / 6 + 1))
        px(p, "#18132f", x, h, 1, 64 - h)
    x = -2
    while x < W:
        xx = x + int(rand() * 4)
        hh = int(12 + rand() * 10)
        _pine(p, xx, 62, hh, "#111830")
        x += 7
    px(p, "#121d19", 0, 62, W, 28)
    for y in range(62, H):
        for x in range(W):
            e = ((x - 80) / 62) ** 2 + ((y - 77) / 15) ** 2
            if e < 1 and (e < 0.85 or (x + y) % 2):
                px(p, "#271e1b", x, y)
    for _ in range(90):
        x = int(rand() * W)
        y = int(63 + rand() * 26)
        if ((x - 80) / 62) ** 2 + ((y - 77) / 15) ** 2 > 1:
            px(p, "#1e3327", x, y, 1, 1 + int(rand() * 2))
    for x, y, h in [(6, 76, 30), (18, 80, 26), (152, 78, 30), (141, 82, 24), (30, 70, 20), (128, 70, 18)]:
        _pine(p, x, y, h, "#0a0f1c")
    p.end()
    return img


def background() -> QImage:
    """Return a copy of the cached 160x90 background."""
    return _build().copy()

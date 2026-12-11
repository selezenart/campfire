"""Flames, stones, logs, embers (demo:L240-250, L327, L335-337)."""
from __future__ import annotations

import math
import random
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, QPainter

from . import js_round, px

COLORS = ["#b3201b", "#f0641e", "#f89a1c", "#fbd44b"]
_SPRITE_DIR = Path(__file__).resolve().parent.parent / "assets" / "sprites"


@lru_cache(maxsize=1)
def load_masks() -> list[list[str]]:
    masks = []
    for i in range(4):
        lines = (_SPRITE_DIR / f"flame_{i}.txt").read_text().splitlines()
        masks.append([ln for ln in lines if ln])
    return masks


def _distances(rows: list[str]) -> list[list[int]]:
    h, w = len(rows), len(rows[0])

    def m(x: int, y: int) -> bool:
        return 0 <= y < h and 0 <= x < w and rows[y][x] == "#"

    dist = [[99] * w for _ in range(h)]
    q: list[tuple[int, int]] = []
    for y in range(h):
        for x in range(w):
            if m(x, y) and (not m(x - 1, y) or not m(x + 1, y) or not m(x, y - 1) or not m(x, y + 1)):
                dist[y][x] = 1
                q.append((x, y))
    i = 0
    while i < len(q):
        x, y = q[i]
        i += 1
        d = dist[y][x]
        for u, v in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + u, y + v
            if m(nx, ny) and dist[ny][nx] > d + 1:
                dist[ny][nx] = d + 1
                q.append((nx, ny))
    return dist


@lru_cache(maxsize=1)
def _sprites() -> tuple[QImage, ...]:
    out: list[QImage] = []
    for rows in load_masks():
        h, w = len(rows), len(rows[0])
        dist = _distances(rows)
        for flip in (False, True):
            img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(QColor(0, 0, 0, 0))
            for y in range(h):
                for x in range(w):
                    if rows[y][x] != "#":
                        continue
                    d = dist[y][x]
                    ci = 0 if d <= 1 else 1 if d == 2 else 2 if d == 3 else 3
                    if y < h * 0.35 and ci > 1:
                        ci = 1
                    if y >= h * 0.7 and d >= 3:
                        ci = 3
                    img.setPixelColor(w - 1 - x if flip else x, y, QColor(COLORS[ci]))
            out.append(img)
    return tuple(out)


def build_sprites() -> list[QImage]:
    """8 frames: mask0, mask0 mirrored, mask1, mask1 mirrored, ..."""
    return [s.copy() for s in _sprites()]


def _put(p: QPainter, sp: QImage, sc: int, x: float, base: int) -> None:
    w, h = sp.width() * sc, sp.height() * sc
    p.drawImage(QRect(js_round(x - w / 2), base - h, w, h), sp)


def draw_flames(p: QPainter, fuel: float, t_ms: float) -> None:
    sprites = _sprites()
    n = len(sprites)
    ratio = fuel / 36.0

    def f(i: int) -> QImage:
        return sprites[(int(math.floor(t_ms / 150)) + i * 3) % n]

    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
    if ratio > 0.65:
        _put(p, f(1), 1, 71, 71)
        _put(p, f(2), 1, 89, 71)
    if ratio > 0.35:
        _put(p, f(0), 2, 80, 72)
    elif ratio > 0.12:
        _put(p, f(0), 1, 80, 71)


def draw_stones(p: QPainter) -> None:
    for x, y in [(64, 70), (68, 73), (74, 75), (83, 75), (89, 73), (93, 70)]:
        px(p, "#4c4a60", x, y, 4, 3)
        px(p, "#6e6c86", x, y, 4, 1)


def draw_logs(p: QPainter) -> None:
    px(p, "#3b2416", 68, 68, 24, 3)
    px(p, "#4f3220", 71, 66, 18, 3)
    px(p, "#2a180e", 68, 68, 2, 3)
    px(p, "#2a180e", 89, 66, 2, 3)


def draw_embers(p: QPainter, fl: float, rng: random.Random) -> None:
    if fl > 0.02:
        for _ in range(6):
            if rng.random() < 0.4 + fl * 0.5:
                c = "#ff7a2a" if rng.random() < 0.5 else "#ffb347"
                x = int(70 + rng.random() * 20)
                y = int(66 + rng.random() * 5)
                px(p, c, x, y)

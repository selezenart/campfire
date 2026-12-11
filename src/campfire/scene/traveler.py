"""The seated traveler (demo:L268-279)."""
from __future__ import annotations

from PySide6.QtGui import QPainter

from . import px


def draw_traveler(p: QPainter, strum: int) -> None:
    px(p, "#4a3020", 40, 71, 20, 4)
    px(p, "#6b4a30", 40, 71, 20, 1)
    px(p, "#8a6a45", 40, 71, 2, 4)
    px(p, "#8a6a45", 58, 71, 2, 4)
    s = 1 if strum > 0 else 0
    px(p, "#2f3d63", 45, 57, 9, 15)
    px(p, "#3d4f7c", 46, 57, 7, 14)
    px(p, "#3d4f7c", 46, 52, 7, 6)
    px(p, "#2f3d63", 45, 53, 1, 4)
    px(p, "#160f1e", 50, 54, 3, 4)
    px(p, "#c99a74", 52, 55, 1, 2)
    px(p, "#4a3426", 52, 68, 8, 3)
    px(p, "#21150e", 59, 68, 3, 5)
    px(p, "#a0612f", 51, 62, 6, 5)
    px(p, "#b8743a", 52, 61, 4, 1)
    px(p, "#3a2214", 53, 63, 2, 2)
    px(p, "#5e3a1e", 57, 63, 10, 1)
    px(p, "#3a2214", 67, 62, 2, 2)
    px(p, "#2f3d63", 49, 61 + s, 3, 3)
    px(p, "#c99a74", 52, 63 + s, 1, 1)
    px(p, "#c99a74", 63, 62, 1, 1)

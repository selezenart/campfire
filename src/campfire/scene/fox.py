"""The fox (demo:L284-304)."""
from __future__ import annotations

import math

from PySide6.QtGui import QPainter

from . import js_round, px

FO, FS, FD, FWH = "#d9692a", "#a84e20", "#24160f", "#efe3d2"


def draw_fox(p: QPainter, fox, t_ms: float) -> None:
    st = fox.s
    if st in ("none", "wait"):
        return
    t = t_ms
    oy = 67
    fx = js_round(fox.x)

    def X(rx: int, w: int) -> int:
        return fx + 16 - rx - w if fox.flip else fx + rx

    def r(c: str, rx: int, ry: int, w: int = 1, h: int = 1) -> None:
        px(p, c, X(rx, w), oy + ry, w, h)

    if st in ("sit", "sniff"):
        tw = 1 if math.sin(t / 500) > 0.9 else 0
        ft = -1 if math.sin(t / 700) > 0.8 else 0
        sn = 1 if st == "sniff" and math.sin(t / 90) > 0 else 0
        r(FO, 1, -tw); r(FO, 3, 0); r(FO, 0, 1, 5, 3); r(FD, 1, 2)
        r(FO, -2, 2 + sn, 2, 2); r(FD, -2, 2 + sn); r(FWH, 0, 3, 2, 1)
        r(FO, 2, 4, 5, 4); r(FWH, 2, 4, 2, 3); r(FD, 2, 7, 1, 2); r(FD, 4, 7, 1, 2)
        r(FO, 6, 7 + ft, 6, 2); r(FWH, 12, 7 + ft, 2, 2)
    elif st == "sleep":
        br = 0 if math.sin(t / 600) > 0 else 1
        r(FO, 1, 4 + br, 8, 1); r(FO, 0, 5 + br, 10, 4 - br); r(FS, 6, 6 + br, 4, 2)
        r(FO, -1, 7, 6, 2); r(FWH, -3, 7, 2, 2); r(FO, 1, 3 + br); r(FO, 3, 3 + br)
        r(FD, 1, 6 + br, 2, 1)
        zy = oy - 1 - (int(t / 450) % 4)
        zx = fx + 3
        px(p, "#c9b8dd", zx, zy, 3, 1)
        px(p, "#c9b8dd", zx + 1, zy + 1)
        px(p, "#c9b8dd", zx, zy + 2, 3, 1)
    else:
        k = int(math.floor(t / 60)) % 2 if st == "flee" else int(math.floor(t / 130)) % 2
        r(FO, 1, 0); r(FO, 3, 0); r(FO, 0, 1, 5, 3); r(FD, 1, 2)
        r(FO, -2, 3, 2, 2); r(FD, -2, 3); r(FWH, 0, 4, 3, 1)
        r(FO, 4, 3, 9, 3); r(FWH, 4, 5, 4, 1)
        for lx in ([5, 9, 12] if k else [6, 8, 11]):
            r(FD, lx, 6, 1, 3)
        r(FO, 13, 2, 3, 2); r(FWH, 16, 1, 2, 2)

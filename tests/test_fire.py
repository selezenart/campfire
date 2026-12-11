from __future__ import annotations

import re
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter

from campfire.scene import fire

DEMO = Path(__file__).resolve().parents[2] / "00_brief/input/campfire-assets/useless-friends-demo.html"
SPRITES = Path(fire.__file__).resolve().parent.parent / "assets" / "sprites"
PALETTE = {"#b3201b", "#f0641e", "#f89a1c", "#fbd44b"}


def test_sprite_files_shape():
    for i in range(4):
        lines = (SPRITES / f"flame_{i}.txt").read_text().splitlines()
        assert len(lines) == 17
        assert all(len(ln) == 13 and set(ln) <= set(".#") for ln in lines)


@pytest.mark.skipif(not DEMO.exists(), reason="demo html absent")
def test_sprites_match_demo():
    m = re.search(r"const FR=\[(.*?)\];", DEMO.read_text(), re.S)
    fr = re.findall(r"'([.#|]+)'", m.group(1))
    assert len(fr) == 4
    for i, s in enumerate(fr):
        assert (SPRITES / f"flame_{i}.txt").read_text().splitlines() == s.split("|")


def test_build_sprites(qapp):
    sp = fire.build_sprites()
    assert len(sp) == 8
    seen = set()
    for i, s in enumerate(sp):
        assert (s.width(), s.height()) == (13, 17)
        for y in range(17):
            for x in range(13):
                c = s.pixelColor(x, y)
                if c.alpha():
                    assert c.alpha() == 255
                    seen.add(c.name())
        if i % 2:
            assert s.flipped(Qt.Orientation.Horizontal) == sp[i - 1]
    assert seen == PALETTE
    base = sp[0]
    assert any(base.pixelColor(x, y).name() == "#fbd44b" for y in range(12, 17) for x in range(13))
    assert any(base.pixelColor(x, y).name() == "#b3201b" for y in range(17) for x in range(13))


def _flames(fuel, t=0.0):
    img = QImage(160, 90, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor(0, 0, 0, 0))
    p = QPainter(img)
    fire.draw_flames(p, fuel, t)
    p.end()
    return img


def _bbox(img, x0=0, x1=160):
    pts = [(x, y) for y in range(90) for x in range(x0, x1) if img.pixelColor(x, y).alpha()]
    return pts


def test_placement_roaring(qapp):
    img = _flames(34)
    assert _bbox(img, 64, 78) and _bbox(img, 82, 96)
    # 2x flame: 26 wide, top at y=38, centre 80
    assert min(y for _, y in _bbox(img, 70, 90)) == 38
    assert img.pixelColor(80, 50).alpha() == 255


def test_placement_cozy_sleepy_embers(qapp):
    img = _flames(20)
    pts = _bbox(img)
    assert min(y for _, y in pts) == 38
    assert min(x for x, _ in pts) >= 67 and max(x for x, _ in pts) < 93
    img = _flames(8)
    pts = _bbox(img)
    assert min(y for _, y in pts) == 54
    assert max(y for _, y in pts) == 70
    assert not _bbox(_flames(2))

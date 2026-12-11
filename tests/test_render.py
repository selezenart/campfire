from __future__ import annotations

import os
import random
import time
from pathlib import Path

import pytest
from PySide6.QtGui import QImage

from campfire.render import render
from campfire.scene.background import background
from campfire.sim import Fox, SimState

GOLD = Path(__file__).parent / "golden"
T_MS = 1234.0

CASES = {
    "roaring": (34.0, "none"),
    "cozy": (20.0, "none"),
    "embers": (2.0, "none"),
    "fox_sit": (20.0, "sit"),
    "fox_sleep": (20.0, "sleep"),
}


def make_state(fuel, fox_s):
    st = SimState(fuel=fuel)
    st.fox = Fox(s=fox_s, x=104.0)
    return st


def _compare(a: QImage, b: QImage) -> float:
    assert a.size() == b.size()
    a = a.convertToFormat(QImage.Format.Format_ARGB32)
    b = b.convertToFormat(QImage.Format.Format_ARGB32)
    bad = 0
    for y in range(a.height()):
        for x in range(a.width()):
            ca, cb = a.pixelColor(x, y), b.pixelColor(x, y)
            if max(abs(ca.red() - cb.red()), abs(ca.green() - cb.green()),
                   abs(ca.blue() - cb.blue()), abs(ca.alpha() - cb.alpha())) > 3:
                bad += 1
    return bad / (a.width() * a.height())


@pytest.mark.parametrize("name", list(CASES))
def test_golden(qapp, name):
    fuel, fs = CASES[name]
    img = render(make_state(fuel, fs), T_MS, random.Random(1))
    path = GOLD / f"{name}.png"
    if os.environ.get("CAMPFIRE_UPDATE_GOLDENS") == "1" or not path.exists():
        GOLD.mkdir(exist_ok=True)
        img.save(str(path))
        if os.environ.get("CAMPFIRE_UPDATE_GOLDENS") != "1":
            pytest.fail(f"golden {name} was missing; generated, rerun")
        return
    assert _compare(img, QImage(str(path))) <= 0.005


def test_sizes(qapp):
    st = make_state(20, "none")
    assert render(st, 0.0, random.Random(1)).size().width() == 160
    assert render(st, 0.0, random.Random(1)).size().height() == 90
    c = render(st, 0.0, random.Random(1), compact=True)
    assert (c.width(), c.height()) == (80, 60)


def test_deterministic(qapp):
    st = make_state(30, "sit")
    a = render(st, 555.0, random.Random(1))
    b = render(st, 555.0, random.Random(1))
    assert bytes(a.constBits()) == bytes(b.constBits())


def test_background_probes(qapp):
    bg = background()
    assert bg.pixelColor(0, 0).name() == "#07061c"
    assert bg.pixelColor(132, 15).name() == "#f2e9c4"
    assert bg.pixelColor(80, 77).name() == "#271e1b"


def test_render_speed(qapp):
    st = make_state(30, "sit")
    rng = random.Random(1)
    render(st, 0.0, rng)
    ts = []
    for i in range(50):
        t0 = time.perf_counter()
        render(st, i * 55.0, rng)
        ts.append(time.perf_counter() - t0)
    ts.sort()
    assert ts[25] < 0.005

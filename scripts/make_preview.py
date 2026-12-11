"""Render docs/preview.png (2x, cozy, fox sitting) and docs/frames/*.png (36 frames).

Makes docs/preview.gif only when ffmpeg is on PATH.
"""
from __future__ import annotations

import os
import random
import shutil
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from campfire import sim  # noqa: E402
from campfire.render import render  # noqa: E402


def main() -> int:
    app = QGuiApplication.instance() or QGuiApplication([])
    docs = ROOT / "docs"
    frames = docs / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    rng = random.Random(7)
    tuning = sim.Tuning()
    state = sim.SimState(fuel=20.0)
    state.fox.s, state.fox.x = "sit", 104.0
    state.fox.until = 1e9
    for i in range(36):
        sim.step(state, 1 / 18, 0.0, rng, tuning)
        state.fuel = 20.0
        state.fox.s, state.fox.x = "sit", 104.0
        state.fox.until = 1e9
        if i % 12 == 5:
            sim.trigger_strum(state)
        t_ms = 1234.0 + i * 55.0
        img = render(state, t_ms, rng)
        img.scaled(img.width() * 2, img.height() * 2, Qt.AspectRatioMode.IgnoreAspectRatio,
                   Qt.TransformationMode.FastTransformation).save(str(frames / f"frame_{i:02d}.png"))
        if i == 18:
            img.scaled(img.width() * 2, img.height() * 2, Qt.AspectRatioMode.IgnoreAspectRatio,
                       Qt.TransformationMode.FastTransformation).save(str(docs / "preview.png"))
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        subprocess.run([ffmpeg, "-y", "-framerate", "18", "-i", str(frames / "frame_%02d.png"),
                        "-vf", "split[a][b];[a]palettegen[p];[b][p]paletteuse", "-loop", "0",
                        str(docs / "preview.gif")], check=False)
    else:
        print("ffmpeg not found: skipping docs/preview.gif (record manually)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

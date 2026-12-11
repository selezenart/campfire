#!/usr/bin/env python3
"""Optional: normalise the mp3 assets (mono, 96 kbps, loudnorm) into a separate dir.

Never touches the source files. Needs ffmpeg; without it prints a notice and exits 0.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

DEFAULT_SRC = Path(__file__).resolve().parent.parent / "src" / "campfire" / "assets" / "sounds"


def ffmpeg_commands(src: Path, out: Path) -> list[list[str]]:
    """One ffmpeg command per mp3 in `src`, writing to the same name in `out`."""
    src, out = Path(src), Path(out)
    return [
        ["ffmpeg", "-y", "-i", str(f), "-ac", "1", "-b:a", "96k",
         "-af", "loudnorm", str(out / f.name)]
        for f in sorted(src.glob("*.mp3"))
    ]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--src", type=Path, default=DEFAULT_SRC)
    p.add_argument("--out", type=Path, default=Path("prepared_audio"))
    p.add_argument("--dry-run", action="store_true", help="print commands only")
    a = p.parse_args(argv)
    if Path(a.src).resolve() == Path(a.out).resolve():
        print("error: --out must differ from --src (sources are never overwritten)", file=sys.stderr)
        return 2
    cmds = ffmpeg_commands(a.src, a.out)
    if a.dry_run:
        for c in cmds:
            print(" ".join(c))
        return 0
    if shutil.which("ffmpeg") is None:
        print("ffmpeg not found: skipping audio preparation (optional; the app runs without it).")
        return 0
    a.out.mkdir(parents=True, exist_ok=True)
    for c in cmds:
        r = subprocess.run(c)
        if r.returncode:
            return r.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())

from pathlib import Path

from campfire.credits import CREDITS

ASSETS = Path(__file__).resolve().parent.parent / "ASSETS.md"
README = Path(__file__).resolve().parent.parent / "README.md"


def _rows():
    rows = []
    for line in ASSETS.read_text(encoding="utf-8").splitlines():
        if line.startswith("|") and ".mp3" in line:
            rows.append([c.strip().replace("**", "") for c in line.strip().strip("|").split("|")])
    return rows


def test_seven_files():
    assert len(CREDITS) == 7
    assert len({c.file for c in CREDITS}) == 7


def test_assets_matches_credits():
    rows = _rows()
    assert len(rows) == len(CREDITS)
    for row, c in zip(rows, CREDITS):
        assert row == [c.file, c.source, c.license]


def test_readme_sections():
    t = README.read_text(encoding="utf-8")
    for h in ("## Install", "## Usage", "## Platform notes", "## Audio and asset licenses",
              "## Configuration", "Wayland", "MIT license covers the code only"):
        assert h in t

# Build: pyinstaller --noconfirm packaging/campfire.spec   (run from the repo root)
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
ASSETS = ROOT / "src" / "campfire" / "assets"
# Only redistributable sounds: never bundle the Pixabay tracks, even if present locally.
SOUNDS = ["campfire-guitar", "picking-guitar", "guitar-slice", "fire-beach", "fire-night"]

datas = [(str(ASSETS / "sounds" / f"{n}.mp3"), "campfire/assets/sounds") for n in SOUNDS]
datas += [(str(p), "campfire/assets/sprites") for p in (ASSETS / "sprites").glob("*.txt")]
datas += [(str(ROOT / n), "licenses") for n in ("LICENSE", "ASSETS.md", "packaging/THIRD_PARTY.md")]

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    hiddenimports=["campfire.idle.macos", "campfire.idle.x11", "campfire.idle.windows",
                   "campfire.idle.fallback"],
    excludes=["tkinter", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtWebEngineCore"],
)
pyz = PYZ(a.pure)
icon = str(ROOT / "packaging" / "icon.png")
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="campfire", console=False, icon=icon)
coll = COLLECT(exe, a.binaries, a.datas, name="campfire")
if sys.platform == "darwin":
    app = BUNDLE(coll, name="Campfire.app", icon=icon,
                 bundle_identifier="io.github.selezenart.campfire", version="0.1.0",
                 info_plist={"NSHighResolutionCapable": True, "LSMinimumSystemVersion": "14.4"})

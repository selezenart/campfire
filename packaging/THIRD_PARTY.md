# Third-party software in the standalone builds

- **Qt 6 and PySide6** (The Qt Company): LGPL v3. Source: https://download.qt.io/official_releases/
- **FFmpeg** (as shipped with Qt Multimedia): LGPL v2.1 or later. Source: https://ffmpeg.org/download.html
- **NumPy**: BSD 3-Clause. https://numpy.org
- **Python**: PSF License. https://www.python.org
- **PyInstaller bootloader**: GPL v2 with an exception that allows any license for the bundled app.

Qt, PySide6 and FFmpeg are separate shared libraries in this folder and can be replaced with your
own builds. License texts: https://www.gnu.org/licenses/lgpl-3.0.html and
https://www.gnu.org/licenses/old-licenses/lgpl-2.1.html

campfire's own code is MIT (`LICENSE`). Sounds: `ASSETS.md`.

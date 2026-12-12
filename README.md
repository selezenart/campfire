# campfire

A small PySide6 corner widget: a pixel campfire with a traveler and a fox, looping fire and
guitar audio, and a fire that burns down to embers while your computer is idle and
comes back when you return.

![preview](docs/preview.gif)

## Install

```
pipx install .
campfire
```

Requires Python 3.9+ (PySide6, numpy).

## Usage

The scene sits frameless and always on top in a screen corner (bottom-right by default).
Hover it for the control strip; right-click for the menu (corner, size 1x/2x/3x, compact mode,
fire sound, guitar track, volume, always on top, About and credits, Quit).
Adding a log or poking the fire feeds it; the fox visits, stays, sleeps or flees depending
on how big the fire is. Mute, volume, corner, size and track are remembered across restarts.

## Platform notes

- **macOS**: idle time comes from the system HID idle counter (no extra permission needed).
- **Linux sound**: Qt needs `libva2`, `libva-drm2` and `libpulse0`. Without them campfire runs silently.
- **Linux X11**: idle time via the XScreenSaver extension (`libXss`) or `xprintidle` if present.
- **Wayland**: there is no portable system idle API. The fire reacts only to activity over the
  widget itself, so it will burn down even if you are busy elsewhere.
- **Windows**: idle time via `GetLastInputInfo` (native Windows, not WSL).
- **No audio device**: the widget runs silently; nothing fails.

## Audio and asset licenses

The MIT license covers the code only. The audio files have their own licenses, listed in
[ASSETS.md](ASSETS.md) and shown in the About dialog. Notably `fire-beach.mp3` is CC BY-NC 4.0
(non-commercial only) and `picking-guitar.mp3` is CC BY 3.0 (credit required).

The two Pixabay guitar tracks (`relaxing-by-the-campfire.mp3`, `epitaph-for-an-outlaw.mp3`) are
**not in this repo**: the Pixabay license doesn't allow redistributing the files on their own.
Download them yourself per `scripts/fetch_assets.md` and drop them into
`src/campfire/assets/sounds/` before installing. Without them campfire still runs; those two
tracks are skipped and shown as "(not installed)" in the Guitar menu. Optional pre-processing: `scripts/prepare_audio.py` (needs ffmpeg).

## Configuration

Settings live in `config.toml` (and fuel in `state.toml`) in:

- macOS and Linux: `$XDG_CONFIG_HOME/campfire/` or `~/.config/campfire/`
- Windows: `%APPDATA%\campfire\`
- Override with `CAMPFIRE_CONFIG_DIR`.

Fire timing: `[fire] idle_to_embers_s` (default 600) and `recover_s` (default 20).

## License

Code: MIT (`LICENSE`). Audio: see ASSETS.md.

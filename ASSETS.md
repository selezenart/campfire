# Assets and licenses

The code is MIT (see `LICENSE`). The audio files have their own licenses, listed here.

| File | Source | License |
| --- | --- | --- |
| relaxing-by-the-campfire.mp3 | Pixabay, harumachimusic, "Relaxing by the Campfire" | Pixabay Content License |
| epitaph-for-an-outlaw.mp3 | Pixabay, tokyorifft, "Epitaph for an Outlaw (solo guitar)" | Pixabay Content License |
| campfire-guitar.mp3 | freesound.org/s/670001, ImmergoMedia | CC0 |
| picking-guitar.mp3 | freesound.org/s/320800, ajubamusic | CC BY 3.0: credit required |
| guitar-slice.mp3 | freesound.org/s/800706, CVLTIV8R | CC0 |
| fire-beach.mp3 | freesound.org/s/113510, SoundIntervention | CC BY-NC 4.0: credit, **non-commercial only** |
| fire-night.mp3 | freesound.org/s/543657, danielcascales | CC0 |

## Notes

- **CC BY-NC (`fire-beach.mp3`)**: the app can never be sold or used commercially while it
  includes this file. It is the default fire sound; replace it with a CC0 fire recording
  (for example `fire-night.mp3`) if that matters.
- **CC BY 3.0 (`picking-guitar.mp3`)**: credit to ajubamusic is required; the About dialog shows it.
- **Pixabay Content License**: the license doesn't allow redistributing the files on their own, so
  the two Pixabay tracks are not in this repository (gitignored). Fetch them per
  `scripts/fetch_assets.md`; campfire runs without them.

## Generated sounds (no recording)

The extra fire cracks (`log`, `log_thunk`, `poke`) and the fox sounds (`yip`, `sniff`, `gekker`,
`bark1`, `bark2`) are not recordings. They are synthesised at runtime by `src/campfire/sfx.py` and
cached as WAV files on the user's machine. They are part of the code and covered by its MIT
license; no third-party audio is involved.

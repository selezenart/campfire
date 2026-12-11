# Fetching the audio assets

Put the files in `src/campfire/assets/sounds/`. Licenses: see `ASSETS.md`.

The five freesound files ship in the repo. The two Pixabay tracks do **not** (the Pixabay license
doesn't allow redistributing the files on their own), so fetch them yourself, then reinstall
(`pipx install --force .`). They are gitignored, so they won't be committed by accident.
campfire runs without them and skips those two tracks.

| File | Where |
| --- | --- |
| relaxing-by-the-campfire.mp3 | Pixabay (https://pixabay.com/music/), search "Relaxing by the Campfire", harumachimusic |
| epitaph-for-an-outlaw.mp3 | Pixabay (https://pixabay.com/music/), search "Epitaph for an Outlaw", tokyorifft |
| campfire-guitar.mp3 | https://freesound.org/s/670001/ |
| picking-guitar.mp3 | https://freesound.org/s/320800/ |
| guitar-slice.mp3 | https://freesound.org/s/800706/ |
| fire-beach.mp3 | https://freesound.org/s/113510/ |
| fire-night.mp3 | https://freesound.org/s/543657/ |

Freesound downloads need a free account. Save the preview mp3 or the original and name it as above.

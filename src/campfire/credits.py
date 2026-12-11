"""Audio credits: single source for the About dialog and the ASSETS.md check."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Credit:
    file: str
    title: str
    author: str
    source_url: str
    license: str
    notes: str = ""

    @property
    def source(self) -> str:
        """Source cell as written in ASSETS.md / SOW section 6."""
        if self.title:
            return f'Pixabay, {self.author}, "{self.title}"'
        return f"{self.source_url}, {self.author}"


PIXABAY = "Pixabay Content License"

CREDITS: list[Credit] = [
    Credit("relaxing-by-the-campfire.mp3", "Relaxing by the Campfire", "harumachimusic",
           "https://pixabay.com", PIXABAY),
    Credit("epitaph-for-an-outlaw.mp3", "Epitaph for an Outlaw (solo guitar)", "tokyorifft",
           "https://pixabay.com", PIXABAY),
    Credit("campfire-guitar.mp3", "", "ImmergoMedia", "freesound.org/s/670001", "CC0"),
    Credit("picking-guitar.mp3", "", "ajubamusic", "freesound.org/s/320800",
           "CC BY 3.0: credit required", "Attribution required."),
    Credit("guitar-slice.mp3", "", "CVLTIV8R", "freesound.org/s/800706", "CC0"),
    Credit("fire-beach.mp3", "", "SoundIntervention", "freesound.org/s/113510",
           "CC BY-NC 4.0: credit, non-commercial only",
           "Non-commercial only; swap for a CC0 fire recording to use commercially."),
    Credit("fire-night.mp3", "", "danielcascales", "freesound.org/s/543657", "CC0"),
]

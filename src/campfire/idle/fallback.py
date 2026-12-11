"""Fallback idle backend: time since the last widget/app activity."""
from __future__ import annotations

import time
from typing import Callable


class FallbackBackend:
    name = "widget-activity"

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._last = clock()

    def note_activity(self) -> None:
        self._last = self._clock()

    def seconds(self) -> float:
        return max(0.0, self._clock() - self._last)


# Shared instance fed by idle.note_activity().
shared = FallbackBackend()


def seconds() -> float:
    return shared.seconds()


def note_activity() -> None:
    shared.note_activity()

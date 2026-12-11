"""Procedural one-shot sound effects (pure numpy, no Qt).

Only short transients live here: wood clicks and pops, a short log thud, and
the fox voices. There is deliberately no fire bed and no low-frequency noise:
the fire itself is a real recording (see audio.py).

Generators return mono float64 arrays in [-1, 1]. ``pan_stereo`` turns one
into a stereo int16 array and ``to_wav_bytes`` into a WAV file.
"""
from __future__ import annotations

import io
import math
import random
import wave

import numpy as np

SR = 22050

# demo pops[]: noise bursts, lengths in seconds (demo:L353)
_SMALL = (0.0004, 0.0008, 0.0015, 0.003)
_BIG = (0.008, 0.014)
_SNIFF_POP = 0.014


def _biquad(x: np.ndarray, b: tuple, a: tuple) -> np.ndarray:
    """Direct form I biquad. b=(b0,b1,b2), a=(1,a1,a2)."""
    y = np.zeros(len(x))
    x1 = x2 = y1 = y2 = 0.0
    b0, b1, b2 = b
    _, a1, a2 = a
    for i in range(len(x)):
        xi = float(x[i])
        yi = b0 * xi + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        y[i] = yi
        x2, x1 = x1, xi
        y2, y1 = y1, yi
    return y


def highpass(x: np.ndarray, freq: float, sr: int = SR, q: float = 0.7071) -> np.ndarray:
    """2nd-order Butterworth-style highpass."""
    w = 2 * math.pi * min(freq, sr * 0.45) / sr
    alpha = math.sin(w) / (2 * q)
    c = math.cos(w)
    a0 = 1 + alpha
    b = ((1 + c) / 2 / a0, -(1 + c) / a0, (1 + c) / 2 / a0)
    a = (1.0, -2 * c / a0, (1 - alpha) / a0)
    return _biquad(x, b, a)


def bandpass(x: np.ndarray, freq: float, q: float, sr: int = SR) -> np.ndarray:
    w = 2 * math.pi * freq / sr
    alpha = math.sin(w) / (2 * q)
    c = math.cos(w)
    a0 = 1 + alpha
    b = (alpha / a0, 0.0, -alpha / a0)
    a = (1.0, -2 * c / a0, (1 - alpha) / a0)
    return _biquad(x, b, a)


def _np_rng(rng: random.Random) -> np.random.Generator:
    return np.random.default_rng(rng.getrandbits(63))


def _noise_pop(n: int, rng: random.Random) -> np.ndarray:
    g = _np_rng(rng)
    i = np.arange(n)
    return (g.random(n) * 2 - 1) * np.exp(-i / (n * 0.3))


def click(rng: random.Random, big: bool) -> np.ndarray:
    """One crackle (demo pop()): short noise burst, highpassed.

    Small: 0.4-3 ms burst, highpass 700-2200 Hz. Big: 8-14 ms, 300-800 Hz.
    Cascaded highpass keeps energy below ~200 Hz negligible.
    """
    length = rng.choice(_BIG if big else _SMALL)
    n = max(8, int(SR * length))
    x = _noise_pop(n, rng)
    f = rng.uniform(300, 800) if big else rng.uniform(700, 2200)
    # pad so the filter tail rings out instead of being cut
    x = np.concatenate([x, np.zeros(int(SR * 0.004))])
    x = highpass(highpass(x, f), f)
    r = rng.random()
    gain = (0.45 + r * 0.45) if big else (0.04 + r ** 3 * 0.7)
    return np.clip(x * gain * 2.0, -1.0, 1.0)


def burst(n: int, rng: random.Random) -> np.ndarray:
    """n clicks spaced 4-54 ms apart, every 4th a big one (demo:L370)."""
    t = 0.0
    parts = []
    for i in range(n):
        parts.append((int(t * SR), click(rng, i % 4 == 3)))
        t += 0.004 + rng.random() * 0.05
    total = max(s + len(c) for s, c in parts) if parts else 1
    out = np.zeros(total)
    for s, c in parts:
        out[s:s + len(c)] += c
    return np.clip(out, -1.0, 1.0)


def thunk() -> np.ndarray:
    """Short log thud (demo:L371): sine sweep 110 -> 55 Hz over 0.2 s, decay over 0.3 s.

    Under 0.35 s long: a one-shot thump, not a low-frequency bed.
    """
    n = int(SR * 0.3)
    t = np.arange(n) / SR
    f = np.where(t < 0.2, 110.0 * (0.5 ** (t / 0.2)), 55.0)
    phase = 2 * np.pi * np.cumsum(f) / SR
    env = 0.5 * np.exp(np.log(0.001 / 0.5) * t / 0.3)
    fade = np.minimum(1.0, (n - np.arange(n)) / (SR * 0.01))
    return np.sin(phase) * env * fade


def voice(f0: float, f1: float, dur: float, amp: float, rng: random.Random) -> np.ndarray:
    """Fox voice: sawtooth exp sweep + noise, bandpass 1500 Hz Q 1.4 (demo:L372)."""
    n = max(8, int(SR * dur))
    t = np.arange(n) / SR
    f = f0 * (f1 / f0) ** (t / dur)
    phase = np.cumsum(f) / SR
    saw = 2 * (phase % 1.0) - 1
    noise = np.zeros(n)
    m = min(n, int(SR * _SNIFF_POP))  # demo feeds one 14 ms noise pop (pops[5])
    noise[:m] = _noise_pop(m, rng)
    x = saw + noise * amp * 0.8
    y = bandpass(x, 1500.0, 1.4)
    floor = 0.0001
    att = int(SR * 0.012)
    env = np.empty(n)
    k = np.arange(n)
    up = k < att
    env[up] = floor * (amp / floor) ** (k[up] / max(att, 1))
    env[~up] = amp * (floor / amp) ** ((k[~up] - att) / max(n - att, 1))
    return y * env


def _mix(parts: list[tuple[float, np.ndarray]]) -> np.ndarray:
    total = max(int(s * SR) + len(a) for s, a in parts)
    out = np.zeros(total)
    for s, a in parts:
        i = int(s * SR)
        out[i:i + len(a)] += a
    return out


def bark(n: int, rng: random.Random) -> np.ndarray:
    parts = []
    t = 0.0
    for _ in range(n):
        parts.append((t, voice(950, 520, 0.16, 0.35, rng)))
        parts.append((t, voice(1900, 1040, 0.12, 0.08, rng)))
        t += 0.32 + rng.random() * 0.12
    return np.clip(_mix(parts), -1.0, 1.0)


def yip(rng: random.Random) -> np.ndarray:
    return np.clip(_mix([(0.0, voice(1250, 780, 0.09, 0.22, rng)),
                         (0.16, voice(1300, 820, 0.08, 0.18, rng))]), -1.0, 1.0)


def gekker(a: float, rng: random.Random) -> np.ndarray:
    parts = []
    t = 0.0
    for i in range(12):
        parts.append((t, voice(700 + rng.random() * 120, 520, 0.035, a * 0.25 * (1 - i / 14), rng)))
        t += 0.05 + rng.random() * 0.015
    return np.clip(_mix(parts), -1.0, 1.0)


def sniff(rng: random.Random) -> np.ndarray:
    parts = []
    for i in range(3):
        n = int(SR * _SNIFF_POP * 2)  # playbackRate 0.5 doubles the burst length
        x = highpass(_noise_pop(n, rng), 2500.0) * 0.15
        parts.append((i * 0.16, x))
    return np.clip(_mix(parts), -1.0, 1.0)


def pan_stereo(mono: np.ndarray, pan: float) -> np.ndarray:
    """Equal-power pan of a mono float array in [-1, 1] -> (N, 2) int16.

    pan=-1 is hard left (right channel silent), +1 hard right (left silent).
    """
    p = max(-1.0, min(1.0, float(pan)))
    ang = (p + 1.0) * math.pi / 4.0
    gl, gr = math.cos(ang), math.sin(ang)
    m = np.clip(np.nan_to_num(np.asarray(mono, dtype=np.float64)), -1.0, 1.0)
    out = np.empty((len(m), 2), dtype=np.int16)
    out[:, 0] = np.rint(m * gl * 32767.0).astype(np.int16)
    out[:, 1] = np.rint(m * gr * 32767.0).astype(np.int16)
    return out


def to_wav_bytes(samples: np.ndarray, sr: int = SR) -> bytes:
    """Serialise (N, 2) or (N,) int16 samples to a WAV file in memory."""
    a = np.asarray(samples)
    if a.dtype != np.int16:
        a = np.clip(np.rint(a), -32768, 32767).astype(np.int16)
    channels = 1 if a.ndim == 1 else a.shape[1]
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(a.tobytes())
    return buf.getvalue()


# ---- named sounds used by the engine -------------------------------------

CLICK_SOUNDS = ("log", "log_thunk", "poke")
FOX_SOUNDS = ("yip", "sniff", "gekker", "bark1", "bark2")
PAN_STEPS = (-1.0, -0.5, 0.0, 0.5, 1.0)
VARIANTS = 3


def quantise_pan(pan: float) -> float:
    """Snap to the nearest of {-1, -0.5, 0, 0.5, 1}."""
    p = max(-1.0, min(1.0, float(pan)))
    return min(PAN_STEPS, key=lambda s: abs(s - p))


def synth(name: str, variant: int = 0) -> np.ndarray:
    """Mono float sound for a sim sound name; fixed seed per (name, variant)."""
    rng = random.Random(f"{name}:{variant}")
    if name == "log":
        return _mix([(0.0, thunk() * 0.7), (0.0, burst(5, rng) * 0.7)])
    if name == "log_thunk":
        return thunk()
    if name == "poke":
        return burst(9, rng)
    if name == "yip":
        return yip(rng)
    if name == "sniff":
        return sniff(rng)
    if name == "gekker":
        return gekker(1.0, rng)
    if name == "bark1":
        return bark(1, rng)
    if name == "bark2":
        return bark(2, rng)
    raise KeyError(name)


def render(name: str, variant: int = 0, pan: float = 0.0) -> bytes:
    """WAV bytes (stereo int16, SR) for a named sound, panned."""
    return to_wav_bytes(pan_stereo(synth(name, variant), quantise_pan(pan)))

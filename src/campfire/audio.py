"""Audio engine: real recorded fire + guitar loops, procedural one-shots.

Short loops (fire, campfire guitar, picking loops) are decoded once with
QAudioDecoder, cut and cross-faded in numpy (``loopify``), cached as WAV and
played by an infinite-loop QSoundEffect: in memory and sample exact, so the
picking loops stay on the beat. Long tracks stream through two QMediaPlayers
with an equal-power cross-fade. With no output device (or CAMPFIRE_NO_AUDIO=1)
the engine runs muted and every method is a safe no-op.
"""
from __future__ import annotations

import math
import os
import sys
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

import numpy as np
from PySide6.QtCore import QObject, QThread, QTimer, QUrl, Signal, Slot

try:  # QtMultimedia can be missing on stripped installs
    from PySide6.QtMultimedia import (QAudioDecoder, QAudioFormat, QAudioOutput,
                                      QMediaDevices, QMediaPlayer, QSoundEffect)
    HAVE_MM = True
except Exception as _e:  # pragma: no cover
    HAVE_MM = False
    print(f"campfire: no sound, Qt Multimedia could not load ({_e})")

from . import sfx

# ---- constants (design §7) -------------------------------------------------


@dataclass(frozen=True)
class TrackSpec:
    name: str
    file: str
    start: float
    end: Optional[float]
    xfade: float
    gain: float
    mode: str  # "pcm" | "stream"


GUITAR_TRACKS = [
    TrackSpec("Campfire guitar", "campfire-guitar.mp3", 0.64, None, 1.0, 0.8, "pcm"),
    *[TrackSpec(f"Picking loop {i + 1} of 6", "picking-guitar.mp3", 12.0 * i,
                12.0 * i + 9.6, 0.0, 0.8, "pcm") for i in range(6)],
    TrackSpec("Relaxing by the campfire", "relaxing-by-the-campfire.mp3", 0.0, 164.2, 2.0, 1.2, "stream"),
    TrackSpec("Epitaph for an outlaw", "epitaph-for-an-outlaw.mp3", 0.33, 290.6, 2.0, 1.6, "stream"),
]
FIRE_SOUNDS = {
    "beach": TrackSpec("beach planks", "fire-beach.mp3", 0.0, None, 1.5, 1.0, "pcm"),
    "night": TrackSpec("night with birds", "fire-night.mp3", 0.0, None, 1.5, 1.0, "pcm"),
}
SLICE_FILE = "guitar-slice.mp3"
SLICE_DELAY_S = 0.9
GUITAR_BUS = 0.6
MASTER = 0.9
BEAT_S = 0.6          # steady-beat strum interval (100 bpm)
REFRACTORY_S = 0.15
HOP_S = 0.05
DEFAULT_SR = 44100  # placeholder only; decoding uses the file's native rate
FIRE_TAU_S = 0.4

# ---- pure helpers ----------------------------------------------------------


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


def loopify(samples: np.ndarray, sr: int, start: float, xfade: float,
            end: Optional[float] = None) -> np.ndarray:
    """Port of demo loopify(): cut [start, end), cross-fade tail into head.

    Output length is L - n (L = segment length, n = cross-fade length). The
    first n output samples blend the head (fading in) with the tail (fading
    out), so the end -> start join is continuous. xfade 0 is a hard cut.
    """
    d = np.asarray(samples)
    total = d.shape[0]
    a = int(round(start * sr))
    n = int(round(xfade * sr))
    stop = total if end is None else min(total, int(round(end * sr)))
    length = stop - a
    if length <= n or length <= 0:
        raise ValueError("segment shorter than cross-fade")
    if n == 0:
        return d[a:a + length].copy()
    out = d[a:a + length - n].copy()   # same dtype: no full-size float copy
    ramp = (np.arange(n) / n).astype(np.float32)
    if d.ndim == 2:
        ramp = ramp[:, None]
    head = (d[a:a + n].astype(np.float32) * ramp
            + d[a + length - n:a + length].astype(np.float32) * (1.0 - ramp))
    if np.issubdtype(d.dtype, np.integer):
        info = np.iinfo(d.dtype)
        out[:n] = np.clip(np.rint(head), info.min, info.max).astype(d.dtype)
    else:
        out[:n] = head.astype(d.dtype)
    return out


def loop_length(spec: TrackSpec, duration_s: float) -> float:
    """Seconds of one loop iteration (pcm: end-start-xfade)."""
    end = duration_s if spec.end is None else min(spec.end, duration_s)
    return max(0.0, end - spec.start - spec.xfade)


def crossfade_gains(k: float) -> tuple[float, float]:
    """Equal-power (out, in) gains for progress k in [0, 1]."""
    k = _clamp(k)
    return math.cos(k * math.pi / 2), math.sin(k * math.pi / 2)


def xfade_due(pos_s: float, end_s: float, xfade_s: float) -> bool:
    """True once the active player reached end - xfade."""
    return pos_s >= end_s - xfade_s


def wrap_position(elapsed_s: float, loop_len: float) -> float:
    if loop_len <= 0:
        return 0.0
    return elapsed_s % loop_len


def fire_volume(fl: float, volume: float, muted: bool = False) -> float:
    """Target fire gain: (0.15 + 0.85*fl) * MASTER * volume; 0 when muted."""
    if muted:
        return 0.0
    return _clamp((0.15 + 0.85 * _clamp(fl)) * MASTER * _clamp(volume))


def guitar_volume(spec: TrackSpec, volume: float, muted: bool = False) -> float:
    if muted:
        return 0.0
    return _clamp(spec.gain * GUITAR_BUS * MASTER * _clamp(volume))


def smooth(cur: float, target: float, dt: float, tau: float = FIRE_TAU_S) -> float:
    return target + (cur - target) * math.exp(-max(dt, 0.0) / tau)


def rms_envelope(mono: np.ndarray, sr: int, hop_s: float = HOP_S) -> np.ndarray:
    hop = max(1, int(round(sr * hop_s)))
    n = len(mono) // hop
    if n == 0:
        return np.zeros(0)
    x = np.asarray(mono[:n * hop], dtype=np.float64).reshape(n, hop)
    return np.sqrt((x * x).mean(axis=1))


def detect_onsets(rms: np.ndarray, hop_s: float = HOP_S,
                  refractory_s: float = REFRACTORY_S) -> np.ndarray:
    """Demo:L389 rule with a refractory: r>0.01 and r>avg*1.35; avg=avg*.8+r*.2."""
    out: list[float] = []
    avg = 0.0
    last = -1e9
    for i, r in enumerate(rms):
        r = float(r)
        t = i * hop_s
        if r > 0.01 and r > avg * 1.35 and t - last >= refractory_s - 1e-9:
            out.append(t)
            last = t
        avg = avg * 0.8 + r * 0.2
    return np.asarray(out, dtype=np.float64)


def onsets_between(onsets: np.ndarray, last: float, pos: float,
                   lo: float, hi: float) -> bool:
    """Any onset in (last, pos], wrapping over [lo, hi) when pos < last."""
    if len(onsets) == 0:
        return False
    if pos >= last:
        return bool(np.any((onsets > last) & (onsets <= pos)))
    return bool(np.any((onsets > last) & (onsets <= hi)) or np.any((onsets >= lo) & (onsets <= pos)))


class RmsAccumulator:
    """Streaming RMS: feed mono float chunks, keep only one value per hop."""

    def __init__(self, sr: int, hop_s: float = HOP_S):
        self.hop = max(1, int(round(sr * hop_s)))
        self._carry = np.zeros(0)
        self._out: list[np.ndarray] = []

    def feed(self, mono: np.ndarray) -> None:
        x = np.concatenate([self._carry, np.asarray(mono, dtype=np.float64)])
        n = len(x) // self.hop
        if n:
            self._out.append(rms_envelope(x[:n * self.hop], self.hop, 1.0))
        self._carry = x[n * self.hop:]

    def result(self) -> np.ndarray:
        return np.concatenate(self._out) if self._out else np.zeros(0)


ONSET_CHUNK = 1 << 16


def onsets_from_frames(frames: np.ndarray, sr: int) -> np.ndarray:
    """Onsets of an int16 (N, ch) array, computed in chunks (no full float copy)."""
    acc = RmsAccumulator(sr)
    for i in range(0, len(frames), ONSET_CHUNK):
        c = frames[i:i + ONSET_CHUNK].astype(np.float32)
        acc.feed((c.mean(axis=1) if c.ndim == 2 else c) / 32768.0)
    return detect_onsets(acc.result())


def wav_info(path: Path) -> tuple[int, int]:
    """(frames, sample rate) from the WAV header only."""
    with wave.open(str(path), "rb") as w:
        return w.getnframes(), w.getframerate()


# ---- decoding --------------------------------------------------------------


@dataclass
class DecodeResult:
    key: str
    ok: bool
    pcm: Optional[np.ndarray] = None   # (N, 2) int16, only when keep_pcm
    sr: int = DEFAULT_SR
    rms: Optional[np.ndarray] = None
    error: str = ""
    wav: Optional[str] = None          # loop job: cached WAV path
    loop_len: float = 0.0              # loop job: seconds
    onsets: Optional[np.ndarray] = None


class Decoder(QObject):
    """One QAudioDecoder pass over a file. Create it in the thread that runs it."""
    finished_with = Signal(object)  # DecodeResult

    def __init__(self, key: str, path: str, keep_pcm: bool, parent=None, job=None):
        super().__init__(parent)
        self.key, self.keep_pcm, self.job = key, keep_pcm, job
        self._chunks: list[np.ndarray] = []
        self._sr = DEFAULT_SR
        self._acc: Optional[RmsAccumulator] = None
        self._bad_format = False
        self._done = False
        self._dec = QAudioDecoder(self)
        fmt = QAudioFormat()
        # no sample rate: decode at the file's native rate (the 24 kHz loops
        # would otherwise be upsampled to 44.1 kHz and use twice the memory)
        fmt.setChannelCount(2)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        self._dec.setAudioFormat(fmt)
        self._dec.setSource(QUrl.fromLocalFile(path))
        self._dec.bufferReady.connect(self._on_buffer)
        self._dec.finished.connect(self._on_finished)
        self._dec.error.connect(self._on_error)

    def start(self) -> None:
        self._dec.start()

    def _on_buffer(self) -> None:
        buf = self._dec.read()
        if not buf.isValid():
            return
        f = buf.format()
        fmt = f.sampleFormat()
        SF = QAudioFormat.SampleFormat
        data = buf.constData()
        if fmt == SF.Int16:
            raw = np.frombuffer(data, dtype=np.int16)
        elif fmt == SF.Float:
            raw = np.clip(np.frombuffer(data, dtype=np.float32) * 32767.0,
                          -32768, 32767).astype(np.int16)
        elif fmt == SF.Int32:
            raw = (np.frombuffer(data, dtype=np.int32) >> 16).astype(np.int16)
        elif fmt == SF.UInt8:
            raw = ((np.frombuffer(data, dtype=np.uint8).astype(np.int16) - 128) << 8).astype(np.int16)
        else:
            self._bad_format = True
            return
        if f.sampleRate() > 0:
            self._sr = f.sampleRate()
        ch = max(1, f.channelCount())
        frames = raw[:(len(raw) // ch) * ch].reshape(-1, ch)
        if ch == 1:
            frames = np.repeat(frames, 2, axis=1)
        elif ch > 2:
            frames = frames[:, :2]
        if self.keep_pcm:
            self._chunks.append(frames.copy())
        if self.job is None:  # loop jobs compute onsets from the final loop instead
            if self._acc is None:
                self._acc = RmsAccumulator(self._sr)
            self._acc.feed(frames.astype(np.float32).mean(axis=1) / 32768.0)

    def _finish(self, res: DecodeResult) -> None:
        if self._done:
            return
        self._done = True
        self.finished_with.emit(res)

    def _on_finished(self) -> None:
        if self._bad_format:
            self._finish(DecodeResult(self.key, False, error="unsupported sample format"))
            return
        pcm = np.concatenate(self._chunks) if (self.keep_pcm and self._chunks) else None
        self._chunks = []
        if self.keep_pcm and pcm is None:
            self._finish(DecodeResult(self.key, False, error="no samples decoded"))
            return
        rms = self._acc.result() if self._acc is not None else None
        if self.job is not None and pcm is not None:
            # loopify + WAV write + onsets run here, in the worker thread
            try:
                self._finish(run_loop_job(self.key, pcm, self._sr, self.job))
            except Exception as e:  # noqa: BLE001
                self._finish(DecodeResult(self.key, False, error=str(e)))
            return
        self._finish(DecodeResult(self.key, True, pcm, self._sr, rms))

    def _on_error(self, *args) -> None:
        self._finish(DecodeResult(self.key, False, error=str(args[-1]) if args else "decode error"))


@dataclass(frozen=True)
class LoopJob:
    """Work done off the GUI thread: cut/cross-fade, write WAV, find onsets."""
    wav: str
    start: float
    xfade: float
    end: Optional[float]
    onsets: bool


def to_mono_if_dual(frames: np.ndarray, tol: int = 2) -> np.ndarray:
    """(N, 2) whose channels match within ``tol`` LSB -> (N,) mono.

    Mono playback is identical to dual-mono, and QSoundEffect uses ~half the memory.
    """
    if frames.ndim != 2 or frames.shape[1] != 2:
        return frames
    for i in range(0, len(frames), ONSET_CHUNK):
        c = frames[i:i + ONSET_CHUNK].astype(np.int32)
        if np.abs(c[:, 0] - c[:, 1]).max() > tol:
            return frames
    return np.ascontiguousarray(frames[:, 0])


def run_loop_job(key: str, pcm: np.ndarray, sr: int, job: LoopJob) -> DecodeResult:
    loop = to_mono_if_dual(loopify(pcm, sr, job.start, job.xfade, job.end))
    write_wav(Path(job.wav), loop, sr)
    on = onsets_from_frames(loop, sr) if job.onsets else None
    return DecodeResult(key, True, None, sr, None, "", job.wav, len(loop) / sr, on)


class DecodeWorker(QObject):
    """Lives in a QThread; runs Decoders off the GUI thread."""
    done = Signal(object)  # DecodeResult

    def __init__(self):
        super().__init__()
        self._active: dict[str, Decoder] = {}
        self._queue: list[tuple] = []

    @Slot(str, str, bool, object)
    def run(self, key: str, path: str, keep_pcm: bool, job=None) -> None:
        """Queue a job; decodes run one at a time to bound peak memory."""
        self._queue.append((key, path, keep_pcm, job))
        self._next()

    def _next(self) -> None:
        while self._queue and not self._active:
            self._start(*self._queue.pop(0))

    def _start(self, key: str, path: str, keep_pcm: bool, job=None) -> None:
        if job == "onsets":  # warm cache: onsets straight from the cached WAV
            try:
                data, sr = read_wav(Path(path))
                self.done.emit(DecodeResult(key, True, None, sr, None, "", path,
                                            len(data) / sr, onsets_from_frames(data, sr)))
            except Exception as e:  # noqa: BLE001
                self.done.emit(DecodeResult(key, False, error=str(e)))
            return
        try:
            d = Decoder(key, path, keep_pcm, job=job)
        except Exception as e:  # noqa: BLE001
            self.done.emit(DecodeResult(key, False, error=str(e)))
            return
        self._active[key] = d
        d.finished_with.connect(self._relay)
        d.start()

    def _relay(self, res: DecodeResult) -> None:
        d = self._active.pop(res.key, None)
        if d is None:
            self.done.emit(res)
            self._next()
            return
        # report only after the decoder (and its ffmpeg buffers) is really gone,
        # so the GUI side does not load its QSoundEffect on top of that memory
        def gone(*_a) -> None:
            self.done.emit(res)
            self._next()
        d.destroyed.connect(gone)
        d.deleteLater()


def decode_file_blocking(path: str, keep_pcm: bool = True, timeout_ms: int = 60000) -> DecodeResult:
    """Decode in the calling thread with a local event loop (tests / tools)."""
    from PySide6.QtCore import QEventLoop
    loop = QEventLoop()
    out: list[DecodeResult] = []
    d = Decoder(path, path, keep_pcm)
    d.finished_with.connect(lambda r: (out.append(r), loop.quit()))
    QTimer.singleShot(timeout_ms, loop.quit)
    d.start()
    loop.exec()
    return out[0] if out else DecodeResult(path, False, error="timeout")


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as w:
        ch, sr, n = w.getnchannels(), w.getframerate(), w.getnframes()
        raw = np.frombuffer(w.readframes(n), dtype=np.int16)
    return raw.reshape(-1, ch), sr


def write_wav(path: Path, samples: np.ndarray, sr: int) -> None:
    """Write int16 PCM straight to disk (no in-memory WAV copy)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    a = np.ascontiguousarray(samples)
    if a.dtype != np.int16:
        a = np.clip(np.rint(a), -32768, 32767).astype(np.int16)
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1 if a.ndim == 1 else a.shape[1])
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(a.view(np.uint8).data if sys.byteorder == "little" else a.byteswap().tobytes())
    os.replace(tmp, path)


# ---- loops -----------------------------------------------------------------


class _Ramp:
    """Linear volume ramp driven by a QTimer; used for fade-out on stop."""

    def __init__(self, apply: Callable[[float], None]):
        self._apply = apply
        self._timer = QTimer()
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._step)
        self._v0 = self._v1 = 0.0
        self._t0 = 0.0
        self._dur = 0.0
        self._done: Optional[Callable[[], None]] = None

    def go(self, v0: float, v1: float, dur: float, done: Optional[Callable[[], None]] = None) -> None:
        self._v0, self._v1, self._dur, self._done = v0, v1, max(dur, 1e-3), done
        self._t0 = time.monotonic()
        self._timer.start()

    def cancel(self) -> None:
        self._timer.stop()
        self._done = None

    def _step(self) -> None:
        k = (time.monotonic() - self._t0) / self._dur
        self._apply(self._v0 + (self._v1 - self._v0) * _clamp(k))
        if k >= 1.0:
            self._timer.stop()
            done, self._done = self._done, None
            if done:
                done()


class PcmLoop(QObject):
    """Infinite in-memory loop via QSoundEffect (sample exact)."""

    def __init__(self, spec: TrackSpec, engine: "AudioEngine"):
        super().__init__()
        self.spec = spec
        self._engine = engine
        self._volume = 0.0
        self._wanted = False
        self._eff: Optional[QSoundEffect] = None
        self._len = 0.0
        self._t0: Optional[float] = None  # set when playback actually begins
        self._fallback: Optional["StreamLoop"] = None
        self._stopped = False
        self._ramp = _Ramp(self._apply)
        engine.prepare_pcm(spec, self._ready, cancelled=lambda: self._stopped)

    def _ready(self, wav: Optional[Path], length: float) -> None:
        if self._stopped:
            return
        if wav is None:  # decode failed -> stream instead
            self._fallback = StreamLoop(self.spec, self._engine)
            self._fallback.set_volume(self._volume)
            if self._wanted:
                self._fallback.play()
            return
        eff = QSoundEffect(self)
        eff.setSource(QUrl.fromLocalFile(str(wav)))
        eff.setLoopCount(QSoundEffect.Loop.Infinite.value)
        eff.setVolume(_clamp(self._volume))
        eff.playingChanged.connect(self._on_playing_changed)
        self._eff, self._len = eff, length
        self._engine.hold_until_loaded(eff)
        if self._wanted:
            self._start_eff()

    def _start_eff(self) -> None:
        # The clock starts when QSoundEffect reports it is playing, not when
        # play() is requested: loading takes ~100 ms, and starting the clock
        # early made onset-driven strums fire ahead of the audio.
        self._t0 = None
        self._eff.play()
        if self._eff.isPlaying():
            self._t0 = time.monotonic()

    def _on_playing_changed(self) -> None:
        if self._eff is not None and self._eff.isPlaying():
            if self._t0 is None:
                self._t0 = time.monotonic()
        else:
            self._t0 = None

    def _apply(self, v: float) -> None:
        self._volume = v
        if self._eff is not None:
            self._eff.setVolume(_clamp(v))
        if self._fallback is not None:
            self._fallback.set_volume(v)

    def play(self) -> None:
        self._wanted = True
        if self._fallback is not None:
            self._fallback.play()
        elif self._eff is not None:
            self._start_eff()

    def stop(self, fade_s: float = 0.3) -> None:
        self._wanted = False
        self._stopped = True

        def finish() -> None:
            if self._eff is not None:
                self._eff.stop()
            if self._fallback is not None:
                self._fallback.stop(0.0)
        if fade_s > 0 and (self._eff is not None or self._fallback is not None):
            self._ramp.go(self._volume, 0.0, fade_s, finish)
        else:
            finish()

    def set_volume(self, v: float) -> None:
        self._ramp.cancel()
        self._apply(v)

    def position_s(self) -> float:
        if self._fallback is not None:
            return self._fallback.position_s()
        if self._eff is None or not self._wanted or self._t0 is None:
            return 0.0
        return wrap_position(time.monotonic() - self._t0, self._len)

    def loop_length(self) -> float:
        return self._len

    def window(self) -> tuple[float, float]:
        if self._fallback is not None:
            return self._fallback.window()
        return 0.0, self._len


class StreamLoop(QObject):
    """Long track: two QMediaPlayers, equal-power cross-fade at the loop point."""

    def __init__(self, spec: TrackSpec, engine: "AudioEngine"):
        super().__init__()
        self.spec = spec
        self._path = str(engine.sounds_dir / spec.file)
        self._volume = 0.0
        self._players: list[tuple[QMediaPlayer, QAudioOutput]] = []
        for _ in range(2):
            out = QAudioOutput()
            pl = QMediaPlayer()
            pl.setAudioOutput(out)
            pl.setSource(QUrl.fromLocalFile(self._path))
            out.setVolume(0.0)
            self._players.append((pl, out))
        self._active = 0
        self._fading = False
        self._fade_t0 = 0.0
        self._playing = False
        self._timer = QTimer()
        self._timer.setInterval(20)
        self._timer.timeout.connect(self._tick)
        self._ramp = _Ramp(self._apply)

    def _end_s(self) -> float:
        dur = self._players[self._active][0].duration() / 1000.0
        if self.spec.end is None:
            return dur if dur > 0 else 1e9
        return min(self.spec.end, dur) if dur > 0 else self.spec.end

    def _apply(self, v: float) -> None:
        self._volume = v
        if not self._fading:
            self._players[self._active][1].setVolume(_clamp(v))

    def play(self) -> None:
        self._playing = True
        pl, out = self._players[self._active]
        pl.setPosition(int(self.spec.start * 1000))
        out.setVolume(_clamp(self._volume))
        pl.play()
        self._timer.start()

    def stop(self, fade_s: float = 0.3) -> None:
        def finish() -> None:
            self._playing = False
            self._timer.stop()
            for pl, _ in self._players:
                pl.stop()
        if fade_s > 0 and self._playing:
            self._ramp.go(self._volume, 0.0, fade_s, finish)
        else:
            finish()

    def set_volume(self, v: float) -> None:
        self._ramp.cancel()
        self._apply(v)

    def position_s(self) -> float:
        return self._players[self._active][0].position() / 1000.0

    def window(self) -> tuple[float, float]:
        return self.spec.start, self._end_s()

    def _tick(self) -> None:
        if not self._playing:
            return
        if self._fading:
            k = (time.monotonic() - self._fade_t0) / max(self.spec.xfade, 1e-3)
            go, gi = crossfade_gains(k)
            old = self._players[1 - self._active][1]
            new = self._players[self._active][1]
            old.setVolume(_clamp(self._volume * go))
            new.setVolume(_clamp(self._volume * gi))
            if k >= 1.0:
                self._fading = False
                self._players[1 - self._active][0].pause()
                old.setVolume(0.0)
            return
        pl = self._players[self._active][0]
        pos = pl.position() / 1000.0
        if pl.duration() > 0 and xfade_due(pos, self._end_s(), self.spec.xfade):
            self._active = 1 - self._active
            nxt = self._players[self._active][0]
            nxt.setPosition(int(self.spec.start * 1000))
            nxt.play()
            self._fading = True
            self._fade_t0 = time.monotonic()


# ---- engine ----------------------------------------------------------------


class AudioEngine(QObject):
    track_changed = Signal(int, str)
    _decode_request = Signal(str, str, bool, object)

    def __init__(self, sounds_dir: Path, cache: Path, parent=None, *,
                 clock: Callable[[], float] = time.monotonic):
        super().__init__(parent)
        self.sounds_dir = Path(sounds_dir)
        self.cache = Path(cache)
        self._clock = clock
        self.available = self._probe()
        if self.available:
            self.prune_loop_cache()
        # settings
        self._volume = 0.8
        self._muted = False
        self._guitar_on = True
        self._fire_name = "beach"
        self._track = 0
        # runtime
        self._fire = None
        self._guitar = None
        self._token = 0
        self._fl_target = 0.5
        self._fire_cur = fire_volume(0.5, self._volume)
        self._last_smooth = clock()
        # injection points for tests
        self._loop_factory: Callable[[TrackSpec, "AudioEngine"], object] = self._default_loop
        self._slice_factory: Callable[[], object] = self._default_slice
        self._schedule: Callable[[float, Callable[[], None]], None] = self._qt_schedule
        # strum
        self._beat_t = clock()
        self._last_pos = 0.0
        self._onsets: dict[str, np.ndarray] = {}
        # decode machinery
        self._thread: Optional[QThread] = None
        self._worker: Optional[DecodeWorker] = None
        self._pending: dict[str, list[Callable[[DecodeResult], None]]] = {}
        self._pcm_q: list[tuple] = []
        self._pcm_busy = False
        self._pcm_hold = None
        # one-shots
        self._pool: list = []
        self._pool_i = 0
        self._slice = None
        self._smoother: Optional[QTimer] = None
        if self.available:
            try:
                self._thread = QThread()
                self._worker = DecodeWorker()
                self._worker.moveToThread(self._thread)
                self._decode_request.connect(self._worker.run)
                self._worker.done.connect(self._on_decoded)
                self._thread.start()
                self._smoother = QTimer(self)
                self._smoother.setInterval(50)
                self._smoother.timeout.connect(self._smooth_tick)
                self._smoother.start()
            except Exception as e:  # noqa: BLE001
                self._fail(e)

    # -- availability ------------------------------------------------------

    @staticmethod
    def _probe() -> bool:
        if os.environ.get("CAMPFIRE_NO_AUDIO") == "1" or not HAVE_MM:
            return False
        try:
            return len(QMediaDevices.audioOutputs()) > 0
        except Exception:  # noqa: BLE001
            return False

    def _fail(self, exc: object) -> None:
        if self.available:
            print(f"campfire: audio disabled ({exc})")
        self.available = False

    # -- public API --------------------------------------------------------

    def installed_tracks(self) -> List[int]:
        """Indices of guitar tracks whose sound file is present.

        Some tracks (the Pixabay ones) are not in git and must be fetched by
        hand; a fresh clone runs without them. If no file is present at all
        (e.g. tests with an empty sounds dir) every index counts as installed.
        """
        have = [i for i, t in enumerate(GUITAR_TRACKS)
                if (self.sounds_dir / t.file).is_file()]
        return have or list(range(len(GUITAR_TRACKS)))

    def next_track(self, index: int, step: int = 1) -> int:
        """The next installed track after ``index`` (wrapping)."""
        have = self.installed_tracks()
        n = len(GUITAR_TRACKS)
        for k in range(1, n + 1):
            j = (index + step * k) % n
            if j in have:
                return j
        return index % n

    def start(self, cfg) -> None:
        self._volume = _clamp(cfg.volume)
        self._muted = cfg.muted
        self._guitar_on = cfg.guitar_on
        self._fire_name = cfg.fire_sound
        n = len(GUITAR_TRACKS)
        self._track = cfg.guitar_track % n
        if self._track not in self.installed_tracks():
            self._track = self.installed_tracks()[0]
            cfg.guitar_track = self._track
        self._restart_fire()
        self._restart_guitar()
        self.track_changed.emit(self._track, GUITAR_TRACKS[self._track].name)

    def set_volume(self, v: float) -> None:
        self._volume = _clamp(v)
        self._update_volumes()

    def set_muted(self, m: bool) -> None:
        self._muted = bool(m)
        self._update_volumes()

    def set_guitar_on(self, on: bool) -> None:
        if on == self._guitar_on:
            return
        self._guitar_on = bool(on)
        self._restart_guitar()

    def set_fire_sound(self, name: str) -> None:
        if name == self._fire_name:
            return
        self._fire_name = name
        self._restart_fire()

    def play_track(self, index: int, with_slice: bool) -> None:
        """Switch guitar track. With a slice: slice now, new track after 0.9 s."""
        self._token += 1
        token = self._token
        self._track = index % len(GUITAR_TRACKS)
        self.track_changed.emit(self._track, GUITAR_TRACKS[self._track].name)
        self._stop_guitar()
        if not self.available or not self._guitar_on:
            return
        if with_slice:
            self._play_slice()
            self._schedule(SLICE_DELAY_S, lambda: self._begin_guitar(token))
        else:
            self._begin_guitar(token)

    def set_fuel_ratio(self, fl: float) -> None:
        self._fl_target = _clamp(fl)

    def play_sound(self, name: str, pan: float = 0.0) -> None:
        if not self.available or self._muted:
            return
        try:
            self._play_oneshot(name, pan)
        except OSError as e:  # cache write failed: skip this sound, engine stays up
            print(f"campfire: cannot cache sound {name} ({e})")
        except Exception as e:  # noqa: BLE001
            self._fail(e)

    def strum_due(self) -> bool:
        """True when the traveler should strum (onset passed, or steady beat)."""
        if not self._guitar_on:
            return False
        loop = self._guitar
        onsets = self._current_onsets()
        if self.available and loop is not None and onsets is not None:
            try:
                pos = loop.position_s()
                lo, hi = loop.window()
                hit = onsets_between(onsets, self._last_pos, pos, lo, hi)
                self._last_pos = pos
                return hit
            except Exception:  # noqa: BLE001
                pass
        now = self._clock()
        if now - self._beat_t >= BEAT_S:
            self._beat_t += BEAT_S
            if now - self._beat_t >= BEAT_S:  # fell far behind (hidden, asleep)
                self._beat_t = now
            return True
        return False

    def shutdown(self) -> None:
        try:
            self._token += 1
            if self._smoother:
                self._smoother.stop()
            for loop in (self._fire, self._guitar):
                if loop is not None:
                    loop.stop(0.0)
            self._fire = self._guitar = None
            if self._thread is not None:
                if self._worker is not None:
                    self._thread.finished.connect(self._worker.deleteLater)
                self._thread.quit()
                if self._thread.wait(2000):
                    self._thread = None
                # else: keep the reference; destroying a running QThread is fatal
        except Exception:  # noqa: BLE001
            pass
        self.available = False

    # -- internals ---------------------------------------------------------

    def _qt_schedule(self, delay_s: float, fn: Callable[[], None]) -> None:
        QTimer.singleShot(int(delay_s * 1000), fn)

    def _default_loop(self, spec: TrackSpec, engine: "AudioEngine"):
        return PcmLoop(spec, engine) if spec.mode == "pcm" else StreamLoop(spec, engine)

    def _default_slice(self):
        out = QAudioOutput()
        pl = QMediaPlayer()
        pl.setAudioOutput(out)
        pl.setSource(QUrl.fromLocalFile(str(self.sounds_dir / SLICE_FILE)))
        return pl, out

    def _guitar_spec(self) -> TrackSpec:
        return GUITAR_TRACKS[self._track]

    def _current_onsets(self) -> Optional[np.ndarray]:
        return self._onsets.get(self._guitar_spec().file + f"@{self._track}")

    def _fire_target(self) -> float:
        return fire_volume(self._fl_target, self._volume, self._muted)

    def _update_volumes(self) -> None:
        try:
            if self._guitar is not None:
                self._guitar.set_volume(guitar_volume(self._guitar_spec(), self._volume, self._muted))
            if self._fire is not None:
                self._fire_cur = self._fire_target()
                self._fire.set_volume(self._fire_cur)
        except Exception as e:  # noqa: BLE001
            self._fail(e)

    def _smooth_tick(self) -> None:
        now = self._clock()
        dt, self._last_smooth = now - self._last_smooth, now
        target = self._fire_target()
        if abs(self._fire_cur - target) < 0.002:
            if self._fire_cur == target:
                return  # settled: no per-tick backend call
            self._fire_cur = target
        else:
            self._fire_cur = smooth(self._fire_cur, target, dt)
        if self._fire is not None:
            try:
                self._fire.set_volume(self._fire_cur)
            except Exception as e:  # noqa: BLE001
                self._fail(e)

    def _restart_fire(self) -> None:
        if self._fire is not None:
            self._fire.stop(0.3)
            self._fire = None
        if not self.available or self._fire_name not in FIRE_SOUNDS:
            return
        try:
            loop = self._loop_factory(FIRE_SOUNDS[self._fire_name], self)
            self._fire_cur = 0.0
            loop.set_volume(0.0)
            loop.play()
            self._fire = loop
        except Exception as e:  # noqa: BLE001
            self._fail(e)

    def _stop_guitar(self) -> None:
        if self._guitar is not None:
            try:
                self._guitar.stop(0.3)
            except Exception:  # noqa: BLE001
                pass
            self._guitar = None
        self._last_pos = 0.0

    def _restart_guitar(self) -> None:
        self._token += 1
        self._stop_guitar()
        if self.available and self._guitar_on:
            self._begin_guitar(self._token)

    def _begin_guitar(self, token: int) -> None:
        if token != self._token or not self.available or not self._guitar_on:
            return
        spec = self._guitar_spec()
        try:
            loop = self._loop_factory(spec, self)
            loop.set_volume(guitar_volume(spec, self._volume, self._muted))
            loop.play()
            self._guitar = loop
            self._last_pos = 0.0
            self._request_envelope(spec, self._track)
        except Exception as e:  # noqa: BLE001
            self._fail(e)

    def _play_slice(self) -> None:
        try:
            if self._slice is None:
                self._slice = self._slice_factory()
            pl, out = self._slice
            out.setVolume(0.0 if self._muted else _clamp(GUITAR_BUS * MASTER * self._volume))
            pl.setPosition(0)
            pl.play()
        except Exception as e:  # noqa: BLE001
            self._fail(e)

    # decoding / caching

    def _loop_wav_path(self, spec: TrackSpec) -> Path:
        end = "full" if spec.end is None else f"{spec.end:g}"
        return self.cache / "loops" / f"{Path(spec.file).stem}_{spec.start:g}_{end}_{spec.xfade:g}_v2.wav"

    def prune_loop_cache(self) -> None:
        """Delete cached loop WAVs from older cache versions (not ``*_v2.wav``)."""
        try:
            loops = self.cache / "loops"
            if loops.is_symlink():  # never follow a redirected cache dir
                return
            d = loops.resolve()
            if not d.is_dir():
                return
            for f in d.glob("*.wav"):
                if f.is_symlink() or not f.is_file() or f.name.endswith("_v2.wav"):
                    continue
                if f.resolve().parent != d:
                    continue
                try:
                    f.unlink()
                except OSError:
                    pass
        except OSError:
            pass

    # pcm loops are prepared one at a time: decode, then wait until the
    # QSoundEffect has loaded the WAV (its transient memory peak) before the next.

    def prepare_pcm(self, spec: TrackSpec, cb: Callable[[Optional[Path], float], None],
                    cancelled: Optional[Callable[[], bool]] = None) -> None:
        self._pcm_q.append((spec, cb, cancelled))
        self._pcm_pump()

    def _pcm_pump(self) -> None:
        while self._pcm_q and self._pcm_q[0][2] is not None and self._pcm_q[0][2]():
            self._pcm_q.pop(0)  # loop was stopped while queued: skip the decode
        if self._pcm_busy or not self._pcm_q:
            return
        self._pcm_busy = True
        self._pcm_hold = None
        spec, cb, _ = self._pcm_q.pop(0)

        def done(path: Optional[Path], length: float) -> None:
            try:
                cb(path, length)
            finally:
                if self._pcm_hold is None:
                    self._pcm_release()
        try:
            self._prepare_now(spec, done)
        except Exception:  # noqa: BLE001
            self._pcm_release()

    def _pcm_release(self) -> None:
        self._pcm_busy = False
        self._pcm_hold = None
        self._pcm_pump()

    def hold_until_loaded(self, eff) -> None:
        """Keep the pcm queue closed until ``eff`` leaves Loading (or 2.5 s pass)."""
        if not self._pcm_busy or eff.status() != QSoundEffect.Status.Loading:
            return
        self._pcm_hold = hold = object()

        def maybe(*_a) -> None:
            if self._pcm_hold is hold and eff.status() != QSoundEffect.Status.Loading:
                self._pcm_release()
        eff.statusChanged.connect(maybe)

        def timeout() -> None:
            if self._pcm_hold is hold:
                self._pcm_release()
        QTimer.singleShot(2500, timeout)

    def _prepare_now(self, spec: TrackSpec, cb: Callable[[Optional[Path], float], None]) -> None:
        """Make the loop WAV for a pcm spec (cache or decode), then cb(path|None, loop_len).

        All heavy work (decode post-processing, onsets) runs in the DecodeWorker.
        """
        src = self.sounds_dir / spec.file
        wav = self._loop_wav_path(spec)
        want_onsets = spec in GUITAR_TRACKS
        try:
            if wav.exists() and src.exists() and wav.stat().st_mtime >= src.stat().st_mtime:
                n, sr = wav_info(wav)
                if n > 0 and sr > 0:
                    if want_onsets and self._worker is not None:
                        self._submit(f"wavon:{wav.name}", str(wav), False,
                                     lambda res: self._store_onsets(spec, res.onsets), "onsets")
                    cb(wav, n / sr)
                    return
        except Exception:  # noqa: BLE001
            pass
        if self._worker is None:
            cb(None, 0.0)
            return

        def got(res: DecodeResult) -> None:
            if not res.ok or res.wav is None:
                cb(None, 0.0)
                return
            self._store_onsets(spec, res.onsets)
            cb(Path(res.wav), res.loop_len)
        job = LoopJob(str(wav), spec.start, spec.xfade, spec.end, want_onsets)
        self._submit(f"pcm:{spec.file}:{spec.start}", str(src), True, got, job)

    def _store_onsets(self, spec: TrackSpec, on: Optional[np.ndarray]) -> None:
        if on is None:
            return
        for i, t in enumerate(GUITAR_TRACKS):
            if t == spec:
                self._onsets[t.file + f"@{i}"] = on

    def _request_envelope(self, spec: TrackSpec, index: int) -> None:
        if spec.mode != "stream" or self._worker is None:
            return
        key = spec.file + f"@{index}"
        if key in self._onsets:
            return

        def got(res: DecodeResult) -> None:
            if res.ok and res.rms is not None:
                self._onsets[key] = detect_onsets(res.rms)
        self._submit(f"env:{key}", str(self.sounds_dir / spec.file), False, got)

    def _submit(self, key: str, path: str, keep_pcm: bool, cb: Callable[[DecodeResult], None],
                job=None) -> None:
        if key in self._pending:
            self._pending[key].append(cb)
            return
        self._pending[key] = [cb]
        self._decode_request.emit(key, path, keep_pcm, job)

    @Slot(object)
    def _on_decoded(self, res: DecodeResult) -> None:
        for cb in self._pending.pop(res.key, []):
            cb(res)

    # one-shots

    def _wav_for(self, name: str, pan: float) -> Path:
        variant = int(time.monotonic() * 1000) % sfx.VARIANTS
        p = sfx.quantise_pan(pan)
        path = self.cache / "sfx" / f"{name}_{variant}_{p:+.1f}.wav"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(sfx.render(name, variant, p))
            os.replace(tmp, path)
        return path

    def _play_oneshot(self, name: str, pan: float) -> None:
        fl = self._fl_target
        fire_on = self._fire_name in FIRE_SOUNDS
        if name == "log":
            name = "log" if fire_on else "log_thunk"
        elif name == "poke" and not fire_on:
            return
        if name in sfx.CLICK_SOUNDS:
            pan = 0.0
            vol = (0.35 + fl * 0.65) * MASTER * self._volume
        elif name in sfx.FOX_SOUNDS:
            vol = MASTER * self._volume
        else:
            return
        path = self._wav_for(name, pan)
        if len(self._pool) < 8:
            self._pool.append(QSoundEffect())
        eff = self._pool[self._pool_i % len(self._pool)]
        self._pool_i += 1
        eff.stop()
        eff.setSource(QUrl.fromLocalFile(str(path)))
        eff.setVolume(_clamp(vol))
        eff.play()

import math
import random
from pathlib import Path

import numpy as np
import pytest

from campfire import audio
from campfire.audio import (GUITAR_TRACKS, FIRE_SOUNDS, AudioEngine, crossfade_gains,
                            detect_onsets, fire_volume, loop_length, loopify,
                            onsets_between, wrap_position, xfade_due)

SOUNDS = Path(audio.__file__).parent / "assets" / "sounds"


# ---- track table -----------------------------------------------------------

def test_guitar_tracks_exact():
    t = GUITAR_TRACKS
    assert len(t) == 9
    assert [x.name for x in t[:1]] == ["Campfire guitar"]
    assert t[0].file == "campfire-guitar.mp3"
    assert (t[0].start, t[0].end, t[0].xfade, t[0].gain, t[0].mode) == (0.64, None, 1.0, 0.8, "pcm")
    for i in range(6):
        p = t[1 + i]
        assert p.name == f"Picking loop {i + 1} of 6" and p.file == "picking-guitar.mp3"
        assert p.start == 12.0 * i
        assert p.end - p.start == pytest.approx(9.6)
        assert (p.xfade, p.gain, p.mode) == (0.0, 0.8, "pcm")
    assert (t[7].name, t[7].file, t[7].start, t[7].end, t[7].xfade, t[7].gain, t[7].mode) == \
        ("Relaxing by the campfire", "relaxing-by-the-campfire.mp3", 0.0, 164.2, 2.0, 1.2, "stream")
    assert (t[8].name, t[8].file, t[8].start, t[8].end, t[8].xfade, t[8].gain, t[8].mode) == \
        ("Epitaph for an outlaw", "epitaph-for-an-outlaw.mp3", 0.33, 290.6, 2.0, 1.6, "stream")
    assert set(FIRE_SOUNDS) == {"beach", "night"}
    assert FIRE_SOUNDS["beach"].file == "fire-beach.mp3" and FIRE_SOUNDS["beach"].xfade == 1.5


# Fetched by hand (not in git, see scripts/fetch_assets.md); optional at runtime.
OPTIONAL_SOUNDS = {"relaxing-by-the-campfire.mp3", "epitaph-for-an-outlaw.mp3"}


def test_all_sound_files_present():
    names = {t.file for t in GUITAR_TRACKS} | {s.file for s in FIRE_SOUNDS.values()} | {audio.SLICE_FILE}
    for name in names - OPTIONAL_SOUNDS:
        assert (SOUNDS / name).is_file(), name
    assert 5 <= len(list(SOUNDS.glob("*.mp3"))) <= 7


def test_missing_tracks_are_skipped(qapp, tmp_path):
    import shutil
    for name in {t.file for t in GUITAR_TRACKS} - OPTIONAL_SOUNDS:
        shutil.copy(SOUNDS / name, tmp_path / name)
    eng = AudioEngine(tmp_path, tmp_path / "cache")
    have = eng.installed_tracks()
    assert have == [i for i, t in enumerate(GUITAR_TRACKS) if t.file not in OPTIONAL_SOUNDS]
    last = have[-1]
    assert eng.next_track(last) == have[0]          # wraps past the missing ones
    assert all(eng.next_track(i) in have for i in range(len(GUITAR_TRACKS)))
    eng.shutdown()


# ---- loopify ---------------------------------------------------------------

def test_loopify_formula_and_length():
    sr, L, n, a = 100, 500, 100, 30
    d = np.arange(2000, dtype=np.float64)
    out = loopify(d, sr, a / sr, n / sr, (a + L) / sr)
    assert len(out) == L - n
    for i in (0, 1, 50, 99):
        assert out[i] == pytest.approx(d[a + i] * (i / n) + d[a + L - n + i] * (1 - i / n))
    assert np.array_equal(out[n:], d[a + n:a + L - n])


def test_loopify_join_continuous_sine():
    sr = 8000
    f = 5.0  # integer cycles per second: phase matches after any whole-second offset
    t = np.arange(10 * sr) / sr
    d = np.sin(2 * np.pi * f * t)
    out = loopify(d, sr, 1.0, 1.0, 6.0)
    # one sample step of a 5 Hz sine at 8 kHz is ~0.004: the join is no bigger than a step
    step = 2 * np.pi * f / sr
    assert abs(out[-1] - out[0]) <= step * 1.01
    assert abs(out[-1] - out[-2]) <= step * 1.01


def test_loopify_hard_cut_exact():
    sr = 44100
    for i in range(6):
        sp = GUITAR_TRACKS[1 + i]
        big = np.zeros((int(70 * sr), 2), dtype=np.int16)
        out = loopify(big, sr, sp.start, sp.xfade, sp.end)
        assert len(out) == round(9.6 * sr)
    x = np.arange(int(20 * sr), dtype=np.int32)
    out = loopify(x, sr, 12.0, 0.0, 21.6)
    assert np.array_equal(out, x[12 * sr:12 * sr + round(9.6 * sr)])


def test_loopify_stereo_int16_dtype():
    d = (np.random.default_rng(1).integers(-3000, 3000, (4000, 2))).astype(np.int16)
    out = loopify(d, 1000, 0.5, 1.0)
    assert out.dtype == np.int16 and out.shape == (4000 - 500 - 1000, 2)
    with pytest.raises(ValueError):
        loopify(d, 1000, 0.0, 9.0, 3.0)


def test_loop_length():
    assert loop_length(GUITAR_TRACKS[1], 69.6) == pytest.approx(9.6)
    assert loop_length(GUITAR_TRACKS[0], 30.64) == pytest.approx(30.64 - 0.64 - 1.0)


# ---- crossfade / wrap ------------------------------------------------------

def test_crossfade_gains():
    assert crossfade_gains(0.0) == (1.0, 0.0)
    o, i = crossfade_gains(1.0)
    assert o == pytest.approx(0.0, abs=1e-12) and i == 1.0
    for k in np.linspace(0, 1, 21):
        o, i = crossfade_gains(float(k))
        assert o * o + i * i == pytest.approx(1.0)
    assert crossfade_gains(-3) == crossfade_gains(0)
    assert crossfade_gains(9) == crossfade_gains(1)


def test_xfade_due_and_wrap():
    assert not xfade_due(161.9, 164.2, 2.0)
    assert xfade_due(162.2, 164.2, 2.0)
    assert xfade_due(162.2 - 1e-9 + 1e-9, 164.2, 2.0)
    assert xfade_due(200, 164.2, 2.0)
    assert wrap_position(25.0, 9.6) == pytest.approx(5.8)
    assert wrap_position(3.0, 9.6) == 3.0
    assert wrap_position(5.0, 0.0) == 0.0
    assert wrap_position(0.0, 9.6) == 0.0


# ---- onsets ----------------------------------------------------------------

def test_detect_onsets_spikes():
    hop = 0.05
    n = 400
    rms = np.full(n, 0.002)
    spikes = list(range(12, n, 12))  # every 0.6 s
    rms[spikes] = 0.3
    on = detect_onsets(rms, hop)
    assert np.allclose(on, [s * hop for s in spikes])


def test_detect_onsets_ignores_quiet_and_refractory():
    hop = 0.05
    rms = np.zeros(100)
    rms[10] = 0.01      # not > 0.01
    rms[30] = 0.009
    assert len(detect_onsets(rms, hop)) == 0
    rms = np.zeros(100)
    rms[10] = 0.3
    rms[12] = 0.9       # 0.1 s after the first: inside the 0.15 s refractory
    rms[16] = 0.9       # 0.3 s after: allowed
    on = detect_onsets(rms, hop)
    assert np.allclose(on, [0.5, 0.8])


def test_onsets_between_wrap():
    on = np.array([0.5, 4.0, 9.0])
    assert onsets_between(on, 0.0, 0.6, 0.0, 9.6)
    assert not onsets_between(on, 0.5, 3.9, 0.0, 9.6)
    assert onsets_between(on, 9.5, 0.6, 0.0, 9.6)   # wrapped: passes 0.5
    assert not onsets_between(on, 9.1, 0.4, 0.0, 9.6)
    assert not onsets_between(np.zeros(0), 0, 5, 0, 9)


def test_rms_envelope_and_accumulator():
    sr = 1000
    x = np.concatenate([np.zeros(500), np.ones(500) * 0.5])
    e = audio.rms_envelope(x, sr, 0.1)
    assert len(e) == 10 and e[0] == 0 and e[-1] == pytest.approx(0.5)
    acc = audio.RmsAccumulator(sr, 0.1)
    for k in range(0, 1000, 130):
        acc.feed(x[k:k + 130])
    assert np.allclose(acc.result(), e[:len(acc.result())])


# ---- volumes ---------------------------------------------------------------

def test_fire_volume():
    assert fire_volume(1.0, 1.0) == pytest.approx(0.9)
    assert fire_volume(0.0, 1.0) == pytest.approx(0.15 * 0.9)
    assert fire_volume(0.5, 0.8) == pytest.approx((0.15 + 0.85 * 0.5) * 0.9 * 0.8)
    assert fire_volume(0.5, 0.8, muted=True) == 0.0
    assert fire_volume(5, 5) <= 1.0


def test_guitar_volume_and_smooth():
    sp = GUITAR_TRACKS[8]
    assert audio.guitar_volume(sp, 1.0) == pytest.approx(min(1.0, 1.6 * 0.6 * 0.9))
    assert audio.guitar_volume(sp, 1.0, True) == 0.0
    assert audio.smooth(0.0, 1.0, 0.0) == 0.0
    assert audio.smooth(0.0, 1.0, 0.4) == pytest.approx(1 - math.exp(-1))
    assert audio.smooth(0.0, 1.0, 100) == pytest.approx(1.0)


# ---- engine without a device ----------------------------------------------

class Cfg:
    volume = 0.5
    muted = False
    guitar_on = True
    guitar_track = 3
    fire_sound = "beach"


def test_engine_no_audio_env(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("CAMPFIRE_NO_AUDIO", "1")
    eng = AudioEngine(SOUNDS, tmp_path)
    assert eng.available is False
    _exercise(eng)


def test_engine_no_output_devices(qapp, tmp_path, monkeypatch):
    monkeypatch.delenv("CAMPFIRE_NO_AUDIO", raising=False)
    monkeypatch.setattr(audio.QMediaDevices, "audioOutputs", staticmethod(lambda: []))
    eng = AudioEngine(SOUNDS, tmp_path)
    assert eng.available is False
    _exercise(eng)


def _exercise(eng):
    seen = []
    eng.track_changed.connect(lambda i, n: seen.append((i, n)))
    eng.start(Cfg())
    assert seen[-1][0] == 3
    eng.set_volume(0.3)
    eng.set_muted(True)
    eng.set_muted(False)
    eng.set_guitar_on(False)
    eng.set_guitar_on(True)
    eng.set_fire_sound("night")
    eng.set_fire_sound("off")
    eng.set_fuel_ratio(0.9)
    eng.play_track(4, True)
    eng.play_track(99, False)
    for s in ("log", "poke", "yip", "sniff", "gekker", "bark1", "bark2", "bogus"):
        eng.play_sound(s, 0.7)
    eng.strum_due()
    eng.shutdown()
    eng.shutdown()


def test_strum_steady_beat(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("CAMPFIRE_NO_AUDIO", "1")
    now = [100.0]
    eng = AudioEngine(SOUNDS, tmp_path, clock=lambda: now[0])
    hits = []
    for step in range(200):  # 10 s in 50 ms frames
        now[0] = 100.0 + step * 0.05
        if eng.strum_due():
            hits.append(now[0])
    gaps = np.diff(hits)
    assert 15 <= len(hits) <= 17
    assert np.all(np.abs(gaps - 0.6) < 0.06)
    eng.set_guitar_on(False)
    now[0] += 5
    assert eng.strum_due() is False


def test_strum_after_long_gap_does_not_burst(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("CAMPFIRE_NO_AUDIO", "1")
    now = [0.0]
    eng = AudioEngine(SOUNDS, tmp_path, clock=lambda: now[0])
    now[0] = 600.0
    assert eng.strum_due() is True
    assert eng.strum_due() is False


# ---- play_track scheduling with fakes -------------------------------------

class FakeLoop:
    made = []

    def __init__(self, spec):
        self.spec, self.vol, self.playing, self.stopped = spec, None, False, False
        FakeLoop.made.append(self)

    def play(self): self.playing = True
    def stop(self, fade_s=0.3): self.stopped = True; self.playing = False
    def set_volume(self, v): self.vol = v
    def position_s(self): return 0.0
    def window(self): return 0.0, 1.0


class FakeSlice:
    def __init__(self): self.played = 0
    def setPosition(self, p): pass
    def play(self): self.played += 1
    def setVolume(self, v): pass


def _fake_engine(tmp_path, monkeypatch):
    monkeypatch.setenv("CAMPFIRE_NO_AUDIO", "1")
    eng = AudioEngine(SOUNDS, tmp_path)
    eng.available = True       # drive the logic with fakes, no device needed
    FakeLoop.made = []
    eng._loop_factory = lambda spec, e: FakeLoop(spec)
    fs = FakeSlice()
    eng._slice_factory = lambda: (fs, fs)
    sched = []
    eng._schedule = lambda delay, fn: sched.append((delay, fn))
    eng._request_envelope = lambda *a: None
    return eng, fs, sched


def test_play_track_slice_then_track(qapp, tmp_path, monkeypatch):
    eng, fs, sched = _fake_engine(tmp_path, monkeypatch)
    eng.play_track(2, with_slice=True)
    assert fs.played == 1 and FakeLoop.made == []
    assert len(sched) == 1 and sched[0][0] == audio.SLICE_DELAY_S == 0.9
    sched[0][1]()
    assert [l.spec.name for l in FakeLoop.made] == ["Picking loop 2 of 6"]
    assert FakeLoop.made[0].playing
    assert FakeLoop.made[0].vol == pytest.approx(audio.guitar_volume(GUITAR_TRACKS[2], 0.8))


def test_play_track_second_switch_cancels_first(qapp, tmp_path, monkeypatch):
    eng, fs, sched = _fake_engine(tmp_path, monkeypatch)
    eng.play_track(1, True)
    eng.play_track(2, True)
    assert fs.played == 2 and len(sched) == 2
    sched[0][1]()                      # stale token: nothing starts
    assert FakeLoop.made == []
    sched[1][1]()
    assert [l.spec.name for l in FakeLoop.made] == ["Picking loop 2 of 6"]


def test_play_track_without_slice_is_immediate_and_stops_old(qapp, tmp_path, monkeypatch):
    eng, fs, sched = _fake_engine(tmp_path, monkeypatch)
    eng.play_track(1, False)
    first = FakeLoop.made[0]
    eng.play_track(3, False)
    assert first.stopped and FakeLoop.made[1].playing and sched == [] and fs.played == 0


def test_guitar_off_and_mute_volumes(qapp, tmp_path, monkeypatch):
    eng, fs, sched = _fake_engine(tmp_path, monkeypatch)
    eng.play_track(1, False)
    eng.set_muted(True)
    assert FakeLoop.made[0].vol == 0.0
    eng.set_muted(False)
    assert FakeLoop.made[0].vol > 0
    eng.set_guitar_on(False)
    assert FakeLoop.made[0].stopped and eng.strum_due() is False
    eng.play_track(2, True)            # guitar off: no slice, no loop
    assert fs.played == 0 and len(FakeLoop.made) == 1


def test_fire_volume_applied_to_fire_loop(qapp, tmp_path, monkeypatch):
    eng, fs, sched = _fake_engine(tmp_path, monkeypatch)
    eng.start(Cfg())
    fire = [l for l in FakeLoop.made if l.spec.file.startswith("fire")][0]
    eng.set_fuel_ratio(1.0)
    eng.set_volume(1.0)
    assert fire.vol == pytest.approx(0.9)
    eng.set_muted(True)
    assert fire.vol == 0.0


# ---- real decode (QAudioDecoder on this machine) ---------------------------

@pytest.mark.parametrize("name,expect_s", [("picking-guitar.mp3", 69.6), ("fire-night.mp3", None),
                                           ("guitar-slice.mp3", None)])
def test_real_mp3_decodes(qapp, name, expect_s):
    res = audio.decode_file_blocking(str(SOUNDS / name), keep_pcm=True)
    assert res.ok, res.error
    assert res.pcm.dtype == np.int16 and res.pcm.shape[1] == 2 and res.sr in (24000, 44100, 48000)
    secs = len(res.pcm) / res.sr
    assert secs > 0.1
    if expect_s:
        assert expect_s - 0.5 < secs < expect_s + 1.0
    assert len(res.rms) > 0 and np.isfinite(res.rms).all()


def test_real_picking_loop_pipeline(qapp, tmp_path):
    res = audio.decode_file_blocking(str(SOUNDS / "picking-guitar.mp3"))
    assert res.ok
    for i in (0, 5):
        sp = GUITAR_TRACKS[1 + i]
        loop = loopify(res.pcm, res.sr, sp.start, sp.xfade, sp.end)
        assert len(loop) == round(9.6 * res.sr)
        on = detect_onsets(audio.rms_envelope(_to_mono_float(loop), res.sr))
        assert len(on) >= 3
    wav = tmp_path / "x.wav"
    audio.write_wav(wav, loop, res.sr)
    back, sr = audio.read_wav(wav)
    assert sr == res.sr and np.array_equal(back, loop)


def _to_mono_float(frames):
    return frames.astype(np.float64).mean(axis=1) / 32768.0


def test_prepare_pcm_threaded_decode_and_cache(qapp, tmp_path, monkeypatch):
    """Engine worker thread decodes the real mp3, writes the cached loop WAV."""
    from PySide6.QtCore import QEventLoop, QTimer
    monkeypatch.delenv("CAMPFIRE_NO_AUDIO", raising=False)
    monkeypatch.setattr(audio.QMediaDevices, "audioOutputs", staticmethod(lambda: ["fake"]))
    eng = AudioEngine(SOUNDS, tmp_path)
    assert eng.available
    out = []
    loop = QEventLoop()
    spec = GUITAR_TRACKS[3]
    eng.prepare_pcm(spec, lambda p, ln: (out.append((p, ln)), loop.quit()))
    QTimer.singleShot(30000, loop.quit)
    loop.exec()
    assert out and out[0][0] is not None and out[0][0].exists()
    assert out[0][1] == pytest.approx(9.6, abs=1e-3)
    assert eng._onsets[spec.file + "@3"].size >= 3
    # second call hits the cache synchronously
    out2 = []
    eng.prepare_pcm(spec, lambda p, ln: out2.append((p, ln)))
    assert out2 and out2[0][0] == out[0][0]
    eng.shutdown()


# ---- fix round 1 regressions ------------------------------------------------


def test_loopify_keeps_int16_and_matches_float_reference():
    rng = np.random.default_rng(3)
    d = rng.integers(-20000, 20000, size=(4000, 2), dtype=np.int16)
    out = audio.loopify(d, 100, 0.0, 0.5)
    assert out.dtype == np.int16 and len(out) == 4000 - 50
    n = 50
    ramp = (np.arange(n) / n)[:, None]
    ref = np.rint(d[:n] * ramp + d[4000 - n:] * (1 - ramp))
    assert np.abs(out[:n].astype(float) - ref).max() <= 1
    assert (out[n:] == d[n:4000 - n]).all()


def test_onsets_from_frames_matches_full_path():
    rng = np.random.default_rng(4)
    x = (rng.normal(size=(44100 * 3, 2)) * 300).astype(np.int16)
    x[20000:21000] *= 20
    ref = audio.detect_onsets(audio.rms_envelope(_to_mono_float(x), 44100))
    got = audio.onsets_from_frames(x, 44100)
    assert np.allclose(ref, got)


def test_to_mono_if_dual():
    a = np.arange(10, dtype=np.int16)
    assert audio.to_mono_if_dual(np.stack([a, a], 1)).ndim == 1
    assert audio.to_mono_if_dual(np.stack([a, a + 50], 1)).ndim == 2


def test_write_wav_roundtrip(tmp_path):
    d = (np.arange(200, dtype=np.int16).reshape(100, 2))
    audio.write_wav(tmp_path / "a.wav", d, 24000)
    back, sr = audio.read_wav(tmp_path / "a.wav")
    assert sr == 24000 and (back == d).all()
    assert audio.wav_info(tmp_path / "a.wav") == (100, 24000)


def test_play_sound_cache_error_keeps_engine(qapp, tmp_path, monkeypatch):
    eng = audio.AudioEngine(tmp_path, tmp_path / "c")
    eng.available = True
    monkeypatch.setattr(eng, "_play_oneshot", lambda n, p: (_ for _ in ()).throw(OSError("ro")))
    eng.play_sound("log")
    assert eng.available
    eng.shutdown()


def test_pcm_loop_clock_starts_on_actual_playback():
    """Strum clock must not run while QSoundEffect is still loading (~100 ms)."""
    from campfire.audio import PcmLoop

    class FakeEff:
        def __init__(self):
            self.playing = False
        def play(self):
            pass  # still loading: not playing yet
        def isPlaying(self):
            return self.playing

    loop = PcmLoop.__new__(PcmLoop)
    loop._eff = FakeEff()
    loop._len = 9.6
    loop._wanted = True
    loop._fallback = None
    loop._t0 = None
    loop._start_eff()
    assert loop._t0 is None
    assert loop.position_s() == 0.0
    loop._eff.playing = True
    loop._on_playing_changed()
    assert loop._t0 is not None
    assert 0.0 <= loop.position_s() < 0.05


def test_prepare_pcm_skips_cancelled_entries(qapp, tmp_path, monkeypatch):
    monkeypatch.delenv("CAMPFIRE_NO_AUDIO", raising=False)
    monkeypatch.setattr(audio.QMediaDevices, "audioOutputs", staticmethod(lambda: ["fake"]))
    eng = AudioEngine(SOUNDS, tmp_path)
    prepared, called = [], []

    def fake_prepare(spec, done):
        prepared.append(spec)
        eng._held = done  # first job stays busy until released

    monkeypatch.setattr(eng, "_prepare_now", fake_prepare)
    stale = {"v": False}
    eng.prepare_pcm(GUITAR_TRACKS[0], lambda p, ln: called.append("first"))
    eng.prepare_pcm(GUITAR_TRACKS[1], lambda p, ln: called.append("stale"), cancelled=lambda: stale["v"])
    eng.prepare_pcm(GUITAR_TRACKS[2], lambda p, ln: called.append("wanted"), cancelled=lambda: False)
    stale["v"] = True
    eng._held(None, 0.0)
    assert prepared == [GUITAR_TRACKS[0], GUITAR_TRACKS[2]]
    assert "stale" not in called
    eng.shutdown()


def test_prune_loop_cache_only_old_wavs(qapp, tmp_path, monkeypatch):
    monkeypatch.delenv("CAMPFIRE_NO_AUDIO", raising=False)
    monkeypatch.setattr(audio.QMediaDevices, "audioOutputs", staticmethod(lambda: ["fake"]))
    cache = tmp_path / "cache"
    loops = cache / "loops"
    loops.mkdir(parents=True)
    (loops / "a_0_full_0.5.wav").write_bytes(b"x")
    (loops / "a_0_full_0.5_v2.wav").write_bytes(b"x")
    (loops / "note.txt").write_text("keep")
    outside = tmp_path / "outside.wav"
    outside.write_bytes(b"x")
    (loops / "link.wav").symlink_to(outside)
    eng = AudioEngine(SOUNDS, cache)
    assert not (loops / "a_0_full_0.5.wav").exists()
    assert (loops / "a_0_full_0.5_v2.wav").exists()
    assert (loops / "note.txt").exists()
    assert outside.exists()
    eng.shutdown()


def test_prune_skips_symlinked_loops_dir(qapp, tmp_path, monkeypatch):
    monkeypatch.delenv("CAMPFIRE_NO_AUDIO", raising=False)
    monkeypatch.setattr(audio.QMediaDevices, "audioOutputs", staticmethod(lambda: ["fake"]))
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "precious.wav").write_bytes(b"x")
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "loops").symlink_to(elsewhere, target_is_directory=True)
    eng = AudioEngine(SOUNDS, cache)
    assert (elsewhere / "precious.wav").exists()
    eng.shutdown()

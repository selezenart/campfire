import io
import random
import wave

import numpy as np
import pytest

from campfire import sfx


def _gens():
    rng = lambda: random.Random(3)  # noqa: E731
    return {
        "click_small": sfx.click(rng(), False),
        "click_big": sfx.click(rng(), True),
        "burst": sfx.burst(9, rng()),
        "thunk": sfx.thunk(),
        "voice": sfx.voice(950, 520, 0.16, 0.35, rng()),
        "bark": sfx.bark(2, rng()),
        "yip": sfx.yip(rng()),
        "gekker": sfx.gekker(1.0, rng()),
        "sniff": sfx.sniff(rng()),
    }


@pytest.mark.parametrize("name", sfx.CLICK_SOUNDS + sfx.FOX_SOUNDS)
def test_named_sounds_stereo_int16_finite(name):
    for pan in (-1.0, 0.0, 1.0):
        st = sfx.pan_stereo(sfx.synth(name, 1), pan)
        assert st.dtype == np.int16 and st.ndim == 2 and st.shape[1] == 2
        assert len(st) > 0 and np.isfinite(st).all()
        assert np.abs(st.astype(int)).max() <= 32767


def test_every_generator_finite_and_bounded():
    for name, x in _gens().items():
        assert x.ndim == 1 and len(x) > 0, name
        assert np.isfinite(x).all(), name
        assert np.abs(x).max() <= 1.0 + 1e-9, name
        assert np.abs(x).max() > 0, name
        st = sfx.pan_stereo(x, 0.3)
        assert st.shape == (len(x), 2) and st.dtype == np.int16


def test_pan_hard_sides():
    x = sfx.synth("bark1", 0)
    left = sfx.pan_stereo(x, -1)
    right = sfx.pan_stereo(x, 1)
    assert not left[:, 1].any() and left[:, 0].any()
    assert not right[:, 0].any() and right[:, 1].any()
    mid = sfx.pan_stereo(x, 0).astype(float)
    # equal power: both channels carry the same level at centre
    assert np.allclose(mid[:, 0], mid[:, 1], atol=1)


def test_pan_clamps_and_quantises():
    assert sfx.quantise_pan(5) == 1.0
    assert sfx.quantise_pan(-0.3) == -0.5
    assert sfx.quantise_pan(0.1) == 0.0
    assert not sfx.pan_stereo(np.ones(10) * 0.5, -7)[:, 1].any()


def _low_fraction(x, cutoff=200.0, nfft=1 << 14):
    spec = np.abs(np.fft.rfft(x, nfft)) ** 2
    f = np.fft.rfftfreq(nfft, 1 / sfx.SR)
    return spec[f < cutoff].sum() / spec.sum()


def test_clicks_have_no_low_frequency_energy():
    for seed in range(40):
        for big in (False, True):
            x = sfx.click(random.Random(seed), big)
            if np.abs(x).max() < 1e-4:
                continue
            assert _low_fraction(x) < 0.02, (seed, big)
    assert _low_fraction(sfx.burst(9, random.Random(2))) < 0.02


def test_no_long_noise_bed():
    # every sound is a short one-shot; nothing is a loopable bed
    for name in sfx.CLICK_SOUNDS + sfx.FOX_SOUNDS:
        assert len(sfx.synth(name)) / sfx.SR < 1.0


def test_to_wav_bytes_parses():
    st = sfx.pan_stereo(sfx.synth("yip"), 0.5)
    data = sfx.to_wav_bytes(st)
    with wave.open(io.BytesIO(data), "rb") as w:
        assert w.getnchannels() == 2 and w.getsampwidth() == 2
        assert w.getframerate() == sfx.SR and w.getnframes() == len(st)
    assert sfx.to_wav_bytes(np.zeros(5, dtype=np.int16))[:4] == b"RIFF"


def test_render_deterministic():
    assert sfx.render("poke", 1, 0.5) == sfx.render("poke", 1, 0.5)
    assert sfx.render("poke", 0, 0.0) != sfx.render("poke", 1, 0.0)
    with pytest.raises(KeyError):
        sfx.synth("nope")

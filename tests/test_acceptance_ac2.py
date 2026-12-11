"""End-to-end simulation of SOW §11.2 (idle -> embers in configured time, recovery ~20 s)."""
import random

import pytest

from campfire import sim


def _run_idle(start_fuel, T, max_s=2000.0):
    """Idle input begins at t=0; return seconds until fire_level == 'embers'."""
    st = sim.SimState()
    st.fuel = start_fuel
    tun = sim.Tuning(idle_to_embers_s=T)
    rng = random.Random(1)
    t = 0.0
    dt = 1 / 18
    while t < max_s:
        t += dt
        sim.step(st, dt, t, rng, tun)
        if sim.fire_level(st.fuel) == "embers":
            return t, st
    return None, st


@pytest.mark.parametrize("T", [60, 300, 600, 1200])
def test_cozy_to_embers_matches_configured_time(T):
    t, _ = _run_idle(sim.COZY_TARGET, T, max_s=T * 1.5)
    assert t is not None
    assert T * 0.95 <= t <= T * 1.02, t


def test_recovery_after_embers_about_20s():
    _, st = _run_idle(sim.COZY_TARGET, 120)
    tun = sim.Tuning(idle_to_embers_s=120)
    rng = random.Random(2)
    assert sim.fire_level(st.fuel) == "embers"
    t = 0.0
    cozy_at = None
    while t < 40:
        t += 1 / 18
        sim.step(st, 1 / 18, 0.0, rng, tun)
        if cozy_at is None and sim.fire_level(st.fuel) == "cozy":
            cozy_at = t
    assert cozy_at is not None and 7 <= cozy_at <= 10, cozy_at
    assert st.fuel == pytest.approx(sim.COZY_TARGET, abs=0.3)  # full recovery from ~4 fuel in ~16 s


def test_recovery_uses_configured_recover_s():
    st = sim.SimState()
    st.fuel = 0.0
    tun = sim.Tuning(recover_s=10.0)
    rng = random.Random(3)
    for _ in range(int(10 * 18)):
        sim.step(st, 1 / 18, 0.0, rng, tun)
    assert st.fuel == pytest.approx(sim.COZY_TARGET, abs=0.5)

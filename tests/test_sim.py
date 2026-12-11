import ast
import random
from pathlib import Path

import pytest

from campfire import sim
from campfire.sim import SimState, Tuning, TICK_S

T = Tuning()


def run(state, seconds, idle, rng=None, tuning=T):
    rng = rng or random.Random(1)
    evs = []
    n = int(round(seconds * 18))
    for _ in range(n):
        evs += sim.step(state, TICK_S, idle(state.t) if callable(idle) else idle, rng, tuning)
    return evs


@pytest.mark.parametrize("fuel,lvl", [(23.5, "roaring"), (23.3, "cozy"), (12.7, "cozy"),
                                      (12.5, "sleepy"), (4.4, "sleepy"), (4.3, "embers")])
def test_fire_level(fuel, lvl):
    assert sim.fire_level(fuel) == lvl


def test_decay_scale():
    assert sim.decay_scale(Tuning()) == pytest.approx(0.0030878, rel=1e-3)


@pytest.mark.parametrize("T_s", [600.0, 300.0])
def test_idle_decay_reaches_embers(T_s):
    tuning = Tuning(idle_to_embers_s=T_s)
    st = SimState(fuel=20.0)
    rng = random.Random(1)
    idle = 4.0
    while idle < T_s:
        sim.step(st, TICK_S, idle, rng, tuning)
        idle += TICK_S
    assert 3.8 <= st.fuel <= 4.2
    assert sim.fire_level(st.fuel) == "embers"


def test_recovery():
    st = SimState(fuel=0.0)
    run(st, 10, 0.0)
    assert 9 <= st.fuel <= 11
    run(st, 10, 0.0)
    assert 19.5 <= st.fuel <= 20.0
    run(st, 30, 0.0)
    assert st.fuel <= sim.COZY_TARGET + 1e-9


def test_active_decay_above_target():
    st = SimState(fuel=36.0)
    run(st, 10, 0.0)
    assert 35.8 < st.fuel < 36.0
    run(st, 3000, 0.0)
    assert st.fuel == pytest.approx(20.0, abs=1e-6)


def test_dt_clamp():
    st = SimState()
    sim.step(st, 1000.0, 0.0, random.Random(1), T)
    assert st.t <= 1.0 + 1e-6


def test_add_log_and_poke():
    st = SimState(fuel=30.0)
    ev = sim.add_log(st, random.Random(1))
    assert st.fuel == 36.0 and ev[0].sound == "log"
    st = SimState(fuel=10.0)
    ev = sim.poke(st, random.Random(1))
    assert st.fuel == 16.0 and len(st.sparks) == 24
    assert any(e.sound == "poke" for e in ev)
    st = SimState(fuel=20.0)
    sim.add_log(st, random.Random(1))
    assert st.fuel == 34.0


def sounds(evs):
    return [e.sound for e in evs if e.sound]


def test_fox_happy_path():
    st = SimState(fuel=36.0)
    rng = random.Random(3)
    sim.fox_button(st, rng)
    assert st.fox.s == "wait"
    evs = []
    for _ in range(18 * 60):
        evs += sim.step(st, TICK_S, 0.0, rng, T)
        if st.fox.s == "sleep":
            break
    assert st.fox.s == "sleep"
    s = sounds(evs)
    assert s[:3] == ["yip", "sniff", "gekker"]
    assert any(e.text == sim.MSG_SLEEP for e in evs)
    assert st.t > 7.0


def force_sniff(fuel, seed):
    st = SimState(fuel=fuel)
    st.fox.s = "sniff"
    st.fox.x = 104.0
    st.fox.until = 0.0
    st.t = 1.0
    rng = random.Random(seed)
    evs = []
    # sniff branch runs on next tick
    evs += sim._tick(st, 0.0, rng, T, sim.decay_scale(T))
    return st, evs


def test_fox_flee_low_fuel():
    for seed in range(200):
        st = SimState(fuel=0.5)
        st.fox.s, st.fox.until, st.t = "sniff", 0.0, 1.0
        st.fuel = 0.0
        evs = sim._tick(st, 100.0, random.Random(seed), T, sim.decay_scale(T))
        if st.fox.s == "flee":
            assert "bark2" in sounds(evs)
            assert sim.MSG_TOO_SMALL in [e.text for e in evs]
            assert st.fox.flip
            return
    pytest.fail("no flee seed")


def test_stay_probability():
    for fuel in (0.0, 18.0, 36.0):
        fl = fuel / 36.0
        stay = 0
        n = 2000
        for seed in range(n):
            st = SimState(fuel=fuel)
            st.fox.s, st.fox.until, st.t = "sniff", 0.0, 1.0
            sim._fox_tick(st, random.Random(seed), [])
            stay += st.fox.s == "sit"
        assert abs(stay / n - (0.3 + 0.5 * fl)) < 0.04


@pytest.mark.parametrize("s", ["sit", "sleep"])
def test_poke_startle_probability(s):
    flee = 0
    n = 2000
    for seed in range(n):
        st = SimState(fuel=20.0)
        st.fox.s, st.fox.x = s, 104.0
        evs = sim.poke(st, random.Random(seed))
        if st.fox.s == "flee":
            flee += 1
            assert "bark1" in sounds(evs)
    assert abs(flee / n - 0.35) < 0.04


@pytest.mark.parametrize("s", ["sit", "sleep"])
def test_fox_leaves_when_fire_out(s):
    st = SimState(fuel=1.0)
    st.fox.s = s
    evs = sim._tick(st, 0.0, random.Random(1), T, 0.0)  # recovery lifts fuel slightly
    assert st.fox.s == "leave" and st.fox.flip
    assert any(e.text == sim.MSG_OUT for e in evs)


@pytest.mark.parametrize("s", ["leave", "flee"])
def test_leave_flee_reach_none(s):
    st = SimState(fuel=20.0)
    st.fox.s, st.fox.x = s, 104.0
    rng = random.Random(1)
    steps = 0
    while st.fox.s != "none":
        sim.step(st, TICK_S, 0.0, rng, T)
        steps += 1
        assert steps < 500
    assert st.fox.x > 172


def test_fox_button():
    st = SimState()
    assert sim.fox_button_label(st) == "Invite the fox"
    assert sim.fox_button_enabled(st)
    sim.fox_button(st, random.Random(1))
    assert not sim.fox_button_enabled(st)
    st.fox.s = "sit"
    assert sim.fox_button_label(st) == "Wish the fox goodnight"
    assert sim.fox_button_enabled(st)
    ev = sim.fox_button(st, random.Random(1))
    assert st.fox.s == "leave" and ev[0].text == sim.MSG_GOODNIGHT
    assert not sim.fox_button_enabled(st)


def test_fox_pan():
    assert sim._pan(sim.Fox(x=104.0)) == pytest.approx(24 / 90)
    assert sim._pan(sim.Fox(x=170.0)) == 1.0
    assert sim._pan(sim.Fox(x=-50.0)) == -1.0
    st = SimState(fuel=36.0)
    st.fox.s, st.fox.x, st.fox.until = "wait", 0.0, 0.0
    st.t = 1.0
    evs = sim._tick(st, 0.0, random.Random(1), T, 0.0)
    yip = [e for e in evs if e.sound == "yip"][0]
    assert yip.pan == pytest.approx((168 - 80) / 90)


def test_ember_message_rearm():
    st = SimState(fuel=3.5)
    rng = random.Random(1)
    evs = []
    for i in range(18 * 5):
        evs += sim.step(st, TICK_S, 100.0, rng, Tuning(idle_to_embers_s=30.0))
    assert sum(e.text == sim.MSG_EMBERS for e in evs) == 1
    assert st.ember_said
    st.fuel = 5.0
    sim.step(st, TICK_S, 0.0, rng, T)
    assert st.ember_said  # between 3 and 8: stays armed-off
    st.fuel = 9.0
    sim.step(st, TICK_S, 0.0, rng, T)
    assert not st.ember_said


def test_guitar_message_and_strum():
    assert sim.guitar_message("Picking Loop 1").text == \
        "The traveler retunes and starts something new: picking loop 1."
    st = SimState()
    sim.trigger_strum(st)
    assert st.strum == 3
    run(st, 1.0, 0.0)
    assert st.strum == 0


def test_no_qt_import():
    src = (Path(sim.__file__)).read_text()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            assert all("Qt" not in a.name and "PySide" not in a.name for a in node.names)
        if isinstance(node, ast.ImportFrom):
            assert "Qt" not in (node.module or "") and "PySide" not in (node.module or "")

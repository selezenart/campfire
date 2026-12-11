"""Pure campfire simulation (no Qt): fuel, fox state machine, sparks, events."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import List, Optional

TICK_S = 1.0 / 18.0
MAX_DT = 1.0
FUEL_MAX = 36.0
FUEL_START = 28.0
ROARING, COZY, SLEEPY = 0.65, 0.35, 0.12
COZY_TARGET = 20.0
EMBER_FUEL = 4.0
ACTIVE_IDLE_S = 4.0
EMBER_MSG_BELOW, EMBER_MSG_RESET_ABOVE = 3.0, 8.0
FOX_OUT_BELOW = 2.0
LOG_FUEL, POKE_FUEL = 14.0, 6.0

SOUNDS = {"log", "poke", "yip", "sniff", "gekker", "bark1", "bark2"}

MSG_EMBERS = "The fire has burned down to embers. Move the mouse to wake it up."
MSG_LOG = "You toss a log on. The fire roars back to life."
MSG_WHISTLE = "You whistle softly toward the dark trees..."
MSG_PEEK = "A fox peeks out of the bushes and creeps closer..."
STAY_MSGS = (
    "The fox decides to stay. It sits down and watches the flames.",
    "The fox seems to like the music. It sits by the fire.",
)
MSG_TOO_SMALL = "The fire is too small for the fox. It barks once and slips away."
FLEE_MSGS = (
    "A log pops! The fox yelps and dashes back into the dark.",
    "The fox gives a sharp bark and vanishes into the trees.",
)
MSG_OUT = "The fire is out. The fox stretches and wanders off."
MSG_SLEEP = "The fox curls up by the fire and falls asleep."
MSG_GOODNIGHT = "You wish the fox goodnight. It trots off into the trees."
MSG_STARTLE = "The sparks startle the fox! It bolts into the trees."
MSG_SWIRL = "Sparks swirl up into the night sky."


@dataclass
class Tuning:
    idle_to_embers_s: float = 600.0
    recover_s: float = 20.0
    active_decay_per_s: float = 0.01


@dataclass
class Spark:
    x: float
    y: float
    vx: float
    vy: float
    life: int


@dataclass
class Fox:
    s: str = "none"  # none|wait|enter|sniff|sit|sleep|leave|flee
    x: float = 170.0
    until: float = 0.0
    flip: bool = False


@dataclass
class SimState:
    fuel: float = FUEL_START
    t: float = 0.0
    fox: Fox = field(default_factory=Fox)
    sparks: List[Spark] = field(default_factory=list)
    strum: int = 0
    ember_said: bool = False
    acc: float = 0.0


@dataclass(frozen=True)
class Event:
    text: Optional[str] = None
    sound: Optional[str] = None
    pan: float = 0.0


def fuel_ratio(fuel: float) -> float:
    return fuel / FUEL_MAX


def fire_level(fuel: float) -> str:
    r = fuel_ratio(fuel)
    if r > ROARING:
        return "roaring"
    if r > COZY:
        return "cozy"
    if r > SLEEPY:
        return "sleepy"
    return "embers"


def decay_scale(tuning: Tuning) -> float:
    T = tuning.idle_to_embers_s
    denom = 0.54 * (T - 4.0) + 0.0135 * (T * T - 16.0)
    if denom <= 0:
        return 1.0
    return (COZY_TARGET - EMBER_FUEL) / denom


def _pan(fox: Fox) -> float:
    return max(-1.0, min(1.0, (fox.x - 80.0) / 90.0))


def _fox_ev(state: SimState, text=None, sound=None) -> Event:
    return Event(text=text, sound=sound, pan=_pan(state.fox))


def _fuel_tick(state: SimState, idle_s: float, tuning: Tuning, scale: float, events: list) -> None:
    if idle_s < ACTIVE_IDLE_S:
        if state.fuel < COZY_TARGET:
            state.fuel = min(COZY_TARGET, state.fuel + (COZY_TARGET / max(tuning.recover_s, 1e-6)) * TICK_S)
        elif state.fuel > COZY_TARGET:
            state.fuel = max(COZY_TARGET, state.fuel - tuning.active_decay_per_s * TICK_S)
    else:
        state.fuel = max(0.0, state.fuel - scale * (0.54 + 0.027 * idle_s) * TICK_S)
    if state.fuel < EMBER_MSG_BELOW and not state.ember_said:
        state.ember_said = True
        events.append(Event(text=MSG_EMBERS))
    if state.fuel > EMBER_MSG_RESET_ABOVE:
        state.ember_said = False


def _sparks_tick(state: SimState, rng: random.Random) -> None:
    fl = state.fuel / FUEL_MAX
    if rng.random() < fl * 0.6:
        x = 74 + rng.random() * 12
        y = (44 if fl > 0.35 else 58) - rng.random() * 8
        vx = (rng.random() - 0.5) * 0.4
        vy = -0.4 - rng.random() * 0.8
        life = int(20 + rng.random() * 30)
        state.sparks.append(Spark(x, y, vx, vy, life))
    for s in state.sparks:
        s.x += s.vx + math.sin(s.y / 5) * 0.15
        s.y += s.vy
        s.life -= 1
    state.sparks = [s for s in state.sparks if s.life > 0 and s.y > 0]
    if state.strum > 0:
        state.strum -= 1


def _fox_tick(state: SimState, rng: random.Random, events: list) -> None:
    fox = state.fox
    fl = state.fuel / FUEL_MAX
    now = state.t
    if fox.s == "wait" and now > fox.until:
        fox.s = "enter"
        fox.x = 168.0
        fox.flip = False
        events.append(_fox_ev(state, MSG_PEEK, "yip"))
    elif fox.s == "enter":
        fox.x -= 0.8
        if fox.x <= 104:
            fox.x = 104.0
            fox.s = "sniff"
            fox.until = now + 1.9
            events.append(_fox_ev(state, None, "sniff"))
    elif fox.s == "sniff" and now > fox.until:
        if rng.random() < 0.3 + 0.5 * fl:
            fox.s = "sit"
            fox.until = now + 7.0
            events.append(_fox_ev(state, rng.choice(STAY_MSGS), "gekker"))
        else:
            fox.s = "flee"
            fox.flip = True
            text = MSG_TOO_SMALL if fl < 0.3 else rng.choice(FLEE_MSGS)
            events.append(_fox_ev(state, text, "bark2"))
    elif fox.s in ("sit", "sleep") and state.fuel < FOX_OUT_BELOW:
        fox.s = "leave"
        fox.flip = True
        events.append(_fox_ev(state, MSG_OUT))
    elif fox.s == "sit" and now > fox.until:
        fox.s = "sleep"
        events.append(_fox_ev(state, MSG_SLEEP))
    elif fox.s == "leave":
        fox.x += 0.8
        if fox.x > 172:
            fox.s = "none"
    elif fox.s == "flee":
        fox.x += 3.2
        if fox.x > 172:
            fox.s = "none"


def _tick(state: SimState, idle_s: float, rng: random.Random, tuning: Tuning, scale: float) -> list:
    events: list = []
    state.t += TICK_S
    _fuel_tick(state, idle_s, tuning, scale, events)
    _sparks_tick(state, rng)
    _fox_tick(state, rng, events)
    return events


def step(state: SimState, dt: float, idle_s: float, rng: random.Random, tuning: Tuning) -> List[Event]:
    """Advance the simulation by dt seconds (clamped to MAX_DT)."""
    dt = max(0.0, min(float(dt), MAX_DT))
    state.acc += dt
    scale = decay_scale(tuning)
    events: list = []
    # epsilon guards float accumulation so 18 steps of 1/18 give 18 ticks
    while state.acc >= TICK_S - 1e-9:
        state.acc -= TICK_S
        events.extend(_tick(state, idle_s, rng, tuning, scale))
    if state.acc < 0:
        state.acc = 0.0
    return events


def add_log(state: SimState, rng: random.Random) -> List[Event]:
    state.fuel = min(FUEL_MAX, state.fuel + LOG_FUEL)
    return [Event(text=MSG_LOG, sound="log")]


def poke(state: SimState, rng: random.Random) -> List[Event]:
    state.fuel = min(FUEL_MAX, state.fuel + POKE_FUEL)
    for _ in range(24):
        x = 74 + rng.random() * 12
        y = 60 - rng.random() * 10
        vx = (rng.random() - 0.5) * 1.2
        vy = -0.8 - rng.random() * 1.4
        life = int(15 + rng.random() * 25)
        state.sparks.append(Spark(x, y, vx, vy, life))
    fox = state.fox
    if fox.s in ("sit", "sleep") and rng.random() < 0.35:
        fox.s = "flee"
        fox.flip = True
        return [Event(text=MSG_STARTLE, sound="bark1", pan=_pan(fox)), Event(sound="poke")]
    return [Event(text=MSG_SWIRL, sound="poke")]


def fox_button(state: SimState, rng: random.Random) -> List[Event]:
    fox = state.fox
    if fox.s == "none":
        fox.s = "wait"
        fox.until = state.t + 1.5 + rng.random() * 2.0
        return [Event(text=MSG_WHISTLE)]
    if fox.s in ("sit", "sleep"):
        fox.s = "leave"
        fox.flip = True
        return [Event(text=MSG_GOODNIGHT)]
    return []


def _fox_home(state: SimState) -> bool:
    return state.fox.s in ("sit", "sleep")


def fox_button_label(state: SimState) -> str:
    return "Wish the fox goodnight" if _fox_home(state) else "Invite the fox"


def fox_button_enabled(state: SimState) -> bool:
    return _fox_home(state) or state.fox.s == "none"


def trigger_strum(state: SimState) -> None:
    state.strum = 3


def guitar_message(track_name: str) -> Event:
    return Event(text="The traveler retunes and starts something new: %s." % track_name.lower())

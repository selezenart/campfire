import sys
from dataclasses import fields
from pathlib import Path

from campfire import config
from campfire.config import tomllib
from campfire.config import Config


def test_roundtrip_every_field(tmp_path):
    cfg = Config(corner="free", pos_x=12, pos_y=-7, screen='Disp "1" \\ x', margin=9, scale=3,
                 compact=True, always_on_top=False, click_through=True, muted=True, volume=0.35,
                 guitar_on=False, guitar_track=5, fire_sound="night", idle_to_embers_s=123.5,
                 recover_s=7.25)
    p = tmp_path / "c.toml"
    config.save_config(cfg, p)
    assert config.load_config(p) == cfg
    assert {f.name for f in fields(Config)} == set(vars(cfg))


def test_default_roundtrip_via_env_path():
    config.save_config(Config())
    assert config.config_path().exists()
    assert config.load_config() == Config()


def test_corrupt_and_missing(tmp_path):
    assert config.load_config(tmp_path / "nope.toml") == Config()
    p = tmp_path / "bad.toml"
    p.write_text("[window\n corner = = ")
    assert config.load_config(p) == Config()
    p.write_bytes(b"\xff\xfe\x00garbage")
    assert config.load_config(p) == Config()


def test_bad_values_default(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('[window]\nscale = 7\ncorner = "middle"\nmargin = "x"\n[audio]\nvolume = 5\n'
                 'fire_sound = "lava"\nmuted = "yes"\n[fire]\nrecover_s = -1\n')
    c = config.load_config(p)
    d = Config()
    assert c.scale == d.scale and c.corner == d.corner and c.margin == d.margin
    assert c.volume == 1.0 and c.fire_sound == d.fire_sound and c.muted is False
    assert c.recover_s == d.recover_s


def test_paths(monkeypatch, tmp_path):
    monkeypatch.delenv("CAMPFIRE_CONFIG_DIR")
    monkeypatch.setenv("CAMPFIRE_CONFIG_DIR", str(tmp_path / "x"))
    assert config.config_dir() == tmp_path / "x"
    assert config.config_path() == tmp_path / "x" / "config.toml"
    assert config.state_path() == tmp_path / "x" / "state.toml"
    assert config.cache_dir() == tmp_path / "x" / "cache"
    monkeypatch.delenv("CAMPFIRE_CONFIG_DIR")
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path / "ad"))
    assert config.config_dir() == tmp_path / "ad" / "campfire"
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert config.config_dir() == tmp_path / "xdg" / "campfire"
    monkeypatch.delenv("XDG_CONFIG_HOME")
    monkeypatch.setattr(sys, "platform", "darwin")
    assert config.config_dir() == Path.home() / ".config" / "campfire"


def test_state_roundtrip(tmp_path):
    assert config.load_state() == 28.0
    config.save_state(13.25)
    assert config.load_state() == 13.25
    (tmp_path / "state.toml").write_text("garbage = [")
    assert config.load_state() == 28.0


def test_dumps_toml_parses():
    text = config.dumps_toml({"a": {"s": 'q"u\\o\nte', "i": 3, "f": 1.5, "b": True},
                              "b": {"x": False}})
    d = tomllib.loads(text)
    assert d["a"] == {"s": 'q"u\\o\nte', "i": 3, "f": 1.5, "b": True}
    assert d["b"] == {"x": False}

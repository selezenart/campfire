import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "prepare_audio", Path(__file__).resolve().parent.parent / "scripts" / "prepare_audio.py")
pa = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pa)


def test_commands(tmp_path):
    src, out = tmp_path / "s", tmp_path / "o"
    src.mkdir()
    for n in ("a.mp3", "b.mp3", "c.txt"):
        (src / n).write_text("x")
    cmds = pa.ffmpeg_commands(src, out)
    assert len(cmds) == 2
    for c in cmds:
        assert c[0] == "ffmpeg" and "loudnorm" in c and "96k" in c
        assert c[c.index("-ac") + 1] == "1"
        assert c[-1].startswith(str(out)) and str(src) not in c[-1]


def test_no_ffmpeg_exits_zero(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(pa.shutil, "which", lambda _: None)
    assert pa.main(["--src", str(tmp_path), "--out", str(tmp_path / "o")]) == 0
    assert "ffmpeg not found" in capsys.readouterr().out


def test_refuses_same_dir(tmp_path):
    assert pa.main(["--src", str(tmp_path), "--out", str(tmp_path)]) == 2

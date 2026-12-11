"""Manual live smoke (not collected by pytest): real display + audio at volume 0.
Run: CAMPFIRE_CONFIG_DIR=<scratch> .venv/bin/python tests/live_smoke.py
"""
import time
from PySide6.QtCore import QTimer
from campfire import app as capp, config

cache = config.cache_dir() / "loops"
cache.mkdir(parents=True, exist_ok=True)
stale = [cache / "old_a.wav", cache / "old_b_1_2_0.5.wav"]
keep = cache / "keep_v2.wav"
for p in stale + [keep]:
    p.write_bytes(b"RIFF")
a, w, _t = capp.build(["campfire"])
pruned = not any(p.exists() for p in stale) and keep.exists()
w.set_volume(0.0)
n = [0]
def act():
    n[0] += 1
    w.change_guitar() if n[0] % 2 else w.set_track(n[0] % 5)
    if n[0] == 4: w.toggle_mute()
    if n[0] == 7: w.toggle_mute()
t = QTimer(); t.setInterval(120); t.timeout.connect(act)
QTimer.singleShot(1500, t.start)
QTimer.singleShot(2200, lambda: t.setInterval(40))
QTimer.singleShot(2600, lambda: t.setInterval(400))
QTimer.singleShot(10000, w.shell.quit)
t0 = time.time()
a.exec(); w.shell.shutdown()
print(f"RESULT pruned={pruned} audio_available={getattr(w.audio,'available',None)} actions={n[0]} secs={time.time()-t0:.1f} vol={w.cfg.volume}")

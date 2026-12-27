# 06 - Audio on Windows (replacing `afplay`)

**Goal:** make the bridge's sound effects work on Windows without adding a heavy dependency.

## Where the sound plays, and how to turn it off

Lump has no speaker, so every sound plays on the computer running the bridge.

To mute him, set `"enabled": false` in `sounds.json`, or send `off` to `POST /sound`. Both already work and take effect straight away, so this phase only has to keep them working on Windows. `Install-Bridge.ps1` should copy `tools/lump_sounds.json` there the first time, as the Mac installer does.

## What `buddy_bridge.py` does today

Grepped call sites (`tools/buddy_bridge.py`):
- In `Sounds.play`: `subprocess.Popen(["afplay", "-v", str(cfg.get("volume", 1.0)), path], …)`
- In `Sounds._start_gag`: same, for gag sounds.

`afplay` is the macOS built-in command. It streams a WAV, kills on process-exit, supports a `-v` volume multiplier.

## What Windows has built-in

| Option | Pros | Cons |
|---|---|---|
| `winsound.PlaySound(path, SND_FILENAME \| SND_ASYNC)` | Standard library. No install. Fire-and-forget. Can stop with `PlaySound(None, SND_PURGE)`. | **No per-call volume.** Mono/stereo WAV only. |
| `playsound3` (`pip install playsound3`) | Cross-platform, cleaner API, supports stop. | Extra dep; pulls in a C ext on some setups. |
| `simpleaudio` (`pip install simpleaudio`) | Per-call volume (pre-multiply samples), stop support. | Compile step on install (needs VC runtime). |
| `pygame.mixer` | Rich, per-channel volume. | Heavy; brings SDL. |
| Shell out to `powershell -c (New-Object Media.SoundPlayer "…").PlaySync()` | No Python install. | Blocking; slow to spawn; no volume. |
| Shell out to `ffplay -nodisp -autoexit -volume 50 …` | Full control. | Requires ffmpeg (optional dep). |

## Decision: `winsound` + bake volume at WAV render time

Rationale: zero-dep is worth losing runtime volume. Volume config is already set at install time via `sounds.json`; it rarely changes mid-session. Baking it into the rendered WAV means:

1. The bridge just plays the WAV at its native level - identical code path on Mac and Windows after the shim.
2. If the user wants to change volume, they re-run `make_sounds.py` (fast - seconds).

If that trade-off is unacceptable, fall back to `simpleaudio` (**Option B**, see below).

## Shim: `tools/sound.py`

```python
"""Cross-platform fire-and-forget audio for the bridge."""
import os, subprocess, sys, threading
from pathlib import Path

IS_WIN = sys.platform.startswith("win")

if IS_WIN:
    import winsound
    _lock = threading.Lock()

    def play(path: str, volume: float = 1.0) -> bool:
        # volume is ignored; bake it into the WAV via make_sounds.py
        if not path or not os.path.exists(path):
            return False
        try:
            with _lock:
                winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
            return True
        except Exception:
            return False

    def stop() -> None:
        with _lock:
            winsound.PlaySound(None, winsound.SND_PURGE)

    class Popen:
        """afplay compatibility shim: an object with .poll() and .terminate()."""
        def __init__(self, path, volume=1.0):
            self._done = False
            play(path, volume)
            # winsound SND_ASYNC fires and forgets; we don't know when it ends.
            # Approximation: use wave module to read duration, mark done after that.
            try:
                import wave, contextlib
                with contextlib.closing(wave.open(path, 'rb')) as w:
                    self._dur = w.getnframes() / float(w.getframerate())
            except Exception:
                self._dur = 2.0
            self._t = threading.Timer(self._dur, lambda: setattr(self, '_done', True))
            self._t.daemon = True; self._t.start()
        def poll(self):
            return 0 if self._done else None
        def terminate(self):
            self._done = True
            self._t.cancel()
            stop()
        wait = terminate
else:
    def play(path: str, volume: float = 1.0) -> bool:
        try:
            subprocess.Popen(["afplay", "-v", str(volume), path],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except Exception:
            return False
    def stop() -> None: pass
    Popen = lambda path, volume=1.0: subprocess.Popen(
        ["afplay", "-v", str(volume), path],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
```

## Changes in `buddy_bridge.py`

Two `subprocess.Popen(["afplay", …])` sites → `sound.Popen(path, volume=…)`. That's it - the `Popen`-compatible shim keeps the `.poll()` / `.terminate()` contract the bridge expects.

## Changes in `make_sounds.py` and `make_gag_sounds.py`

Already have `MASTER = 0.45` applied at render time. Add a second multiplier from `sounds.json` *before* writing the file (when running on Windows). On macOS, keep the file at `MASTER` and let `afplay -v` handle per-sound tweaks.

```python
# In make_sounds.py, around the write step:
import sys
baked_volume = MASTER
if sys.platform.startswith("win"):
    # read sounds.json if it already exists, pull the per-sound volume
    cfg = {}
    cfg_path = runtime_dir() / "sounds.json"
    if cfg_path.exists():
        cfg = json.loads(cfg_path.read_text())
    per_sound = cfg.get(name, {}).get("volume", 1.0)
    baked_volume = MASTER * per_sound
# multiply samples by baked_volume before writing WAV
```

## Option B: if runtime volume matters

Add `simpleaudio` as a Windows-only dep in `Install-Bridge.ps1`:

```python
if IS_WIN:
    import simpleaudio as sa
    def play(path, volume=1.0):
        wave_obj = sa.WaveObject.from_wave_file(path)
        # simpleaudio has no built-in gain; pre-scale samples:
        import numpy as np, wave
        with wave.open(path, 'rb') as w:
            frames = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
            scaled = (frames * volume).astype(np.int16).tobytes()
            sa.play_buffer(scaled, w.getnchannels(), w.getsampwidth(), w.getframerate())
```

Keep this as a feature-flagged escape hatch in `sound.py`; don't ship it by default.

## How to test this phase

1. Install the bridge (Phase 4).
2. Trigger a hook that plays a sound (e.g. Stop event).
3. Hear the correct sound at the right volume.
4. Trigger a gag (tap the glass): sound plays and overlaps / cuts off correctly.
5. Set `"enabled": false` in `sounds.json`. He should go quiet straight away, with nothing re-run.
6. Unit test: play two sounds back-to-back, assert the second one starts after the first finishes (`.poll()` returns 0 before the second `.Popen`).

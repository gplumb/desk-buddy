# 06 - Audio on Windows (replacing `afplay`)

**Goal:** make the bridge's sound effects work on Windows without adding a heavy dependency.

**Status:** built and running on Windows 11. Still to check: a run on a Mac, because the player and the sound makers are shared.

## Where the sound plays, and how to turn it off

Lump has no speaker, so every sound plays on the computer running the bridge, through its default speaker.

Everything is in `sounds.json`, in the bridge's folder (`%LOCALAPPDATA%\desk-buddy`, or `~/.desk-buddy` on a Mac). Changes take effect straight away, with nothing to re-run or restart:

| Setting | What it does |
|---|---|
| `"enabled": false` | Mutes him. So does sending `off` to `POST /sound` |
| `"volume"` | 1.0 is normal, 0.5 is half and 2.0 is double |
| `"quiet_at_night"` | No sound from midnight to 8am unless you've been around in the last 15 minutes |
| `"moments"` | Which moments make a sound, and which versions he picks from |

The exception is `"voice"` (his pitch, speed and breath). The sounds have to be made again after changing it, which `Install-Bridge.ps1` does.

## How it works

- **`play_sound(path, volume)` in `tools/platform_os.py`** starts a sound and returns at once. On a Mac it runs `afplay`, as before. On Windows it calls `PlaySound` in `winmm.dll`, which is part of Windows. What it returns has the `poll()` and `terminate()` the bridge already used, so `class Sounds` hardly changed.
- **The volume is applied as each sound starts**, to a copy in memory. The longest sound takes about 40 ms.
- **One sound at a time.** Windows allows one per program and starting another stops the first, which is also the bridge's own rule.
- **`make_sounds.py` and `make_gag_sounds.py`** now save in the bridge's folder on either system. They need nothing but Python, and take about 11 s together.
- **`Install-Bridge.ps1`** runs both, and adds `sounds.json` the first time. After that it's never overwritten.

### Why not `winsound`

The first plan was Python's own `winsound`, with the volume built into each file, because `winsound` can't change volume. That meant making the sounds again after every volume change. `winsound` also refuses to play from memory in the background, but `PlaySound` itself allows it, so calling it directly gives a live volume and still needs nothing installed. `simpleaudio` and `pygame` would have been extra dependencies for the same result.

## What we measured

By recording this PC's own output while sounds played:

- Sound comes out 10 to 51 ms after the call. The bridge allows 50 ms (`SOUND_LAG`) when it times a tap gag to the drawings. Bluetooth speakers add their own delay on top, which this doesn't include.
- On the real Lump, the shock gag's sound started within 0.02 s of its target.
- Doubling the volume doubles the level.
- Stopping is immediate, and a new sound replaces the old one.

## How to test

1. `python -m unittest discover -s tests` (`PlaySound` and `GagSoundTest`; they make no noise).
2. `pwsh tools\win\tests\Test-Bridge.ps1` checks the sounds are installed. It restarts the bridge, so you'll hear him wake up.
3. `pwsh tools\win\Test-Sounds.ps1` lists every animation that has a sound. Pick one to see it on Lump and hear it.
4. Tap the glass: the gag's sound should match what he's doing.
5. Change `"volume"` in `sounds.json` and play one again, then set `"enabled": false` and tap him. He should be silent.

`bridge.log` shows each sound played, and why one was skipped.

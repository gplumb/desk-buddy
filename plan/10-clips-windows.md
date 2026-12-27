# 10 - Clips on Windows, and showing what Claude is doing

**Goal:** Lump's extra animations (clips) can be made on Windows, and some of them show what Claude is doing while it works.

**Status:** built and running on Windows 11. All 234 clips convert in about 75 s and play on Lump over Wi-Fi. Still to check: a run on a Mac, because the converter and bridge are shared.

## Where his animations live

- **In the drawings file** (`firmware/data/lump.bin`, 1.3 MB): his 10 moods, the moves between them, fidgets and the tap gags. They're always on the display.
- **Clips** (`design/clips/*.js`): 234 small programs that draw in a browser. The display can't run those, so `export_frames.py` turns each one into a `.clip` file of simple drawing instructions, about 76 KB on average. They're drawings, not images.
- The bridge keeps the `.clip` files in `%LOCALAPPDATA%\desk-buddy\clips` and sends one over Wi-Fi the first time it's needed (0.1 to 0.4 s). The display keeps it in memory until he restarts.

```powershell
python tools\export_frames.py --clip all      # after pulling new or changed clips
python tools\export_frames.py --clip coffee   # just one
```

### Limits

| Limit | Value |
|---|---|
| Clips in the display's memory | 32 at most, 10 of them the tap reactions. When full, he drops the one played longest ago and the bridge sends it again when needed. |
| Size of one clip | 2 MB at most; aim for under 150 KB |
| Space for drawings on the display | 11.9 MB, with 1.3 MB used. All the clips come to 17.8 MB, so they can't all be stored there. |
| Sending | Wi-Fi only, even with the USB cable in |
| Interrupting | Never. A new mood, including "needs you", waits for the clip to end (usually under 10 s). |

## Changes to the converter

- Finds Chrome or Edge, and saves in the bridge's folder.
- Builds its checker with Visual Studio's C++ compiler on Windows ("Desktop development with C++"; Build Tools is enough). Clang on its own didn't find the Windows headers.
- Starts Edge with `--do-not-de-elevate`. Otherwise Edge can start itself again as a new process, and the converter closes the wrong one and leaves Edge running.
- Keeps one connection open for each clip. Opening one for every frame made about 1 clip in 8 fail when several ran at once.
- `--clip all` converts several at a time (`--jobs`), and a failure is reported at once instead of after 15 minutes.

## What sets a clip off while Claude works

`WORK_CLIPS` in `buddy_bridge.py`:

| Claude is... | Clips |
|---|---|
| searching or reading, including `grep` and similar commands | `magnifying_glass`, `telescope`, `treasure_chest` |
| changing files | `typewriter`, `wrench`, `unfinished`, `eraser` |
| starting an agent | `clone`, `mitosis`, `dough` |
| getting an agent's answer (`SubagentStop`, a new hook) | `high_five`, `boomerang` |
| planning | `lightbulb_idea`, `big_brain`, `constellation` |
| waiting on a command for 45 s | `loading`, `metronome`, `slow_motion` |

- They come at most once a minute, and each kind has its own gap of 2 to 10 minutes. The numbers are `WORK_GAP` and `CLIP_EVERY`.
- They don't delay the clips for tests, builds and pushes, or for finishing.
- Searches and edits show once they're done, so a clip doesn't hold up the permission prompt for that same tool. A clip is also dropped if Claude asks for you while it's being sent.
- Every clip restarts the display's own 10-minute count to "long haul", so the bridge now sends that mood itself.
- `"auto_clips": false` in `config.json` turns all of it off.

## How to test

1. `python -m unittest discover -s tests` (`WorkClips` covers the rules above).
2. `Invoke-RestMethod http://127.0.0.1:47823/play -Method Post -Body typewriter`
3. Ask Claude Code to read some files, edit one and start an agent. `bridge.log` shows `clip (search): ...` and so on.

## Changing his built-in drawings

His moods and tap gags are drawn in `design/lump.html`. To change them:

```powershell
python tools\export_frames.py --bake     # writes firmware\data\lump.bin
python tools\ota.py --art                # sends it over Wi-Fi; he restarts
```

`tools\win\Flash.ps1` sends the drawings too, over USB, along with the program.

`--bake` is tested on Windows: with nothing changed, it makes the same `lump.bin` as the one in the repo, byte for byte. Sending has worked from Windows too (phase 03). To go back to the old drawings, restore `lump.bin` from git and send it again.

## Next: more variety while he's busy

**Status:** planned, not started. Start once the work above is committed.

While Claude works he has one loop, 1.2 s long: **typing on a laptop**. (`design/lump.html` calls it "reading a note", which is out of date.) Add five more. Two show what Claude is doing, and the rest of the time he picks at random:

| Loop | When | Idea |
|---|---|---|
| `team` | At least one agent is running | Two small Lumps work beside him while he looks from one to the other |
| `reading` | Claude is searching or reading | He leans over a long page and follows the lines, turning it now and then |
| `working` (today's) | Random mix | Typing on a laptop |
| `scribble` | Random mix | Writing on a big sheet of paper, crossing it out, starting again |
| `hammer` | Random mix | Hammering at a small machine, stopping to check it, hammering again |
| `pace` | Random mix | Walking up and down, thinking, with a turn at each end |

The random mix covers everything else: editing, running commands and thinking. Aim for 3 to 5 s a loop, so they repeat less obviously than typing does. Only the busy state changes.

### Rules for the bridge

- `team` comes first, then `reading`, then the random mix.
- Stay in any loop for at least 15 s. Claude can switch tools every second or two, and each change of loop takes him about a second.
- `reading` ends when Claude uses a different kind of tool, or after 30 s without another search or read.
- Count agents from the start of the `Agent` tool to `SubagentStop`. Forget them when the session ends or goes quiet, in case a stop never arrives.
- In the random mix, change every 30 to 60 s, and never play the same one twice running.
- Don't change during a clip. After a clip, a tap or a permission prompt, carry on with the same loop until it's due to change.
- After 10 minutes, tired typing (`longhaul`) takes typing's place in the mix, and all the others carry on. Otherwise long jobs would lose the variety.
- Keep the names and times at the top of `buddy_bridge.py`, so another random loop only needs drawing and adding to the list.

### What we know

- **Each loop is a mood to the display.** It allows 12 and has 10. Five more makes 15, so raise `MAX_MOODS` in the firmware. 20 leaves room for others.
- **Few moves to draw.** Give all five `working` as their base. He then goes through `working` to reach anything else, so each needs only a move in and a move out. That's ten in all.
- **Storage is no problem.** Today's loops take 8 to 32 KB each, and about 11 MB is free.
- **Tap gags still work.** He uses the `working` version of a gag, but then stays in `working`, so the bridge has to send his loop again after a tap.
- **The "working in the background" dots** only recognise `working` and `longhaul`. The firmware should check the mood's base instead, or the dots show during the new loops.
- **The Mac companion can stay as it is.** It reads `mood` from `/status`, so keep reporting `working` there and only send the new names to the display. `test_lumpbar_frames.py` expects a picture for every mood in `lump.html`, so it needs to skip these five.

### Changes

| File | Change |
|---|---|
| `design/lump.html` | The drawings, five loops, ten moves, and entries in `MOMENTS` and `BASE` |
| `firmware/data/lump.bin` | Baked again |
| `firmware/src/main.cpp` | `MAX_MOODS`, and the dots |
| `tools/buddy_bridge.py` | The rules above, and going back to `working` if the display answers `err unknown mood` (older drawings) |
| `tests/` | The rules, and the Mac companion test |

### Order

1. Draw all five loops and look at them with `--clip scribble --sheet scribble.png` and `--gif`. Nothing reaches Lump yet, so this is the point to approve or change them.
2. Bake, and check that the existing moods and gags haven't changed.
3. Send the **program first**, then the drawings. The old program refuses drawings with more than 12 moods, and he'd have none until the new program arrived.
4. Try each loop on him, for example `s scribble` through `/cmd`.
5. Change the bridge, run the tests, then try it with a real search, a real agent and a longer job.

Make new clips only after the new drawings are on him: every clip lists all his moods, so clips made after this won't load on a display with the old drawings. Clips already made keep working.

To go back, restore `lump.bin` and `main.cpp` from git, then send the drawings first and the program second.

### Unknowns

- Whether scribbling and hammering are easy to tell apart on a 240-pixel screen. Step 1 answers that.
- Whether two small helpers read well at that size in `team`. The fallback is one.
- Whether the display draws `team` fast enough, with three Lumps in every frame. A frame usually takes about 24 ms now (`draw_ms` in `bridge.log`), and he needs about 42 ms or less for the full 24 frames a second.
- Whether `pace` looks right. His feet aren't drawn, so the walk has to come from his bounce and lean. The clips' `kit.walk` does this already.
- Whether the 15 s minimum and the 30 to 60 s changes feel right. That needs a normal day's use.

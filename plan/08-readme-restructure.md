# 08 - README restructure

**Goal:** make the install flow discoverable for Windows users without turning `README.md` into a 400-line OS-matrix wall of text.

## Current README structure

- Title + hero image
- "What he does" (features)
- Scene images
- "Build one" - assumes Mac, assumes Xcode CLT, assumes `brew install platformio`, assumes `tools/mac/flash.sh`, assumes macOS launchd.
- "Calendar, Slack, and sound" - OS-neutral content on `~/.desk-buddy/config.json`.
- "Lump on your Mac" - explicitly Mac-only (menu bar / notch).
- "Make him do something new" - mostly OS-neutral.
- "How the drawing works" - OS-neutral.
- "Where things live" - OS-neutral.
- "Credit and license"

## Proposed structure

**Option A (minimum change, recommended):**

Keep `README.md`, replace the "Build one" section with two short tabs:

```markdown
## Build one

You'll need the **Waveshare / SpotPear ESP32-S3-LCD-1.3** (the "-C" option works).

Choose your OS:

- **macOS** → [docs/install-macos.md](docs/install-macos.md)
- **Windows 10/11** → [docs/install-windows.md](docs/install-windows.md)
- **Linux** → not officially supported (the bridge should work; the sound shim and autostart need adapting - PRs welcome)

The rest of this README (Calendar/Slack/sound, making new clips, how the drawing works) applies to all platforms.
```

Then two files under `docs/`:

- `docs/install-macos.md` - the current "Build one" text, verbatim.
- `docs/install-windows.md` - new. Covers prereqs (Phase 1), flash (Phase 2), Wi-Fi (Phase 3), bridge (Phase 4), hooks (Phase 5).

"Lump on your Mac" stays in `README.md` but gets a one-line note: "(Menu-bar companion is macOS only.)"

**Option B (bigger split):** Rename `README.md` → `README-macOS.md`, write `README-Windows.md`, keep a tiny top-level `README.md` that just points to both. Rejected because it breaks every existing link and screenshot caption on the gallery site.

## `docs/install-windows.md` outline

Target length: ~80 lines, same density as the current Mac section.

```markdown
# Install on Windows 10 / 11

You'll need:

- A **Waveshare / SpotPear ESP32-S3-LCD-1.3-C** prism display.
- A **USB-C data cable** for the first flash.
- **Windows 10 (build 1803+)** or **Windows 11**.
- **Claude Code**.

Open PowerShell 7 (`pwsh`) and from the repo root:

```powershell
# 1. Prereqs: Python, PlatformIO, CH343 driver
tools\win\Install-Prereqs.ps1

# 2. Flash the board (first time only)
tools\win\Flash.ps1

# 3. Install the bridge (auto-starts at log-on)
tools\win\Install-Bridge.ps1

# 4. Put Lump on your Wi-Fi so you can update him wirelessly
tools\win\Setup-WiFi.ps1

# 5. Wire Claude Code hooks in
python tools\install_hooks.py
```

## What's different from macOS

- The **Claude desktop app watcher** (Chat and Cowork status) is macOS only; on Windows Lump reacts to Claude Code hook events only.
- The **menu-bar / notch companion** (`Lump.app`) is macOS only.
- Sounds: per-sound volume is baked into the WAVs at render time. To change it, edit `%LOCALAPPDATA%\desk-buddy\sounds.json` and re-run `python tools\make_sounds.py`.
- The bridge runs as a Scheduled Task named `DeskBuddyBridge`. To pause it, `Stop-ScheduledTask -TaskName DeskBuddyBridge`.
- The runtime dir is `%LOCALAPPDATA%\desk-buddy\` (not `~/.desk-buddy`).

## Troubleshooting

- **"No CH343 serial port found."** Install the WCH CH343SER driver (Phase 1 script does this). Check Device Manager → Ports.
- **Flash fails mid-way with checksum errors.** Try `Flash.ps1 -Pacing`, which sends the data in small, spaced-out chunks.
- **`lump.local` doesn't resolve.** Some networks block mDNS. Use `python tools\ota.py --host 192.168.x.y` with the IP shown by `Setup-WiFi.ps1`, which also offers to save it.
- **Scheduled Task doesn't start at log-on.** `Get-ScheduledTask DeskBuddyBridge | Get-ScheduledTaskInfo` - check `LastRunTime`. Logs are in `%LOCALAPPDATA%\desk-buddy\bridge.out`.
```

## Files to touch

| File | Change |
|---|---|
| `README.md` | Replace "Build one" section with the OS chooser. Add the "macOS only" note to the "Lump on your Mac" section. |
| `docs/install-macos.md` | New. Copy the old "Build one" text verbatim. |
| `docs/install-windows.md` | New (outline above). |
| `README-Windows.md` | Don't create - redundant with `docs/install-windows.md`. |

## How to test this phase

1. Hand the README to someone who hasn't seen the project.
2. They can get to the right install doc in one click.
3. All existing links in the gallery, `.github/workflows/gallery.yml`, and image captions still resolve.

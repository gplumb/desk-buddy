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

## Windows scripts to document

What exists in `tools\win` today. Check this list against the folder before writing the README.

**For users:**

| Script | What to tell people | Options |
|---|---|---|
| `Check-Device.ps1` | Is Lump plugged in, and on which COM port? Start here if anything can't find him. | none |
| `Flash.ps1` | Build and flash over USB. First install, or recovery. | `-Port`, `-NoArt`, `-Pacing` |
| `Setup-WiFi.ps1` | Put him on 2.4 GHz Wi-Fi, or change network. Needs the USB cable. | `-Port`, `-Forget` |
| `ForceUpdate.ps1` | Resend everything over Wi-Fi, even if unchanged. For everyday updates use `tools\ota.py`, which only sends what changed. | `-Art`, `-App`, `-Address` |
| `Install-Bridge.ps1` | Install the bridge, or update it after pulling changes. Safe to run again, and doesn't need an administrator PowerShell. | `-Uninstall` |
| `Pause-Bridge.ps1` | Stop the bridge until you resume it or next log on, for example to use the USB port yourself. | none |
| `Resume-Bridge.ps1` | Start it again. | none |
| `Test-Sounds.ps1` | A menu of every animation that has a sound: pick one to see it on Lump and hear it on the PC. `-Play shock` plays just one. | none |
| `Open-Settings.ps1` | Open `config.json` (calendar, Slack and so on) in Notepad, creating it if needed. The bridge picks up changes without a restart. | none |

`Flash.ps1` and `Setup-WiFi.ps1` pause the bridge themselves, so people don't need to do it first. With two boards plugged in, both stop and ask for `-Port`.

**Internal, for "Where things live" only:**

| File | What it is |
|---|---|
| `tools/win/Find-Board.ps1` | Finds Lump's COM port for `Flash.ps1` and `Setup-WiFi.ps1`. |
| `tools/win/keep_running.py` | What the scheduled task runs: starts the bridge again if it crashes. |
| `tools/platform_os.py` | The macOS and Windows differences, shared by the bridge, `wifi_setup.py` and `ota.py`. |
| `tools/win/tests/` | `Test-Flash.ps1`, `Test-SetupWiFi.ps1` and `Test-ForceUpdate.ps1` don't touch Lump. `Test-Bridge.ps1` stops and restarts the installed bridge. |

**Still to come, so don't document as working yet:** `Install-Prereqs.ps1` (01), `appwatch.py` (09).

## `docs/install-windows.md` outline

Target length: ~80 lines, same density as the current Mac section.

```markdown
# Install on Windows 10 / 11

You'll need:

- A **Waveshare / SpotPear ESP32-S3-LCD-1.3-C** prism display.
- A **USB-C data cable** for the first flash.
- **Windows 10 (build 1803+)** or **Windows 11**.
- **Claude Code**.
- **Visual Studio** or its free **Build Tools**, with "Desktop development with C++", for his extra animations (step 6).

Open PowerShell 7 (`pwsh`) and from the repo root:

```powershell
# 1. Prereqs: Python, PlatformIO, CH343 driver
tools\win\Install-Prereqs.ps1        # not written yet (01)

# 2. Plug him in, check Windows sees him, and flash (first time only)
tools\win\Check-Device.ps1
tools\win\Flash.ps1

# 3. Put him on your Wi-Fi, for clips and wireless updates
tools\win\Setup-WiFi.ps1

# 4. Install the bridge (starts at log-on)
tools\win\Install-Bridge.ps1

# 5. Connect Claude Code, in the terminal and the desktop app's Code tab
python tools\install_hooks.py

# 6. Optional: his extra animations (needs Visual Studio's C++ tools)
python tools\export_frames.py --clip all
```

After that, he can run from any USB charger. To update him: `python tools\ota.py`.
To update the bridge after pulling changes: `tools\win\Install-Bridge.ps1`.

## What's different from macOS

- **Chat and Cowork status** comes from a small helper that reads the Claude desktop app's labels (09). It needs no permission prompt, but it can't see the app when its window is closed to the tray.
- The **menu-bar / notch companion** (`Lump.app`) is macOS only.
- Sounds play on the PC, because Lump has no speaker. `"enabled": false` in `sounds.json` mutes him.
- `"volume"` in the same file changes how loud he is, straight away. After changing `"voice"`, run `Install-Bridge.ps1` again to remake his sounds.
- The bridge runs as a Scheduled Task named `DeskBuddyBridge`. `Pause-Bridge.ps1` and `Resume-Bridge.ps1` stop and start it.
- The runtime dir is `%LOCALAPPDATA%\desk-buddy\` (not `~/.desk-buddy`).

## Troubleshooting

- **"No CH343 COM port found."** Run `Check-Device.ps1`. The usual causes are a charge-only cable or a missing driver; the driver is in the repo at `drivers\win\Driver\SETUP.EXE`.
- **"More than one board could be Lump."** Unplug the others, or add `-Port COM3` with his port.
- **"Doesn't answer like Lump" during Wi-Fi setup.** It's the wrong port, or he hasn't been flashed yet. Your password wasn't sent.
- **Lump isn't reacting.** Open `http://127.0.0.1:47823/status`: `device` should be true, and `link` says `usb` or `wifi`. If the page doesn't open, run `Resume-Bridge.ps1`.
- **His colour doesn't follow your usage limits.** In `/status`, `usage_watch` should say `ok`; otherwise it says what went wrong.
- **He never plays clips.** They need Wi-Fi and the files made in step 6. `bridge.log` says why if one can't be sent.
- **"Windows won't let this session change the scheduled task."** Run `Install-Bridge.ps1` once from an administrator PowerShell.
- **Flash fails mid-way with checksum errors.** Try `Flash.ps1 -Pacing`, which sends the data in small, spaced-out chunks.
- **`lump.local` doesn't resolve.** Some networks block mDNS. `Setup-WiFi.ps1` offers to save his IP address instead. For a one-off, use `ForceUpdate.ps1 -Address` or `ota.py --host`.
- **Scheduled Task doesn't start at log-on.** `Get-ScheduledTask DeskBuddyBridge | Get-ScheduledTaskInfo` - check `LastRunTime`. Logs are in `%LOCALAPPDATA%\desk-buddy`: `bridge.log`, and `bridge.out` for crashes.
```

## Files to touch

| File | Change |
|---|---|
| `README.md` | Replace "Build one" section with the OS chooser. Add the "macOS only" note to the "Lump on your Mac" section. Add the new files to "Where things live". Give the Windows folder and commands beside `~/.desk-buddy` and `python3` in the shared sections. |
| `docs/install-macos.md` | New. Copy the old "Build one" text verbatim. |
| `docs/install-windows.md` | New (outline above). |
| `README-Windows.md` | Don't create - redundant with `docs/install-windows.md`. |

## How to test this phase

1. Hand the README to someone who hasn't seen the project.
2. They can get to the right install doc in one click.
3. Every script and option named in the docs exists, and every user script in `tools\win` is mentioned.
4. All existing links in the gallery, `.github/workflows/gallery.yml`, and image captions still resolve.

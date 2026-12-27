# Lump on Windows - High-Level Plan

Port the `desk-buddy` project so a Windows 10/11 user with an **ESP32-S3-LCD-1.3-C** can flash the device, run the bridge, update over Wi-Fi, and get Claude Code hooks wired in - **without Xcode and without coupling to any IDE**. Every step must work from a terminal (PowerShell 7 or Git Bash) or a double-clickable `.ps1` / `.cmd`.

---

## 1. What the project is (one-paragraph refresher)

Lump is a Mac bridge (Python) + an ESP32-S3 firmware (Arduino via PlatformIO) + a Claude Code hook layer + an optional macOS menu-bar mirror. The Mac bridge listens on `127.0.0.1:47823`, receives Claude Code hook events over HTTP, watches the Claude desktop app (via a tiny Swift Accessibility helper), merges calendar/Slack signals, and pushes state to the board over USB-serial. Day-to-day updates go over Wi-Fi (OTA); USB is only for first-flash and Wi-Fi provisioning. See `README.md`.

## 2. Why this isn't just "run the Python on Windows"

The firmware itself is portable - PlatformIO + Arduino-ESP32 build identically on Windows. Everything else assumes macOS primitives:

| Area | macOS primitive used today | Windows equivalent needed |
|---|---|---|
| **Serial port discovery** | `/dev/cu.usbmodem*` globbing | `COM*` enumeration via `pyserial.tools.list_ports` |
| **USB-serial driver** | Apple's built-in CDC-ACM (the CH343 chip auto-attaches) | **WCH CH343SER driver must be installed manually** (biggest UX gotcha) |
| **Flashing pacing** | `paced_esptool.py` works because of the Mac driver quirk | Needs re-testing on CH343 Windows driver; pacing likely still helpful but tunables may differ |
| **Background service** | `launchctl bootstrap/bootout` + LaunchAgent plist | Task Scheduler "At log on" trigger, or Startup folder shortcut, or NSSM - pick one |
| **Audio playback** | `subprocess.Popen(["afplay", …])` | Replace with `winsound.PlaySound`, `playsound3`, or a tiny cross-platform helper |
| **Claude desktop app watching** | `tools/appwatch/main.swift` using macOS Accessibility API | A Python helper using UI Automation, posting the same report to `/app`. Comes after the hooks; until then the bridge runs fine without it. See `09-appwatch-windows.md`. |
| **App in front and Code session on screen** (`Focus` in `buddy_bridge.py`) | `lsappinfo`, `ps`, `~/Library/Logs/Claude` | Windows API for the front window; the app's log and session files under `%LOCALAPPDATA%`. See `04-bridge-install-windows.md`. |
| **Menu-bar / notch companion** (`lumpbar`) | SwiftUI `.app` built with `swiftc`, run from `~/Applications` | **Out of scope.** macOS-only feature. Windows users get the physical device only. |
| **Shell scripts** (`flash.sh`, `install_bridge.sh`, `build.sh`, `export_stl.sh`) | Bash + `launchctl` + `codesign` + `/usr/bin/jq`, previously at `tools/` | Moved to `tools/mac/` (Python stays flat under `tools/`, OS-specific shells live in `tools/mac/` or `tools/win/`). Add PowerShell 7 (`.ps1`) siblings under `tools/win/` for Windows. |
| **Status-line helper** (`statusline.sh`) | Bash + `jq` + `curl` | Not needed. The bridge gets the usage limits from `claude -p "/usage"`. |
| **Hook installer** (`install_hooks.py`) | Hardcodes a curl command: `curl -s -m 1 -o /dev/null … \|\| true` | Detect OS: on Windows start `cmd.exe` directly, which runs `curl.exe` (Win10+ ships it). See `05-hooks-and-statusline.md` |
| **Time zone probe** (`wifi_setup.py`) | Reads `/etc/localtime` footer | `tzlocal` for the zone name, then the last line of that zone's `tzdata` file, which is the POSIX rule |
| **SSID probe** (`wifi_setup.py`) | `ipconfig getsummary en0` (macOS-specific flag) | `netsh wlan show interfaces` parsed for `SSID`; blank if Wi-Fi is off or location access is denied |
| **Runtime dir** | `~/.desk-buddy/` | `%LOCALAPPDATA%\desk-buddy\` (keep `~/.desk-buddy` as fallback for WSL / Git Bash users) |
| **`~/Library/LaunchAgents/…plist`** | Pause-the-bridge-while-flashing trick in `flash.sh` and `wifi_setup.py` | Stop/start the Scheduled Task (or the NSSM service) around the serial session |
| **Xcode CLT dependency** (README) | Needed for Swift helpers and `codesign` | **Not required** on Windows - document that and remove it from install prerequisites |
| **Chromium browser for `--bake`** (`export_frames.py`; `lumpbar/bake.py` is out of scope) | `open -a 'Google Chrome' --headless` style | Prefer **Microsoft Edge** on Windows - it ships pre-installed on Windows 11, is the same Chromium codebase, and accepts every flag the baker passes. Extend the `CHROME` resolver to probe `msedge.exe` at `%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe` (then the `%ProgramFiles%` fallback) in addition to `chrome.exe`. Chrome still wins if both are installed; the `CHROME` env var remains the override. |
| **File watching** | bridge's `kqueue`-based watch on `~/.desk-buddy/config.json` | Python already uses polling or `os.stat` mtime; verify it isn't `select.kqueue` anywhere |

## 3. Non-goals (what we're explicitly NOT doing)

- **No Windows version of `lumpbar`** (the menu-bar / notch companion). macOS-only. Not revisiting.
- **No WSL path.** The user asked for Windows. WSL would work but requires USB-over-IP for the serial port (`usbipd-win`) - a worse experience than native Windows. Keep WSL as a documented alternative only.
- **No IDE coupling.** No VS Code tasks, no CLion configs, no PlatformIO IDE requirement. Everything invokable from a plain terminal.
- **No Chocolatey/Scoop mandate.** We'll recommend `winget` (ships with Windows 11 and recent Win 10) for installs but each step must have a manual-download fallback.

## 4. Chosen approach (and the alternatives considered)

### Toolchain
- **PlatformIO Core (CLI) via pip**, not PlatformIO IDE. `python -m pip install platformio` and `pio` on PATH. This matches the `Mac` flow (which also uses `pio run` under the hood) and avoids pinning to VS Code.
  - *Rejected:* ESP-IDF directly (would rewrite the Arduino-based firmware), Arduino IDE (GUI coupling), platformio-ide (VS Code coupling).
- **Python 3.11+ from python.org or `winget install Python.Python.3.12`.** Required by the existing scripts.
- **Git Bash OR PowerShell 7.** Scripts will be provided in PowerShell; existing `.sh` scripts continue to work in Git Bash where possible, but the Windows-blessed path is `.ps1`.

### Runtime location
`%LOCALAPPDATA%\desk-buddy\` (e.g. `C:\Users\gplum\AppData\Local\desk-buddy\`) - NOT the user profile root, NOT OneDrive. Abstract behind a `runtime_dir()` helper so both macOS and Windows code paths stay in one Python file.

### Autostart
**Task Scheduler** with an "At log on" trigger running `%LOCALAPPDATA%\desk-buddy\venv\Scripts\pythonw.exe %LOCALAPPDATA%\desk-buddy\keep_running.py`, which runs the bridge and restarts it if it crashes. Rationale:
- Built-in; no third-party dependency.
- Scriptable from PowerShell (`Register-ScheduledTask`).
- Survives reboots; runs as the user (no SYSTEM privileges, so it can reach HKCU + user's temp dir for state).
- *Rejected:* NSSM (extra download + admin), Startup folder shortcut (works but no restart-on-crash), Windows Service (needs admin + session-0 isolation complicates USB access).

### Audio
`winsound.PlaySound(path, SND_FILENAME | SND_ASYNC)` from the standard library. Works for `.wav` which is what `make_sounds.py` already produces. No extra dependency. Wrap `afplay` call site in a tiny `tools/sound.py` module with `play(path, volume)` - note that `winsound` does not support per-call volume, so volume has to be baked in at WAV-render time or we use a slightly heavier dependency (`simpleaudio`, `pygame.mixer`). Decision: bake volume at render time in `make_sounds.py` and keep the dependency footprint zero. Covered in detail in `06-bridge-audio.md`.

### Hook command
Rewrite `install_hooks.py` to detect the OS and emit:
- **macOS/Linux:** current `curl … || true` string.
- **Windows:** `cmd.exe` started directly through the hook's `args`, running `curl.exe`. It doesn't depend on Git Bash or PowerShell, and stays quiet when the bridge is down. See `05-hooks-and-statusline.md`.
  - `curl.exe` ships with Windows 10 1803+; no install needed.

## 5. Phases (what shipping order)

1. **Phase 0 - branch & diagnostics** *(done: branch `Windows` exists; CRLF-diff noise documented in `07-git-crlf.md`)*.
2. **Phase 1 - driver + first flash.** The user can plug the board in, install the CH343 driver, run a Windows flash script, and see Lump animate from the baked-in art. Covered in `01-prereqs-and-drivers.md`, `02-flashing-windows.md`.
3. **Phase 2 - Wi-Fi provisioning.** `Setup-WiFi.ps1` wraps `wifi_setup.py`, with the OS differences in a shared `platform_os.py`. Covered in `03-wifi-provisioning-windows.md`.
4. **Phase 3 - bridge installation.** Python venv, Windows runtime dir, Scheduled Task, pause/resume around flashes. Covered in `04-bridge-install-windows.md`.
5. **Phase 4 - Claude Code hooks.** `install_hooks.py` cross-platform rewrite. Covered in `05-hooks-and-statusline.md`.
6. **Phase 5 - audio.** Swap `afplay` with a cross-platform shim; bake volume into WAVs for Windows. Covered in `06-bridge-audio.md`.
7. **Phase 6 - Chat and Cowork status.** A UI Automation version of `appwatch`. Covered in `09-appwatch-windows.md`.
8. **Phase 7 - clips and working loops** *(clips done, working loops next)*. Making clips on Windows, and showing what Claude is doing. Covered in `10-clips-windows.md`.
9. **Phase 8 - cleanup.** README split into `README.md` (shared) + `README-macOS.md` + `README-Windows.md`, or an OS matrix in one file. Covered in `08-readme-restructure.md`.

## 6. Acceptance criteria (how we'll know v1 is done)

- From a clean Windows 11 install with only `winget`, the user can:
  1. Run one `.ps1` to install prereqs (Python, PlatformIO CLI, CH343 driver prompt).
  2. Plug the board in, run `tools\win\Flash.ps1`, and see Lump animate within ~2 minutes.
  3. Run `tools\win\Setup-WiFi.ps1`, enter SSID + password, see Lump come up at `lump.local`.
  4. Run `tools\win\Install-Bridge.ps1`, and the bridge auto-starts at next log-on.
  5. Run `python tools\install_hooks.py`, open Claude Code, and watch Lump react to session events.
  6. Run `python tools\ota.py` to push a new art bundle wirelessly.
  7. Use Chat or Cowork in the Claude desktop app, and watch Lump react to those too.
- All existing macOS flows remain unchanged.
- No PATH coupling to Xcode, no `.sln` files, no VS Code tasks required.

## 7. Open questions for the user (please answer before Phase 1 starts)

1. **PowerShell 7 or Windows PowerShell 5.1?** PS 7 (`pwsh`) has nicer JSON, ternary, `&&`/`||`, and matches what Claude Code uses on Windows. PS 5.1 is pre-installed. Default proposal: **require PS 7**, provided via `winget install Microsoft.PowerShell`.
2. **Antivirus friction.** Some AV flags `esptool` and the bridge's HTTP listener. Add a note + a `-ExcludePath` helper for Defender? Default: **yes, document + optional helper.**
3. **CH343 driver auto-install.** The WCH driver is signed but requires a click-through. Should the prereqs script download+launch the installer, or just open the WCH download page? Default: **download + launch, with hash check**.
4. **Audio volume ceiling.** OK to bake per-WAV volume at render time, or do you want a runtime slider (requires `pygame`/`simpleaudio`)? Default: **bake at render time (zero-dep).**

## 8. Risks

- **CH343 pacing.** `paced_esptool.py`'s 64-byte / 1 ms gap tuning is a macOS-driver workaround. On Windows with the WCH driver it may be unnecessary (likely faster) or may need different tunables. Will need hardware-in-hand testing before Phase 2 is signed off.
- **Scheduled Task + USB access.** Tasks running as the user should have full access to COM ports, but if the user is locked and the laptop lid is closed, the task may be suspended. Document "stay logged in" or move to a tray-app launcher later.
- **mDNS (`lump.local`).** macOS has Bonjour built in. Windows 10 1803+ supports mDNS natively, but some corporate networks block it. `ota.py` already falls back to `--host <ip>`; document it.
- **Pyserial on Windows + CH343.** `pyserial` has a long history of issues with CH-series chips (DTR/RTS semantics differ). May need a `ser.dtr = False; ser.rts = False` re-ordering for reset-free opens - already set that way in `wifi_setup.py`, so likely fine.
- **Line endings.** The checkout on `D:\code\github\buddy` shows every file "modified" because `core.autocrlf=false` but files are stored with LF. See `07-git-crlf.md` for the fix.

## 9. Document map (what's in `plan/`)

```
plan/
  high-level-plan.md              (this file)
  01-prereqs-and-drivers.md       Python, PS7, PlatformIO, CH343 driver
  02-flashing-windows.md          Flash.ps1 + paced_esptool on Windows COM ports
  03-wifi-provisioning-windows.md Setup-WiFi.ps1 + platform_os.py shared by wifi_setup.py and ota.py
  04-bridge-install-windows.md    %LOCALAPPDATA%, venv, Scheduled Task, pause/resume helpers
  05-hooks-and-statusline.md      install_hooks.py on Windows; usage limits through the CLI
  06-bridge-audio.md              afplay replacement; winsound; volume-baking strategy
  07-git-crlf.md                  .gitattributes + autocrlf stance for this repo
  08-readme-restructure.md        Splitting README; what moves where
  09-appwatch-windows.md          Chat and Cowork status through UI Automation; polling rates
  10-clips-windows.md             Making clips on Windows; clips that show what Claude is doing
```

Each of the per-phase documents is standalone: it opens with its goal, lists exact file-by-file changes, gives drop-in code snippets where possible, and ends with "how to test it."

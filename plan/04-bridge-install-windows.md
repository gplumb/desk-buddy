# 04 - Bridge install on Windows

**Goal:** replace `tools/mac/install_bridge.sh` for Windows. New file: `tools/win/Install-Bridge.ps1`. Same runtime behavior:

- Create a per-user runtime dir with a venv, `bridge.py`, logs, and config.
- Run the bridge at log-on, restart it if it crashes.
- Provide uninstall and pause/resume.

**Status:** built and running on Windows 11. Over USB, Lump follows test events (working, needs you, done); the bridge restarts after a crash, pauses without admin rights and frees the USB port, and used about 0.2% of one core over 20 s. All 78 bridge tests pass on Windows (62 failed before). Moved to a charger, he was back over Wi-Fi 29 s after the cable came out, and the bridge returned to USB when it was plugged in again. It also sees when the Claude app is in front. Still to check: starting at log-on, and a run on a Mac.

## What `install_bridge.sh` does today (macOS)

1. Creates `~/.desk-buddy/` with a venv, installs `pyserial icalendar recurring-ical-events`.
2. Copies `tools/buddy_bridge.py` → `~/.desk-buddy/bridge.py`.
3. Runs `make_sounds.py` and `make_gag_sounds.py` to render WAVs into the runtime dir.
4. Builds `tools/appwatch/main.swift` with `swiftc`, codesigns it (if the signing keychain exists), installs its LaunchAgent plist. *(Windows gets its own helper later - see "Windows mapping" below.)*
5. Writes `~/Library/LaunchAgents/com.deskbuddy.bridge.plist` with `RunAtLoad=true KeepAlive=true`.
6. `launchctl bootstrap` to start it.
7. `curl` the status endpoint to confirm.

## Windows mapping

| macOS | Windows |
|---|---|
| `~/.desk-buddy/` | `%LOCALAPPDATA%\desk-buddy\` (`C:\Users\<u>\AppData\Local\desk-buddy`) |
| `python3 -m venv` | `python -m venv` (same) |
| `pip install pyserial icalendar recurring-ical-events` | Same |
| `make_sounds.py` + `make_gag_sounds.py` | Same, but with volume baked in (see `06-bridge-audio.md`) |
| `swiftc appwatch/main.swift` + codesign + LaunchAgent | **Not in this phase.** The Windows helper is phase 09. Until then the bridge runs fine without `/app` reports. |
| LaunchAgent plist + `launchctl bootstrap` | **Scheduled Task** registered via `Register-ScheduledTask`, triggered `AtLogOn`, running under the current user with `pythonw.exe` (no console window) |
| `launchctl bootout`/`bootstrap` for pause/resume | `Stop-ScheduledTask`/`Start-ScheduledTask`, also exposed as small helper scripts `tools\win\Pause-Bridge.ps1` / `Resume-Bridge.ps1` |
| `--uninstall` | `Unregister-ScheduledTask` + optional `Remove-Item` of `%LOCALAPPDATA%\desk-buddy` with `-Confirm` |
| Logs: `~/.desk-buddy/bridge.out` | `%LOCALAPPDATA%\desk-buddy\bridge.out` (written by the bridge itself) |

## Scheduled Task vs alternatives

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| **Scheduled Task (user context, AtLogOn)** | Built-in. Scriptable. Restarting after a crash needs `keep_running.py`. Runs as user → can touch `%LOCALAPPDATA%` and COM ports. | Does not run when no user is logged in (OK - Lump needs the user anyway). | **Chosen.** |
| Startup folder shortcut | Simplest | No restart-on-crash; no pause/resume handle. | No. |
| Windows Service | Robust | Session 0 isolation complicates COM access; needs admin to install. | No. |
| NSSM wrapper | Nice crash recovery | Extra third-party binary; admin to install. | No. |
| Autorun registry key | Built-in | Same drawbacks as Startup folder. | No. |

## How it's put together

`Install-Bridge.ps1` creates the venv, copies `bridge.py`, `platform_os.py` and `keep_running.py` into the runtime folder, registers the task and waits for Lump to connect. Sounds aren't rendered yet; that comes with `06-bridge-audio.md`, and the bridge is silent until then.

Things we learned on the way:

- **Task Scheduler doesn't restart a crashed program.** `-RestartCount` only covers one that couldn't be started: after killing the bridge, nothing had happened 72 s later. So the task runs `tools/win/keep_running.py`, which starts the bridge again within a few seconds.
- **Stopping the task only ends the process it started.** At first the bridge stayed behind and kept COM3. `keep_running.py` now puts itself and the bridge in a Windows job that ends them together.
- **A task made as administrator can't be changed from a normal PowerShell.** The installer now gives your account control of the task, so later runs work from either. If it still isn't allowed to, it says so, restarts the old bridge and stops.
- **The installer is safe to run again.** It installs packages before stopping the bridge, and makes the venv again if it's broken. Tested from normal and administrator sessions, with a broken venv, and with `-Uninstall` twice in a row.
- **`pythonw.exe` has no output.** `sys.stderr` is `None`, which crashed the bridge at startup. It now writes crashes to `bridge.out` itself.
- **Windows lets two programs share a port** when address reuse is on, so the bridge turns that off. A second copy stops before touching the board.
- **COM ports are exclusive.** On Wi-Fi, the bridge only moves to USB once the port really opens, so another program using COM3 no longer makes it drop Wi-Fi every few seconds.

## Config file

`buddy_bridge.py` reads `~/.desk-buddy/config.json` today. Change it (one place) to use `platform_os.runtime_dir() / 'config.json'`. Everything else - slack token, calendar URL, VIPs - stays the same.

## USB port discovery

`Device.usb_ports()` in `buddy_bridge.py` only searches `/dev/cu.usbmodem*`, so on Windows it would never find the board's COM port and could only use Wi-Fi. Change it to return `platform_os.list_serial_ports()` (added in phase 03), which keeps the same search on macOS. `install_bridge.sh` must then copy `platform_os.py` next to `bridge.py` as well.

## What you're looking at (`Focus`)

The bridge tracks whether the Claude app is in front and which Code session it shows, so Lump doesn't call you over to something you're already reading. This is in the bridge itself, separate from `appwatch`, and uses macOS commands and folders today.

| Today | Windows |
|---|---|
| `lsappinfo front` / `info` for the front app | `GetForegroundWindow`, then the process path, through `ctypes` |
| `ps` in `account_of_pid()` to read `--user-data-dir` | Treat as `personal` for now |
| `~/Library/Logs/Claude/main*.log` | `%LOCALAPPDATA%\Claude\logs\main*.log` |
| `~/Library/Application Support/Claude*/claude-code-sessions` | `%LOCALAPPDATA%\Claude-Data\claude*\claude-code-sessions` |
| `lsappinfo` in `slack_in_front()` | The same front-window helper, matching `slack.exe` |

- Put the front-window helper in `platform_os.py`. Match the desktop app by its full path, because the Claude Code CLI is also called `claude.exe`.
- Checked on this PC: the log has the same `setFocusedSession` lines, and all 6 session ids in it matched a session file with a `cliSessionId`.
- These folders are from the packaged (MSIX) app. If they're missing, focus tracking should simply stay off.
- `account_of_config()` looks for `/.claude-<name>/` with forward slashes. Make it accept backslashes too, or a second Claude Code profile will be counted as personal.

## How often the bridge polls

| What | Today | On Windows |
|---|---|---|
| App in front, and the app's log | 1.5 s, starting two processes each time | 2 s. The front-window call takes about 0.03 ms and starts nothing; the log is only read when it has grown |
| USB cable, while on Wi-Fi | 5 s | Keep: listing ports takes about 2.5 ms |
| Reconnecting when Lump can't be found | about 3 s | 3 s for the first minute, then 15 s, so an unplugged Lump doesn't mean constant network lookups |
| Main loop | 1 s | Keep, but check it does no disk or network work when idle |
| Slack / calendar | 20 s / 5 min | Keep, and only when configured |

Keep each of these as a named constant at the top of `buddy_bridge.py` (the 2 s one as `FOCUS_EVERY`), so they're easy to change.

Claude Code status isn't polled at all: hooks push it to the bridge. The slower reconnect would apply to macOS too, as the code is shared.

## Pause/resume helpers (small, documented)

`Pause-Bridge.ps1` stops the task until `Resume-Bridge.ps1` or the next log-on.

These are for people. `wifi_setup.py` pauses the task through `platform_os.pause_bridge()` / `resume_bridge()`, and `Flash.ps1` stops and starts it directly.

## Firewall

The bridge listens on `127.0.0.1` only, so no inbound firewall rule is needed. `ota.py` initiates outbound TCP - also unrestricted. Nothing to change.

## How to test this phase

1. `pwsh tools\win\Install-Bridge.ps1`.
2. `Get-ScheduledTask DeskBuddyBridge` shows `State: Running`.
3. `Invoke-RestMethod http://127.0.0.1:47823/status` returns JSON.
4. Log out, log back in - bridge comes up automatically within ~5 s.
5. `pwsh tools\win\tests\Test-Bridge.ps1` covers crashes, pausing and a second copy, on the installed bridge.
6. `pwsh tools\win\Install-Bridge.ps1 -Uninstall` leaves runtime intact but removes the task.
7. With the Claude app in front, `/status` shows `claude_in_front: true` and the right `code_session`; switch to another app and it turns false within about 2 s.
8. With the bridge running, unplug USB and power Lump from a charger: `link` in `/status` changes to `wifi`. Plug him back in and it returns to `usb`.
9. Leave the bridge idle for 10 minutes. It should average well under 1% of one core.

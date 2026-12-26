# 04 - Bridge install on Windows

**Goal:** replace `tools/mac/install_bridge.sh` for Windows. New file: `tools/win/Install-Bridge.ps1`. Same runtime behavior:

- Create a per-user runtime dir with a venv, `bridge.py`, logs, and config.
- Run the bridge at log-on, restart it if it crashes.
- Provide uninstall and pause/resume.

## What `install_bridge.sh` does today (macOS)

1. Creates `~/.desk-buddy/` with a venv, installs `pyserial icalendar recurring-ical-events`.
2. Copies `tools/buddy_bridge.py` → `~/.desk-buddy/bridge.py`.
3. Runs `make_sounds.py` and `make_gag_sounds.py` to render WAVs into the runtime dir.
4. Builds `tools/appwatch/main.swift` with `swiftc`, codesigns it (if the signing keychain exists), installs its LaunchAgent plist. *(Not relevant on Windows - see "Windows mapping" below.)*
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
| `swiftc appwatch/main.swift` + codesign + LaunchAgent | **Not ported.** The Claude desktop app watcher is macOS only. The bridge tolerates a missing `/app` POST and runs on Claude Code hooks alone. |
| LaunchAgent plist + `launchctl bootstrap` | **Scheduled Task** registered via `Register-ScheduledTask`, triggered `AtLogOn`, running under the current user with `pythonw.exe` (no console window) |
| `launchctl bootout`/`bootstrap` for pause/resume | `Stop-ScheduledTask`/`Start-ScheduledTask`, also exposed as small helper scripts `tools\win\Pause-Bridge.ps1` / `Resume-Bridge.ps1` |
| `--uninstall` | `Unregister-ScheduledTask` + optional `Remove-Item` of `%LOCALAPPDATA%\desk-buddy` with `-Confirm` |
| Logs: `~/.desk-buddy/bridge.out` | `%LOCALAPPDATA%\desk-buddy\bridge.out` (same `StandardOutPath` equivalent via redirection in the task action) |

## Scheduled Task vs alternatives

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| **Scheduled Task (user context, AtLogOn)** | Built-in. Scriptable. Restart on failure via `Settings -RestartInterval` + `-RestartCount`. Runs as user → can touch `%LOCALAPPDATA%` and COM ports. | Does not run when no user is logged in (OK - Lump needs the user anyway). | **Chosen.** |
| Startup folder shortcut | Simplest | No restart-on-crash; no pause/resume handle. | No. |
| Windows Service | Robust | Session 0 isolation complicates COM access; needs admin to install. | No. |
| NSSM wrapper | Nice crash recovery | Extra third-party binary; admin to install. | No. |
| Autorun registry key | Built-in | Same drawbacks as Startup folder. | No. |

## Sketch: `tools/win/Install-Bridge.ps1`

```powershell
#Requires -Version 7.0
[CmdletBinding()]
param([switch]$Uninstall)
$ErrorActionPreference = 'Stop'

$repoRoot = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$runtime  = Join-Path $env:LOCALAPPDATA 'desk-buddy'
$venv     = Join-Path $runtime 'venv'
$task     = 'DeskBuddyBridge'

if ($Uninstall) {
  Unregister-ScheduledTask -TaskName $task -Confirm:$false -ErrorAction SilentlyContinue
  Write-Host "Scheduled task removed (runtime left in $runtime)."
  return
}

# 1. runtime dir + venv
New-Item -ItemType Directory -Force -Path $runtime | Out-Null
if (-not (Test-Path (Join-Path $venv 'Scripts\python.exe'))) {
  python -m venv $venv
}
$py  = Join-Path $venv 'Scripts\python.exe'
$pyw = Join-Path $venv 'Scripts\pythonw.exe'
& $py -m pip install --upgrade --disable-pip-version-check pip
& $py -m pip install --disable-pip-version-check pyserial icalendar recurring-ical-events

# 2. copy the bridge + helpers
Copy-Item (Join-Path $repoRoot 'tools\buddy_bridge.py') (Join-Path $runtime 'bridge.py') -Force
Copy-Item (Join-Path $repoRoot 'tools\platform_os.py')  (Join-Path $runtime 'platform_os.py') -Force

# 3. render sounds (volume baked in per 06-bridge-audio.md)
& $py (Join-Path $repoRoot 'tools\make_sounds.py')
& $py (Join-Path $repoRoot 'tools\make_gag_sounds.py')

# 4. register scheduled task
$action = New-ScheduledTaskAction -Execute $pyw `
  -Argument "`"$(Join-Path $runtime 'bridge.py')`"" `
  -WorkingDirectory $runtime
$trigger  = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet `
  -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
  -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
  -StartWhenAvailable -MultipleInstances IgnoreNew `
  -ExecutionTimeLimit 0  # no limit
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive

Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger `
  -Settings $settings -Principal $principal -Force | Out-Null

Start-ScheduledTask -TaskName $task
Start-Sleep -Seconds 2

try {
  $r = Invoke-RestMethod -Uri 'http://127.0.0.1:47823/status' -TimeoutSec 2
  Write-Host "Bridge up: $($r | ConvertTo-Json -Compress)"
} catch {
  Write-Warning "Bridge did not answer on 127.0.0.1:47823 yet. Check `$env:LOCALAPPDATA\desk-buddy\bridge.out"
}
```

## Config file

`buddy_bridge.py` reads `~/.desk-buddy/config.json` today. Change it (one place) to use `platform_os.runtime_dir() / 'config.json'`. Everything else - slack token, calendar URL, VIPs - stays the same.

## USB port discovery

`Device.usb_ports()` in `buddy_bridge.py` only searches `/dev/cu.usbmodem*`, so on Windows it would never find the board's COM port and could only use Wi-Fi. Change it to return `platform_os.list_serial_ports()` (added in phase 03), which keeps the same search on macOS. `install_bridge.sh` must then copy `platform_os.py` next to `bridge.py` as well.

## Pause/resume helpers (small, documented)

```powershell
# tools/win/Pause-Bridge.ps1
Stop-ScheduledTask -TaskName DeskBuddyBridge -ErrorAction SilentlyContinue
# wait for it to actually release the COM port
Start-Sleep -Milliseconds 800
```

```powershell
# tools/win/Resume-Bridge.ps1
Start-ScheduledTask -TaskName DeskBuddyBridge -ErrorAction SilentlyContinue
```

These are for people. `wifi_setup.py` pauses the task through `platform_os.pause_bridge()` / `resume_bridge()`, and `Flash.ps1` stops and starts it directly.

## Firewall

The bridge listens on `127.0.0.1` only, so no inbound firewall rule is needed. `ota.py` initiates outbound TCP - also unrestricted. Nothing to change.

## How to test this phase

1. `pwsh tools\win\Install-Bridge.ps1`.
2. `Get-ScheduledTask DeskBuddyBridge` shows `State: Running`.
3. `Invoke-RestMethod http://127.0.0.1:47823/status` returns JSON.
4. Log out, log back in - bridge comes up automatically within ~5 s.
5. Kill `pythonw.exe` from Task Manager - it restarts within a minute (Scheduled Task's `-RestartCount 999 -RestartInterval 1 min`).
6. `pwsh tools\win\Install-Bridge.ps1 -Uninstall` leaves runtime intact but removes the task.

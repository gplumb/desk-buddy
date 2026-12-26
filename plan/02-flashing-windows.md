# 02 - Flashing the board on Windows

**Goal:** replace `tools/flash.sh` for Windows users. New file: `tools/windows/Flash.ps1`. Same behavior, Windows primitives.

## What `flash.sh` does today (macOS)

1. Finds a venv under `tools/.venv` (creates one with `esptool` if missing).
2. Picks the first `/dev/cu.usbmodem*` port.
3. Stops the `com.deskbuddy.bridge` LaunchAgent so it releases the serial port.
4. Runs `pio run` to build.
5. Invokes `paced_esptool.py` with bootloader + partitions + boot_app0 + firmware + (optional) art at `0x410000`.
6. On exit, restarts the LaunchAgent.

## What changes on Windows

| macOS step | Windows replacement |
|---|---|
| `tools/.venv` under repo | Same, but use `python -m venv tools\.venv` and activate via `tools\.venv\Scripts\Activate.ps1` |
| Port glob `/dev/cu.usbmodem*` | `Get-PnpDevice -Class Ports` filtered on "CH343" + friendly name parse, OR shell out to Python: `python -c "import serial.tools.list_ports as p; [print(x.device) for x in p.comports() if 'CH343' in (x.description or '')]"` |
| `launchctl bootout/bootstrap` for bridge | `Stop-ScheduledTask -TaskName 'DeskBuddyBridge'` / `Start-ScheduledTask …` (see `04-bridge-install-windows.md`). If the task isn't installed yet (first-time flash), this is a no-op. |
| `~/.platformio/packages/framework-arduinoespressif32/tools/partitions/boot_app0.bin` | Same relative path under `$env:USERPROFILE\.platformio\…`. PlatformIO installs into `%USERPROFILE%\.platformio` on Windows by default. |
| `pio run` | Identical; `pio.exe` on PATH after Phase 1. |
| `paced_esptool.py` | **Does it need pacing on Windows?** Open question. The 64-byte/1 ms workaround exists for macOS's CDC-ACM driver. On Windows the WCH driver may handle bursts fine. Plan: **ship pacing on by default** (safe), **expose `-NoPacing` switch** and document a re-test. |

## Sketch: `tools/windows/Flash.ps1`

```powershell
#Requires -Version 7.0
[CmdletBinding()]
param(
  [string]$Port,
  [switch]$NoArt,
  [switch]$NoPacing,
  [string]$Venv = (Join-Path $PSScriptRoot '..\.venv')
)
$ErrorActionPreference = 'Stop'
$repoRoot = Resolve-Path (Join-Path $PSScriptRoot '..\..')

# 1. venv with esptool
$venvPython = Join-Path $Venv 'Scripts\python.exe'
if (-not (Test-Path $venvPython)) {
  python -m venv $Venv
  & $venvPython -m pip install --disable-pip-version-check esptool pyserial
}

# 2. port
if (-not $Port) {
  $Port = & $venvPython -c @'
import serial.tools.list_ports as p
for x in p.comports():
    if x.description and ('CH343' in x.description or 'USB-Enhanced-SERIAL' in x.description):
        print(x.device); break
'@
}
if (-not $Port) { throw "No CH343 serial port found. Plug the board in with a data cable and check Device Manager." }
Write-Host "[port] $Port"

# 3. pause the bridge if it's installed
$taskName = 'DeskBuddyBridge'
$task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($task) {
  Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
  Start-Sleep -Seconds 1
}

try {
  # 4. build
  Push-Location (Join-Path $repoRoot 'firmware')
  & pio run
  if ($LASTEXITCODE) { throw "pio run failed" }
  Pop-Location

  # 5. flash
  $build = Join-Path $repoRoot 'firmware\.pio\build\buddy'
  $bootApp0 = Join-Path $env:USERPROFILE '.platformio\packages\framework-arduinoespressif32\tools\partitions\boot_app0.bin'
  if (-not (Test-Path $bootApp0)) { throw "boot_app0.bin not found - did `pio run` succeed?" }

  $args = @(
    '--chip','esp32s3','--port',$Port,'--no-stub','--baud','921600',
    'write_flash','--flash_mode','dio','--flash_size','16MB',
    '0x0',    (Join-Path $build 'bootloader.bin'),
    '0x8000', (Join-Path $build 'partitions.bin'),
    '0xe000', $bootApp0,
    '0x10000',(Join-Path $build 'firmware.bin')
  )
  if (-not $NoArt) {
    $art = Join-Path $repoRoot 'firmware\data\lump.bin'
    if (Test-Path $art) { $args += @('0x410000', $art) }
  }
  if ($NoPacing) {
    & $venvPython -I -m esptool @args
  } else {
    & $venvPython -I (Join-Path $repoRoot 'tools\paced_esptool.py') @args
  }
  if ($LASTEXITCODE) { throw "flash failed" }
} finally {
  if ($task) { Start-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue }
}

Write-Host "`nFlashed. Watch the board - he should wake up in about 3 seconds."
```

## `paced_esptool.py` - is it portable?

It is already cross-platform (pure Python, monkey-patches `serial.Serial.write`). **No change required** to make it run on Windows. Only question is whether the tuning is right. Test matrix for Phase 2:

- `CHUNK=64 GAP=0.001` (current default) - baseline.
- `CHUNK=1024 GAP=0` - probably fast enough on Windows + CH343.
- `CHUNK=4096 GAP=0` - stock esptool behaviour.

Decision rule: if CHUNK=4096/GAP=0 completes 3 consecutive flashes with no MD5 mismatches, flip Windows default to `-NoPacing`.

## Permissions / UAC

None of this requires admin. `COM*` ports are user-accessible once the driver is installed.

## How to test this phase

1. Complete Phase 1.
2. Clone the repo on Windows (or use the existing `D:\code\github\buddy` checkout).
3. `pwsh tools\windows\Flash.ps1`.
4. Watch for:
  - Correct port autodetected.
  - `pio run` succeeds.
  - esptool completes without "Checksum error" or "format of received message is invalid".
  - Board reboots and starts drawing Lump.
5. Repeat with `-NoArt`, `-NoPacing`, and explicit `-Port COM9` to prove the flags work.

# 02 - Flashing the board on Windows

**Goal:** replace `tools/mac/flash.sh` for Windows users. New file: `tools/win/Flash.ps1`. Same behavior, Windows primitives.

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

## Shared firmware change: `platform` pin in `firmware/platformio.ini`

Discovered during the first Windows build: `firmware/src/main.cpp` uses `esp_partition_mmap_handle_t` (added in Arduino-ESP32 3.x / ESP-IDF 5.x) AND the public `mbedtls/sha256.h` header (made private in Arduino-ESP32 3.1+ with mbedTLS 3.x). The only PlatformIO `espressif32` line that provides both is **8.0.x** (Arduino-ESP32 3.0.x on IDF 5.1), so `platformio.ini` now pins:

```ini
platform = espressif32@~8.0.0
```

This is a shared change, not Windows-specific. Previously the firmware relied on whatever `platform = espressif32` resolved to at the moment the Mac maintainer last ran `pio run`, which pulled `9.0.0` on a fresh Windows checkout and failed to compile. Pinning makes the build reproducible on both platforms. Mac users should see no behavioural difference from a clean `.pio/` rebuild beyond a one-time toolchain re-download; nothing in the firmware source needed to change.

## Sketch: `tools/win/Flash.ps1`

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

It is already cross-platform (pure Python, monkey-patches `serial.Serial.write`). **No change required** to make it run on Windows. Only question was whether the tuning was right. Test matrix for Phase 2 (run on this checkout, CH343 on COM3, esptool 5.7.0):

| Run | Mode | Art throughput | Art time | Verified |
|---|---|---|---|---|
| A | `CHUNK=64 GAP=0.001` (paced) | 217 kbit/s | 48.7 s | 5/5 |
| B | `CHUNK=1024 GAP=0` | 383 kbit/s | 27.6 s | 5/5 |
| C-1 | `-NoPacing` (stock esptool) | 390 kbit/s | 27.1 s | 5/5 |
| C-2 | `-NoPacing` | 389 kbit/s | 27.2 s | 5/5 |
| C-3 | `-NoPacing` | 388 kbit/s | 27.3 s | 5/5 |

**Decision rule passed:** three consecutive stock-esptool flashes verified every region (bootloader, partitions, boot_app0, firmware, art) with zero checksum or format-invalid errors. Default flipped: `Flash.ps1` now runs stock esptool, and the Mac-style pacing workaround is opt-in via `-Pacing` (not `-NoPacing`). Full-device flash dropped from ~90 s to ~52 s.

## Permissions / UAC

None of this requires admin. `COM*` ports are user-accessible once the driver is installed.

## How to test this phase

1. Complete Phase 1.
2. Clone the repo on Windows (or use the existing `D:\code\github\buddy` checkout).
3. `pwsh tools\win\Flash.ps1`.
4. Watch for:
  - Correct port autodetected.
  - `pio run` succeeds.
  - esptool completes without "Checksum error" or "format of received message is invalid".
  - Board reboots and starts drawing Lump.
5. Repeat with `-NoArt`, `-Pacing`, and explicit `-Port COM9` to prove the flags work.

## Status: complete

Phase 2 proven on Windows 11 with a WCH CH343 board on COM3:

- Driver, port detection, and `Check-Device.ps1` all work (Phase 1 handoff).
- `Flash.ps1` builds via `pio run` and writes bootloader + partitions + boot_app0 + firmware + art, all five hash-verified, in ~52 s with stock esptool.
- Firmware boots and draws Lump's snooze loop (no bridge yet - that's Phase 3/4).
- Parse + unit tests for `Flash.ps1` live in `tools\win\tests\Test-Flash.ps1` (6 asserts, no hardware required).
- Shared `firmware/platformio.ini` pin to `espressif32@~8.0.0` documented above.

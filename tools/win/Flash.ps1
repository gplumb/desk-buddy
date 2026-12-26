#Requires -Version 7.0
<#
Build and flash the desk-buddy firmware over USB on Windows.

Day-to-day you want tools\ota.py (Wi-Fi, delta transfer). This is for a new
partition layout, a first install, or recovery when OTA can't reach the board.

Writes the bootloader, partition table, program (slot app0, made the boot slot)
and - unless -NoArt - his drawings (firmware/data/lump.bin) into the "lump"
partition at 0x410000.

Pacing: Windows + WCH CH343 driver does not need the 64B/1ms chunking workaround
the Mac CDC-ACM driver requires. Default here is stock esptool (~390 kbit/s,
1.8x faster than paced). Pass -Pacing to re-enable the Mac-style workaround if
you see "Checksum error" or "format of received message is invalid". The test
matrix that justified this default is in plan\02-flashing-windows.md.

Requires: PlatformIO (pio.exe on PATH), Python 3.11+, and the WCH CH343SER
driver (see tools\win\Check-Device.ps1).
#>
[CmdletBinding()]
param(
  [string]$Port,                                                           # autodetect if omitted
  [switch]$NoArt,                                                          # skip lump.bin
  [switch]$Pacing,                                                         # force 64B/1ms chunking (Mirroring the Mac workaround to checksum errors)
  [string]$Venv = (Join-Path $PSScriptRoot '..\.venv')
)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path

function Write-Step($text) { Write-Host "[$(Get-Date -Format HH:mm:ss)] $text" -ForegroundColor Cyan }

# 1. venv with esptool + pyserial
$venvPython = Join-Path $Venv 'Scripts\python.exe'
if (-not (Test-Path $venvPython)) {
  Write-Step "Creating venv at $Venv (one-time, ~20s)"
  python -m venv $Venv
  if ($LASTEXITCODE) { throw "python -m venv failed" }
  & $venvPython -m pip install --disable-pip-version-check --quiet esptool pyserial
  if ($LASTEXITCODE) { throw "pip install esptool pyserial failed" }
}

# 2. port: either -Port, or the first CH343 device Windows sees
if (-not $Port) {
  $ch343 = Get-PnpDevice -Class Ports -PresentOnly -ErrorAction SilentlyContinue |
    Where-Object { $_.InstanceId -match 'VID_1A86' -and $_.Status -eq 'OK' } |
    Select-Object -First 1
  if ($ch343) {
    $m = [regex]::Match($ch343.FriendlyName, '\((COM\d+)\)')
    if ($m.Success) { $Port = $m.Groups[1].Value }
  }
}
if (-not $Port) {
  throw "No CH343 COM port found. Run 'pwsh tools\win\Check-Device.ps1' to diagnose."
}
Write-Step "Port: $Port"

# 3. pause the bridge scheduled task while we hold the serial port
# (This is a no-op until Phase 4 installs DeskBuddyBridge.)
$taskName = 'DeskBuddyBridge'
$bridgeTask = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($bridgeTask) {
  Write-Step "Pausing scheduled task $taskName"
  Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
  Start-Sleep -Seconds 1
}

try {
  # 4. build
  Write-Step "pio run (firmware build)"
  Push-Location (Join-Path $repoRoot 'firmware')
  try {
    & pio run
    if ($LASTEXITCODE) { throw "pio run failed (exit $LASTEXITCODE)" }
  } finally { Pop-Location }

  # 5. flash
  $build = Join-Path $repoRoot 'firmware\.pio\build\buddy'
  $bootApp0 = Join-Path $env:USERPROFILE '.platformio\packages\framework-arduinoespressif32\tools\partitions\boot_app0.bin'
  if (-not (Test-Path $bootApp0)) {
    throw "boot_app0.bin not found at $bootApp0 - did pio run succeed?"
  }

  $flashArgs = @(
    '--chip','esp32s3','--port',$Port,'--no-stub','--baud','921600',
    'write_flash','--flash_mode','dio','--flash_size','16MB',
    '0x0',     (Join-Path $build 'bootloader.bin'),
    '0x8000',  (Join-Path $build 'partitions.bin'),
    '0xe000',  $bootApp0,
    '0x10000', (Join-Path $build 'firmware.bin')
  )
  if (-not $NoArt) {
    $art = Join-Path $repoRoot 'firmware\data\lump.bin'
    if (Test-Path $art) {
      $flashArgs += @('0x410000', $art)
    } else {
      Write-Warning "lump.bin missing at $art; flashing without art."
    }
  }

  if ($Pacing) {
    Write-Step "Flashing (paced: CHUNK=64 GAP=1ms)"
    & $venvPython -I (Join-Path $repoRoot 'tools\paced_esptool.py') @flashArgs
  } else {
    Write-Step "Flashing (stock esptool)"
    & $venvPython -I -m esptool @flashArgs
  }
  if ($LASTEXITCODE) { throw "flash failed (exit $LASTEXITCODE)" }
} finally {
  if ($bridgeTask) {
    Write-Step "Resuming scheduled task $taskName"
    Start-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
  }
}

Write-Host ''
Write-Host "Flashed. Watch the board - he should wake up in about 3 seconds." -ForegroundColor Green

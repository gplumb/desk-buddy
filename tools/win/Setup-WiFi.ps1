#Requires -Version 7.0
<#
Put Lump on your Wi-Fi (or take him off it) over USB on Windows.

Finds the board, makes sure tools\.venv has what's needed, then runs
tools\wifi_setup.py, which asks for the network name and password and talks to
the board. The password is typed at a hidden prompt, goes straight to the board
and isn't saved on this PC. There is deliberately no -Password parameter: it
would end up in your PowerShell history.

The network must be 2.4 GHz. Run this again to change network.

  pwsh tools\win\Setup-WiFi.ps1            # set up / change network
  pwsh tools\win\Setup-WiFi.ps1 -Forget    # turn Wi-Fi off again

Requires: Python 3.11+ and the WCH CH343SER driver (see tools\win\Check-Device.ps1).
#>
[CmdletBinding()]
param(
  [string]$Port,                                                           # autodetect if omitted
  [switch]$Forget,                                                         # clear the saved Wi-Fi details
  [string]$Venv = (Join-Path $PSScriptRoot '..\.venv')
)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path

function Write-Step($text) { Write-Host "[$(Get-Date -Format HH:mm:ss)] $text" -ForegroundColor Cyan }

# 1. port: either -Port, or the first CH343 device Windows sees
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

# 2. venv with pyserial + tzlocal (Flash.ps1 makes the same venv, without tzlocal)
$venvPython = Join-Path $Venv 'Scripts\python.exe'
if (-not (Test-Path $venvPython)) {
  Write-Step "Creating venv at $Venv (one-time, ~20s)"
  python -m venv $Venv
  if ($LASTEXITCODE) { throw "python -m venv failed" }
}
# esptool too, so Flash.ps1 finds a complete venv if this script made it
& $venvPython -c "import importlib.util as u, sys; sys.exit(not all(u.find_spec(m) for m in ('serial', 'tzlocal', 'esptool')))"
if ($LASTEXITCODE) {
  Write-Step "Installing Python packages"
  & $venvPython -m pip install --disable-pip-version-check --quiet pyserial tzlocal esptool
  if ($LASTEXITCODE) { throw "pip install pyserial tzlocal esptool failed" }
}

# 3. the prompts and the board (this also pauses the bridge while it holds the port)
$setupArgs = @((Join-Path $repoRoot 'tools\wifi_setup.py'), '--port', $Port)
if ($Forget) { $setupArgs += '--forget' }
& $venvPython @setupArgs
exit $LASTEXITCODE

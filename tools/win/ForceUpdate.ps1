#Requires -Version 7.0
<#
Send Lump his program and drawings over Wi-Fi, even if he already has them.

Runs tools\ota.py --force. For everyday updates run tools\ota.py without
--force: it only sends what changed.

  pwsh tools\win\ForceUpdate.ps1                         # program (built first) and drawings
  pwsh tools\win\ForceUpdate.ps1 -Art                    # just the drawings
  pwsh tools\win\ForceUpdate.ps1 -App                    # just the program (built first)
  pwsh tools\win\ForceUpdate.ps1 -Address 192.168.1.75   # if lump.local can't be found

Keep him powered until it finishes; he restarts after each part. If he doesn't
come back, tools\win\Flash.ps1 recovers him over USB.

Requires: Lump on Wi-Fi (tools\win\Setup-WiFi.ps1), and PlatformIO unless -Art.
#>
[CmdletBinding()]
param(
  [switch]$Art,                                                            # only the drawings
  [switch]$App,                                                            # only the program
  [string]$Address                                                         # name or IP (default: the one Setup-WiFi.ps1 saved)
)

$ErrorActionPreference = 'Stop'
$tools = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path

# ota.py only needs the standard library, so any Python will do
$python = Join-Path $tools '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { $python = 'python' }

$otaArgs = @((Join-Path $tools 'ota.py'), '--force')
if ($Art) { $otaArgs += '--art' }
if ($App) { $otaArgs += '--app' }
if ($Address) { $otaArgs += '--host', $Address }

& $python @otaArgs
exit $LASTEXITCODE

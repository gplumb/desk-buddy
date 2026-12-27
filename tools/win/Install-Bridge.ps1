#Requires -Version 7.0
<#
Install (or update) the desk-buddy bridge on Windows, and start it.

The bridge takes Claude Code's events and tells Lump what to do, over USB or
Wi-Fi. This sets it up in %LOCALAPPDATA%\desk-buddy and registers a scheduled
task, DeskBuddyBridge, that runs it hidden whenever you log on. A second task,
DeskBuddyAppWatch, reads Chat and Cowork status from the Claude desktop app
while its window is open. Run this again after pulling changes, from a normal or
an administrator PowerShell; your config.json and sounds.json are kept.

His sounds play on this PC. To mute him, set "enabled": false in sounds.json.

  pwsh tools\win\Install-Bridge.ps1
  pwsh tools\win\Install-Bridge.ps1 -Uninstall    # remove the tasks, keep the folder

  tools\win\Pause-Bridge.ps1 / Resume-Bridge.ps1  # stop it for now / start it again

Logs, in %LOCALAPPDATA%\desk-buddy: bridge.log, and bridge.out and
appwatch.out for crashes.

Requires: Python 3.11+. To put Lump on Wi-Fi first, run tools\win\Setup-WiFi.ps1.
#>
[CmdletBinding()]
param([switch]$Uninstall)

$ErrorActionPreference = 'Stop'
$tools    = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$runtime  = Join-Path $env:LOCALAPPDATA 'desk-buddy'
$taskName = 'DeskBuddyBridge'
$watchName = 'DeskBuddyAppWatch'
$status   = 'http://127.0.0.1:47823/status'

function Write-Step($text) { Write-Host "[$(Get-Date -Format HH:mm:ss)] $text" -ForegroundColor Cyan }

function Get-NotYours($name) {
  "Windows won't let this session change the scheduled task $name, probably because it was created as administrator. " +
  "Run this script once from an administrator PowerShell; after that a normal one will do."
}

function Get-OurTask($name) { Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue }

function Stop-Bridge {
  $ours = @($watchName, $taskName | Where-Object { Get-OurTask $_ })
  if ($ours) {
    Write-Step "Stopping the bridge"
    $ours | ForEach-Object { Stop-ScheduledTask -TaskName $_ -ErrorAction Stop }
    Start-Sleep -Seconds 1
  }
}

if ($Uninstall) {
  Stop-Bridge
  foreach ($name in $watchName, $taskName) {
    if (Get-OurTask $name) {
      try { Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction Stop } catch { throw "$(Get-NotYours $name) ($_)" }
    }
  }
  Write-Host "Bridge removed. Its folder is still there: $runtime"
  exit 0
}

# 1. Python environment, made again if it's broken (an interrupted install, or that Python was removed)
$null = New-Item -ItemType Directory -Path $runtime -Force
$venv = Join-Path $runtime 'venv'
$python = Join-Path $venv 'Scripts\python.exe'
$works = $false
if (Test-Path $python) {
  try { & $python -c "import pip" *> $null; $works = $LASTEXITCODE -eq 0 } catch { }
}
if (-not $works) {
  Stop-Bridge                                  # it would have files in there open
  Write-Step "Creating venv at $venv (~20s)"
  python -m venv --clear $venv
  if ($LASTEXITCODE) { throw "python -m venv failed" }
}
Write-Step "Installing Python packages"
& $python -m pip install --disable-pip-version-check --quiet pyserial icalendar recurring-ical-events comtypes
if ($LASTEXITCODE) { throw "pip install failed" }

# 2. his voice and sound effects. This also makes sounds.json (which moments make a noise) the first time.
Write-Step "Making his sounds (~10s)"
foreach ($maker in 'make_sounds.py', 'make_gag_sounds.py') {
  $null = & $python (Join-Path $tools $maker)
  if ($LASTEXITCODE) { throw "$maker failed" }
}

# 3. everything that can take a while is done: stop the one that's running, and put the new one in
Stop-Bridge
Copy-Item (Join-Path $tools 'buddy_bridge.py') (Join-Path $runtime 'bridge.py') -Force
Copy-Item (Join-Path $tools 'platform_os.py') $runtime -Force
Copy-Item (Join-Path $PSScriptRoot 'keep_running.py') $runtime -Force
Copy-Item (Join-Path $PSScriptRoot 'appwatch.py') $runtime -Force

# 4. the scheduled tasks: as you, without admin rights, no console window. They run
# keep_running.py, which starts the bridge (or the helper) again if it crashes.
$me = "$env:USERDOMAIN\$env:USERNAME"
$keep = "`"$(Join-Path $runtime 'keep_running.py')`""
$tasks = [ordered]@{
  $taskName  = 'Tells Lump, the desk buddy, what Claude is doing.', $keep
  $watchName = 'Reads Chat and Cowork status from the Claude desktop app for Lump, the desk buddy.', "$keep appwatch.py"
}
$service = New-Object -ComObject Schedule.Service
$service.Connect()
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
foreach ($name in $tasks.Keys) {
  Write-Step "Registering scheduled task $name"
  $task = @{
    TaskName    = $name
    Description = $tasks[$name][0]
    Action      = New-ScheduledTaskAction -Execute (Join-Path $venv 'Scripts\pythonw.exe') `
                    -Argument $tasks[$name][1] -WorkingDirectory $runtime
    Trigger     = New-ScheduledTaskTrigger -AtLogOn -User $me
    Principal   = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
    Settings    = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
                    -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero)
  }
  try {
    $null = Register-ScheduledTask @task -Force -ErrorAction Stop
  } catch {
    foreach ($n in $tasks.Keys) { if (Get-OurTask $n) { Start-ScheduledTask -TaskName $n } }        # carry on with the old ones
    throw "$(Get-NotYours $name) ($_)"
  }
  # A task made as administrator can't be changed from a normal PowerShell: give your account control of it.
  $service.GetFolder('\').GetTask($name).SetSecurityDescriptor("D:(A;;FA;;;SY)(A;;FA;;;BA)(A;;FA;;;$sid)", 0)
  Start-ScheduledTask -TaskName $name -ErrorAction Stop
}

# 5. wait for it to answer, and for Lump
Write-Step "Waiting for the bridge"
$bridge = $null
foreach ($i in 1..15) {
  Start-Sleep -Seconds 1
  try { $bridge = Invoke-RestMethod $status -TimeoutSec 2 } catch { continue }
  if ($bridge.device) { break }
}
if (-not $bridge) {
  throw "The bridge isn't answering. Look in $runtime for bridge.log and bridge.out."
}
Write-Host ''
if ($bridge.device) {
  Write-Host "The bridge is running and connected to Lump over $($bridge.link)." -ForegroundColor Green
} else {
  Write-Warning "The bridge is running but can't find Lump yet. It keeps trying: plug him in by USB, or run tools\win\Setup-WiFi.ps1."
}
exit 0

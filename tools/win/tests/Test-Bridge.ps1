#Requires -Version 7.0
<#
Tests for the installed bridge (tools\win\Install-Bridge.ps1). It really stops,
crashes and restarts the bridge, which is running again at the end. Takes about
20 seconds.

Covers:
  1. The bridge scripts parse, the installed files match the checkout, and his
     sounds are there.
  2. If the bridge dies, it's started again.
  3. Pausing ends every process, however it's done (Pause-Bridge.ps1, or
     schtasks as wifi_setup.py does), so the USB port is free.
  4. A second copy refuses to start.
  5. The Chat and Cowork helper reports to the bridge, and stopping its task
     ends it.

Run: pwsh tools\win\tests\Test-Bridge.ps1
Exits 0 on all pass, 1 if any fail.
#>

$ErrorActionPreference = 'Stop'
$win = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$runtime = Join-Path $env:LOCALAPPDATA 'desk-buddy'
if (-not (Get-ScheduledTask -TaskName DeskBuddyBridge -ErrorAction SilentlyContinue)) {
  Write-Host 'The bridge is not installed: run tools\win\Install-Bridge.ps1 first.' -ForegroundColor Yellow
  exit 1
}

$pass = 0
$fail = 0

function Test([string]$name, [scriptblock]$block) {
  try {
    & $block
    Write-Host "[pass] $name" -ForegroundColor Green
    $script:pass++
  } catch {
    Write-Host "[fail] $name" -ForegroundColor Red
    Write-Host "       $($_.Exception.Message)" -ForegroundColor Red
    $script:fail++
  }
}

function Assert-True($cond, $what) { if (-not $cond) { throw $what } }

function Get-Bridge([string]$script = '') {
  @(Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" |
    Where-Object { $_.CommandLine -like "*$runtime*$script*" -and ($script -or $_.CommandLine -notlike '*appwatch.py*') })
}

function Test-Answering {
  try { $null = Invoke-RestMethod http://127.0.0.1:47823/status -TimeoutSec 1; $true } catch { $false }
}

function Wait-Until([scriptblock]$cond, [int]$seconds) {
  $end = (Get-Date).AddSeconds($seconds)
  while ((Get-Date) -lt $end) { if (& $cond) { return $true }; Start-Sleep -Milliseconds 300 }
  return [bool](& $cond)
}


Test 'Scripts parse, and the installed copies are up to date' {
  foreach ($f in 'Install-Bridge.ps1', 'Pause-Bridge.ps1', 'Resume-Bridge.ps1') {
    $errs = $null
    $null = [System.Management.Automation.Language.Parser]::ParseFile((Join-Path $win $f), [ref]$null, [ref]$errs)
    Assert-True (-not $errs) "$f`: $errs"
  }
  $pairs = @{ 'bridge.py' = '..\buddy_bridge.py'; 'platform_os.py' = '..\platform_os.py'; 'keep_running.py' = 'keep_running.py'; 'appwatch.py' = 'appwatch.py' }
  foreach ($k in $pairs.Keys) {
    Assert-True ((Get-FileHash (Join-Path $runtime $k)).Hash -eq (Get-FileHash (Join-Path $win $pairs[$k])).Hash) "$k is out of date: run Install-Bridge.ps1"
  }
}


Test 'His sounds and their settings are there' {
  $moments = (Get-Content (Join-Path $runtime 'sounds.json') -Raw | ConvertFrom-Json -AsHashtable).moments
  foreach ($m in $moments.Keys) {
    foreach ($pick in $moments[$m].pick) { Assert-True (Test-Path (Join-Path $runtime "sounds\${m}_$pick.wav")) "${m}_$pick.wav is missing" }
  }
  Assert-True (Test-Path (Join-Path $runtime 'sounds\tap_shock.wav')) 'the tap gag sounds are missing'
}


Test 'Starts again after a crash' {
  Start-ScheduledTask -TaskName DeskBuddyBridge
  Assert-True (Wait-Until { Test-Answering } 15) 'the bridge was not running to begin with'
  Get-Bridge 'bridge.py' | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
  Assert-True (-not (Test-Answering)) 'the bridge survived being killed'
  Assert-True (Wait-Until { Test-Answering } 15) 'it did not come back within 15 s'
}


Test 'A second copy refuses to start' {
  & (Join-Path $runtime 'venv\Scripts\python.exe') (Join-Path $runtime 'bridge.py') *> $null
  Assert-True ($LASTEXITCODE -eq 1) "expected exit code 1, got $LASTEXITCODE"
}


$pauses = [ordered]@{
  'Pause-Bridge.ps1' = { & (Join-Path $win 'Pause-Bridge.ps1') 6> $null }
  'schtasks /End'    = { $null = schtasks /End /TN DeskBuddyBridge }
}
foreach ($how in $pauses.Keys) {
  Test "$how leaves nothing running" {
    Assert-True (Wait-Until { Test-Answering } 15) 'the bridge was not running to begin with'
    try {
      & $pauses[$how]
      $gone = Wait-Until { (Get-Bridge).Count -eq 0 } 3
      Assert-True $gone "$((Get-Bridge).Count) process(es) still running"
    } finally {
      & (Join-Path $win 'Resume-Bridge.ps1') 6> $null
    }
  }
}

Test 'The Chat and Cowork helper reports to the bridge, and stops with its task' {
  Start-ScheduledTask -TaskName DeskBuddyAppWatch
  Assert-True (Wait-Until { (Test-Answering) -and (Invoke-RestMethod http://127.0.0.1:47823/status).app_watcher.trusted } 45) 'no report within 45 s: look in appwatch.out'
  try {
    Stop-ScheduledTask -TaskName DeskBuddyAppWatch
    Assert-True (Wait-Until { (Get-Bridge 'appwatch.py').Count -eq 0 } 3) 'the helper is still running'
  } finally { Start-ScheduledTask -TaskName DeskBuddyAppWatch }
}


Test 'Running again at the end' {
  Assert-True (Wait-Until { Test-Answering } 15) 'the bridge is not answering'
}


Write-Host ''
if ($fail -gt 0) {
  Write-Host "$pass passed, $fail failed" -ForegroundColor Red
  exit 1
}
Write-Host "$pass passed" -ForegroundColor Green
exit 0

#Requires -Version 7.0
<#
Smoke tests for tools\win\Setup-WiFi.ps1. Nothing here talks to the board.

Covers:
  1. Setup-WiFi.ps1 parses cleanly.
  2. It offers -Port and -Forget, and no password parameter.
  3. The scripts it relies on exist in the checkout.
  4. It passes the port and --forget to wifi_setup.py, and returns its exit code.
  5. Finding the board (Find-Board.ps1, shared with Flash.ps1): none, one,
     several, and other makers' or models' devices.

Run: pwsh tools\win\tests\Test-SetupWiFi.ps1
Exits 0 on all pass, 1 if any fail.
#>

$ErrorActionPreference = 'Stop'
$setup = (Resolve-Path (Join-Path $PSScriptRoot '..\Setup-WiFi.ps1')).Path
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path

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

function Assert-True($cond, $what) {
  if (-not $cond) { throw $what }
}


Test 'Setup-WiFi.ps1 parses with no syntax errors' {
  $errs = $null
  $null = [System.Management.Automation.Language.Parser]::ParseFile($setup, [ref]$null, [ref]$errs)
  if ($errs) {
    throw (($errs | ForEach-Object { "line $($_.Extent.StartLineNumber): $($_.Message)" }) -join '; ')
  }
}


Test 'Has -Port and -Forget, and no password parameter' {
  $params = (Get-Command $setup).Parameters.Keys
  Assert-True ($params -contains 'Port') 'missing -Port'
  Assert-True ($params -contains 'Forget') 'missing -Forget'
  Assert-True (-not ($params -match 'pass|pwd|secret')) 'a password parameter would end up in shell history'
}


Test 'Required source paths exist in the checkout' {
  foreach ($r in 'tools\wifi_setup.py', 'tools\platform_os.py', 'tools\win\Check-Device.ps1', 'tools\win\Find-Board.ps1') {
    Assert-True (Test-Path (Join-Path $repoRoot $r)) "missing: $r"
  }
}


Test 'Passes port and --forget on, and returns the exit code' {
  # A copy of the script in a throwaway tree, with a stand-in wifi_setup.py that
  # just reports its arguments. Uses the real venv, so skip if there isn't one.
  $venv = Join-Path $repoRoot 'tools\.venv'
  if (-not (Test-Path (Join-Path $venv 'Scripts\python.exe'))) {
    Write-Host '       (skipped: tools\.venv does not exist yet)' -ForegroundColor Yellow
    return
  }
  $tree = Join-Path $env:TEMP "lump-wifi-test-$([guid]::NewGuid().Guid)"
  $null = New-Item -ItemType Directory -Path (Join-Path $tree 'tools\win') -Force
  try {
    $copy = Join-Path $tree 'tools\win\Setup-WiFi.ps1'
    Copy-Item $setup $copy
    Set-Content (Join-Path $tree 'tools\wifi_setup.py') "import sys; print('ARGS', *sys.argv[1:]); sys.exit(7)"

    $out = & pwsh -NoProfile -File $copy -Port COM99 -Venv $venv 2>&1 | Out-String
    Assert-True ($LASTEXITCODE -eq 7) "expected exit code 7, got $LASTEXITCODE`:`n$out"
    Assert-True ($out -match '(?m)^ARGS --port COM99\s*$') "wrong arguments:`n$out"

    $out = & pwsh -NoProfile -File $copy -Port COM99 -Forget -Venv $venv 2>&1 | Out-String
    Assert-True ($out -match '(?m)^ARGS --port COM99 --forget\s*$') "wrong arguments with -Forget:`n$out"
  } finally {
    Remove-Item $tree -Recurse -Force
  }
}


Test 'Throws the documented error when no board is found' {
  # Get-PnpDevice is replaced with one that finds nothing, so this works with
  # the board plugged in too. It stops before the venv or any prompt.
  $cmd = "function Get-PnpDevice { }; & '$($setup -replace "'", "''")'"
  $out = & pwsh -NoProfile -Command $cmd 2>&1 | Out-String
  Assert-True ($LASTEXITCODE -ne 0) 'expected a non-zero exit code'
  Assert-True ($out -match 'No CH343 COM port found') "expected 'No CH343 COM port found', got:`n$out"
}



Test 'Picks only the right board, and never guesses' {
  # Get-PnpDevice is replaced with these made-up devices.
  $lump    = "[pscustomobject]@{ InstanceId = 'USB\VID_1A86&PID_55D3\1'; FriendlyName = 'USB-Enhanced-SERIAL CH343 (COM3)'; Status = 'OK' }"
  $lump2   = "[pscustomobject]@{ InstanceId = 'USB\VID_1A86&PID_55D3\2'; FriendlyName = 'USB-Enhanced-SERIAL CH343 (COM12)'; Status = 'OK' }"
  $arduino = "[pscustomobject]@{ InstanceId = 'USB\VID_1A86&PID_7523\1'; FriendlyName = 'USB-SERIAL CH340 (COM2)'; Status = 'OK' }"
  $cases = @(
    @{ have = @($arduino, $lump);  want = '^COM3$' },
    @{ have = @($arduino);         want = 'No CH343 COM port found' },
    @{ have = @($lump, $lump2);    want = 'More than one board.*COM3.*COM12' }
  )
  $find = Join-Path $repoRoot 'tools\win\Find-Board.ps1'
  foreach ($c in $cases) {
    $sb = [scriptblock]::Create("function Get-PnpDevice { $($c.have -join '; ') }; & '$($find -replace "'", "''")'")
    try { $out = [string](& $sb) } catch { $out = $_.Exception.Message }
    Assert-True ($out -match $c.want) "expected '$($c.want)', got '$out'"
  }
}


Write-Host ''
if ($fail -gt 0) {
  Write-Host "$pass passed, $fail failed" -ForegroundColor Red
  exit 1
}
Write-Host "$pass passed" -ForegroundColor Green
exit 0

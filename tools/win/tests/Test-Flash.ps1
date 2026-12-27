#Requires -Version 7.0
<#
Smoke tests for tools\win\Flash.ps1 that don't require the board, PlatformIO, or a venv.

Covers:
  1. Flash.ps1 parses cleanly.
  2. The CH343 FriendlyName regex extracts the right COM port.
  3. The paths Flash.ps1 relies on either exist in the checkout or are expected
     to be created later (build output, boot_app0.bin after first pio run).
  4. Flash.ps1 fails with the documented message when no port is found and no
     -Port is supplied, without creating a venv or running pio.

Run: pwsh tools\win\tests\Test-Flash.ps1
Exits 0 on all pass, 1 on first failure.
#>

$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$flash = Resolve-Path (Join-Path $here '..\Flash.ps1')
$repoRoot = (Resolve-Path (Join-Path $here '..\..\..')).Path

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

function Assert-Equal($expected, $actual, $what) {
  if ($expected -ne $actual) { throw "$what`: expected '$expected', got '$actual'" }
}

function Assert-True($cond, $what) {
  if (-not $cond) { throw $what }
}


Test 'Flash.ps1 parses with no syntax errors' {
  $errs = $null
  $null = [System.Management.Automation.Language.Parser]::ParseFile($flash, [ref]$null, [ref]$errs)
  if ($errs) {
    $msg = ($errs | ForEach-Object { "line $($_.Extent.StartLineNumber): $($_.Message)" }) -join '; '
    throw $msg
  }
}


Test 'CH343 FriendlyName regex extracts COM port' {
  $cases = @(
    @{ name = 'USB-Enhanced-SERIAL CH343 (COM5)';  port = 'COM5'  },
    @{ name = 'USB-Enhanced-SERIAL-A CH343 (COM11)'; port = 'COM11' },
    @{ name = 'USB-Enhanced-SERIAL CH343 (COM257)'; port = 'COM257' }
  )
  foreach ($c in $cases) {
    $m = [regex]::Match($c.name, '\((COM\d+)\)')
    Assert-True $m.Success "no match in '$($c.name)'"
    Assert-Equal $c.port $m.Groups[1].Value "wrong port for '$($c.name)'"
  }
}


Test 'FriendlyName without COM parenthesis yields no match' {
  $m = [regex]::Match('USB-Enhanced-SERIAL CH343', '\((COM\d+)\)')
  Assert-True (-not $m.Success) 'regex should not match a FriendlyName missing (COMn)'
}


Test 'Required source paths exist in the checkout' {
  $required = @(
    'firmware',
    'firmware\data\lump.bin',
    'firmware\platformio.ini',
    'tools\paced_esptool.py'
  )
  foreach ($r in $required) {
    $p = Join-Path $repoRoot $r
    Assert-True (Test-Path $p) "missing: $r"
  }
}


Test 'Build output + boot_app0.bin are only expected after first pio run' {
  # We don't assert they exist - we assert that Flash.ps1 names the right paths
  # for them so later errors point the user at the right place.
  $flashText = Get-Content $flash -Raw
  Assert-True ($flashText -match 'firmware\\\.pio\\build\\buddy') 'build dir path not referenced'
  Assert-True ($flashText -match 'framework-arduinoespressif32\\tools\\partitions\\boot_app0\.bin') 'boot_app0 path not referenced'
}


Test 'Flash.ps1 throws the documented error when no port is found' {
  # Point -Venv at an existing python.exe so the venv-create step is skipped
  # (no network, no filesystem churn), and don't pass -Port so port detection
  # runs. With the board unplugged this should throw before any pio or esptool
  # call.
  $existingPython = (Get-Command python -ErrorAction SilentlyContinue)?.Source
  if (-not $existingPython) { throw 'test needs python on PATH' }
  $fakeVenv = New-Item -ItemType Directory -Path (Join-Path $env:TEMP "lump-flash-test-$([guid]::NewGuid().Guid)") -Force
  $fakeScripts = New-Item -ItemType Directory -Path (Join-Path $fakeVenv 'Scripts') -Force
  Copy-Item $existingPython (Join-Path $fakeScripts 'python.exe')

  # Confirm no CH343 is attached before relying on the throw.
  $ch343 = Get-PnpDevice -Class Ports -PresentOnly -ErrorAction SilentlyContinue |
    Where-Object { $_.InstanceId -match 'VID_1A86&PID_55D3' -and $_.Status -eq 'OK' } |
    Select-Object -First 1
  if ($ch343) {
    Remove-Item $fakeVenv -Recurse -Force
    Write-Host '       (skipped: a CH343 is currently attached; cannot test no-port path)' -ForegroundColor Yellow
    return
  }

  $output = ''
  $threw = $false
  try {
    $output = & pwsh -NoProfile -File $flash -Venv $fakeVenv 2>&1 | Out-String
  } catch {
    $threw = $true
    $output = $_.Exception.Message
  }
  Remove-Item $fakeVenv -Recurse -Force

  # pwsh-File surfaces a non-zero exit, not a thrown exception, so check output.
  Assert-True ($output -match 'No CH343 COM port found') "expected 'No CH343 COM port found' in output, got:`n$output"
}


Write-Host ''
if ($fail -gt 0) {
  Write-Host "$pass passed, $fail failed" -ForegroundColor Red
  exit 1
}
Write-Host "$pass passed" -ForegroundColor Green
exit 0

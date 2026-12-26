#Requires -Version 7.0
<#
Smoke test for tools\win\ForceUpdate.ps1: each switch reaches ota.py, always
with --force, and the exit code comes back. Runs a copy of the script against a
stand-in ota.py, so nothing is sent to the board.

Run: pwsh tools\win\tests\Test-ForceUpdate.ps1
Exits 0 on all pass, 1 if any fail.
#>

$ErrorActionPreference = 'Stop'
$tree = Join-Path $env:TEMP "lump-update-test-$([guid]::NewGuid().Guid)"
$null = New-Item -ItemType Directory -Path (Join-Path $tree 'win') -Force
$fail = 0
try {
  $copy = Join-Path $tree 'win\ForceUpdate.ps1'
  Copy-Item (Join-Path $PSScriptRoot '..\ForceUpdate.ps1') $copy
  Set-Content (Join-Path $tree 'ota.py') "import sys; print('ARGS', *sys.argv[1:]); sys.exit(7)"

  $cases = @(
    @{ with = @();                         want = 'ARGS --force' },
    @{ with = @('-Art');                   want = 'ARGS --force --art' },
    @{ with = @('-App');                   want = 'ARGS --force --app' },
    @{ with = @('-Address', '192.0.2.1');  want = 'ARGS --force --host 192.0.2.1' }
  )
  foreach ($c in $cases) {
    $with = $c.with
    $out = (& pwsh -NoProfile -File $copy @with 2>&1 | Out-String).Trim()
    if ($out -eq $c.want -and $LASTEXITCODE -eq 7) {
      Write-Host "[pass] '$with' -> $out" -ForegroundColor Green
    } else {
      Write-Host "[fail] '$with': expected '$($c.want)' and exit 7, got '$out' and exit $LASTEXITCODE" -ForegroundColor Red
      $fail++
    }
  }
} finally {
  Remove-Item $tree -Recurse -Force
}
exit ($fail ? 1 : 0)

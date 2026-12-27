#Requires -Version 7.0
# Open Lump's settings (config.json: calendar, Slack and so on) in Notepad. No restart needed after saving.
$ErrorActionPreference = 'Stop'
$folder = $env:DESKBUDDY_HOME ? $env:DESKBUDDY_HOME : (Join-Path $env:LOCALAPPDATA 'desk-buddy')
$config = Join-Path $folder 'config.json'
if (-not (Test-Path -LiteralPath $config)) {
  $null = New-Item -ItemType Directory -Path $folder -Force
  Set-Content -LiteralPath $config "{`n}"
}
Start-Process notepad.exe -ArgumentList "`"$config`""
Write-Host "Opened $config"

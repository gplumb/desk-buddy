#Requires -Version 7.0
<#
Prints the COM port Lump is on. Used by Flash.ps1 and Setup-WiFi.ps1 when they
aren't given -Port.

Only his exact USB chip counts (CH343, 1A86:55D3): the same maker's other chips
are on many Arduino-style boards. With several matches it stops and lists them,
rather than guess which one to flash or send a Wi-Fi password to.
#>
$ErrorActionPreference = 'Stop'

$boards = @(Get-PnpDevice -Class Ports -PresentOnly -ErrorAction SilentlyContinue |
  Where-Object { $_.InstanceId -match 'VID_1A86&PID_55D3' -and $_.Status -eq 'OK' -and $_.FriendlyName -match '\(COM\d+\)' })

if ($boards.Count -eq 0) {
  throw "No CH343 COM port found. Run 'pwsh tools\win\Check-Device.ps1' to diagnose."
}
if ($boards.Count -gt 1) {
  throw "More than one board could be Lump: $($boards.FriendlyName -join ', '). Unplug the others, or say which with -Port, e.g. -Port COM3."
}
[regex]::Match($boards[0].FriendlyName, '\((COM\d+)\)').Groups[1].Value

#Requires -Version 7.0
# Start the bridge again after Pause-Bridge.ps1.
$ErrorActionPreference = 'Stop'
Start-ScheduledTask -TaskName DeskBuddyBridge
Write-Host 'Bridge started.'

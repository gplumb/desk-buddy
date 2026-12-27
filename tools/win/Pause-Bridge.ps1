#Requires -Version 7.0
# Stop the bridge until Resume-Bridge.ps1 or your next log-on, e.g. to use Lump's USB port yourself.
$ErrorActionPreference = 'Stop'
Stop-ScheduledTask -TaskName DeskBuddyBridge
Write-Host 'Bridge paused. Lump goes his own way after about a minute.'

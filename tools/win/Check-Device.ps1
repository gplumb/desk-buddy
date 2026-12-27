#Requires -Version 7.0
<#
Check that Windows sees the ESP32-S3-LCD-1.3-C board over USB-serial.

Reports, in order:
  1. Whether a CH343 serial device is currently present and OK.
  2. The COM port it was assigned (what flash / wifi_setup / ota need).
  3. Common failure modes with a concrete next step: no USB device at all
     (cable or port), USB device present but no driver bound (driver install),
     or driver bound but device reporting an error (reseat / check cable).

Exits 0 when a healthy CH343 COM port is found, 1 otherwise, so this can be
chained into other scripts (e.g. Flash.ps1).
#>

$ErrorActionPreference = 'Stop'

function Write-Section($text) { Write-Host "`n== $text ==" -ForegroundColor Cyan }
function Write-Ok($text)      { Write-Host "[ok]   $text" -ForegroundColor Green }
function Write-Warn($text)    { Write-Host "[warn] $text" -ForegroundColor Yellow }
function Write-Err($text)     { Write-Host "[err]  $text" -ForegroundColor Red }

# Lump's USB chip, a WCH CH343. (WCH's other chips, 1A86 with another PID, are on many Arduino-style boards.)
$CH343_ID = 'VID_1A86&PID_55D3'

Write-Section 'Looking for a CH343 serial device'

$ch343 = Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue |
  Where-Object { $_.InstanceId -match $CH343_ID }

if (-not $ch343) {
    Write-Err 'No CH343 device is attached.'

    Write-Section 'Is any USB device enumerating at all?'
    $usbCount = (Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue |
        Where-Object { $_.InstanceId -like 'USB\VID_*' }).Count
    Write-Host "Windows currently sees $usbCount USB devices (hubs, HIDs, cameras, etc.)."
    Write-Host ''
    Write-Host 'Try, in order:' -ForegroundColor White
    Write-Host '  1. Plug the board in now (if you haven''t).'
    Write-Host '  2. Swap the cable for a known-good USB-C *data* cable.'
    Write-Host '     Charge-only cables are the #1 cause of this symptom - Lump will'
    Write-Host '     animate from the baked-in art but Windows sees no COM port.'
    Write-Host '  3. Try a different USB port (prefer a rear motherboard port over a hub).'
    Write-Host '  4. Re-run this script.'
    exit 1
}

$found = $false
foreach ($dev in $ch343) {
    Write-Host ''
    Write-Host "Device: $($dev.FriendlyName)"
    Write-Host "  Class:      $($dev.Class)"
    Write-Host "  InstanceId: $($dev.InstanceId)"
    Write-Host "  Status:     $($dev.Status)"

    if ($dev.Status -ne 'OK') {
        Write-Err 'Device is present but not healthy.'
        $problem = (Get-PnpDeviceProperty -InstanceId $dev.InstanceId `
            -KeyName 'DEVPKEY_Device_ProblemCode' -ErrorAction SilentlyContinue).Data
        if ($problem) { Write-Host "  ProblemCode: $problem" }
        Write-Host 'Fixes: unplug/replug, try a different port, or reinstall the CH343 driver' -ForegroundColor White
        Write-Host '       from drivers\win\Driver\CH343SER.INF.' -ForegroundColor White
        continue
    }

    if ($dev.Class -eq 'Ports') {
        # Friendly name looks like "USB-Enhanced-SERIAL CH343 (COM5)" when the
        # driver has bound and claimed a COM number.
        $m = [regex]::Match($dev.FriendlyName, '\((COM\d+)\)')
        if ($m.Success) {
            $port = $m.Groups[1].Value
            Write-Ok "Assigned to $port"
            Write-Host ''
            Write-Host "Next step:" -ForegroundColor White
            Write-Host "  pwsh tools\win\Flash.ps1 -Port $port" -ForegroundColor White
            Write-Host "  (or set the COM port in whichever tool you're running)"
            $found = $true
        } else {
            Write-Warn 'Driver bound but no COM port assigned yet. Unplug/replug and re-run.'
        }
    } else {
        Write-Warn "Device enumerated under class '$($dev.Class)' - expected 'Ports'."
        Write-Host 'The CH343 driver likely isn''t bound. In Device Manager, right-click the' -ForegroundColor White
        Write-Host 'device → Update driver → Browse → point at drivers\win\Driver.' -ForegroundColor White
    }
}

exit ($found ? 0 : 1)

#Requires -Version 7.0
<#
Pick one of Lump's animations that has a sound, and play both. The animation
plays on Lump and the sound on this PC. Needs the bridge to be running.

  pwsh tools\win\Test-Sounds.ps1                # a menu
  pwsh tools\win\Test-Sounds.ps1 -Play shock    # just one, by name or number
  pwsh tools\win\Test-Sounds.ps1 -List          # what there is

Sounds marked "off" still play here, but he doesn't make them by himself. Turn
them on in %LOCALAPPDATA%\desk-buddy\sounds.json. If Lump isn't connected, you
only get the sound.
#>
[CmdletBinding()]
param([string]$Play, [switch]$List)

$ErrorActionPreference = 'Stop'
$bridge = 'http://127.0.0.1:47823'

# Gag:    an animation the bridge knows by name. Lump says when it starts, and the bridge plays its sound in step.
# Moment: a sound in sounds.json. Show is what he does meanwhile: an animation by name, or "s <mood>".
$items = @(
  @{ Name = 'shock';      About = 'Electric shock' }
  @{ Name = 'moto';       About = 'Ring of fire on a motorbike' }
  @{ Name = 'wolf';       About = 'Wolf howl' }
  @{ Name = 'accordion';  About = 'Squashed like an accordion' }
  @{ Name = 'anvil';      About = 'Anvil' }
  @{ Name = 'disco';      About = 'Disco' }
  @{ Name = 'banana';     About = 'Banana peel' }
  @{ Name = 'balloon';    About = 'Balloon pop' }
  @{ Name = 'sneeze';     About = 'Sneeze' }
  @{ Name = 'moon';       About = 'Mooning' }
  @{ Name = 'bomb';       About = 'Cartoon bomb' }
  @{ Name = 'startle';    About = 'Startled awake (a tap at night)' }
  @{ Name = 'prep';       About = 'Meeting prep (a tap before a meeting)' }
  @{ Name = 'prep_alarm'; About = 'Meeting prep with the alarm ringing'; Command = 'e tap_prep_meeting' }

  @{ Name = 'hello';               Show = 'hello';       About = 'Hello, after a long break' }
  @{ Name = 'needs_you';           Show = 's alert';     About = 'Claude needs you' }
  @{ Name = 'still_waiting';       Show = 's waiting';   About = 'Still waiting for you' }
  @{ Name = 'finished';            Show = 's done';      About = 'Finished' }
  @{ Name = 'finished_while_busy'; Show = 's done';      About = 'Finished, with other work still going' }
  @{ Name = 'thanks';              Show = 's working';   About = 'You answered, back to work' }
  @{ Name = 'on_it';               Show = 's working';   About = 'You sent a prompt' }
  @{ Name = 'uh_oh';               Show = 'oops';        About = 'Something failed' }
  @{ Name = 'long_job';            Show = 's longhaul';  About = 'A job of 10 minutes or more' }
  @{ Name = 'fidget';              Show = 'fidget_toss'; About = 'Fidgeting in his sleep' }
  @{ Name = 'goodnight';           Show = 's night';     About = 'Goodnight' }
  @{ Name = 'waking_up';           Show = 's awake';     About = 'Waking up when he connects' }
)

function Send($path, $body) { Invoke-RestMethod "$bridge$path" -Method Post -Body $body -TimeoutSec 20 }

function Show-Items {
  $moments = (Invoke-RestMethod "$bridge/sound").moments
  for ($i = 0; $i -lt $items.Count; $i++) {
    if ($i -eq 0) { Write-Host "`nTap gags" -ForegroundColor Cyan }
    $it = $items[$i]
    $off = ''
    if ($it.Show) {
      if (-not $items[$i - 1].Show) { Write-Host "`nMoments" -ForegroundColor Cyan }
      if (-not $moments.($it.Name).on) { $off = '  (off)' }
    }
    Write-Host ('{0,4}  {1,-20} {2}{3}' -f ($i + 1), $it.Name, $it.About, $off)
  }
  Write-Host ''
}

function Find-Item([string]$choice) {
  $n = 0
  if ([int]::TryParse($choice, [ref]$n)) { if ($n -ge 1 -and $n -le $items.Count) { return $items[$n - 1] } else { return $null } }
  $items | Where-Object Name -eq $choice
}

# Put back whatever the bridge last told him to do.
function Restore-Mood {
  $mood = (Invoke-RestMethod "$bridge/status").sent
  if (-not $mood) { return }
  # he ignores "working" while he looks tired (he may have got there by himself), so ask for something else first
  if ($mood -eq 'working') { $null = Send '/cmd' 's scribble' }
  $null = Send '/cmd' "s $mood"
}

function Start-Item($it) {
  $connected = (Invoke-RestMethod "$bridge/status").device
  if (-not $connected) { Write-Warning "Lump isn't connected, so this is just the sound." }

  if (-not $it.Show) {                                              # a gag
    if (-not $connected) {
      $null = Send '/sound' "play $($it.Name -eq 'prep_alarm' ? 'tap_prep_meeting' : "tap_$($it.Name)_idle")"
      return
    }
    $settings = Invoke-RestMethod "$bridge/sound"
    if (-not $settings.enabled) { Write-Warning 'He is muted, so gags are silent. Enter m to unmute him.' }
    elseif ($settings.moments.tap_gags.on -eq $false) { Write-Warning '"tap_gags" is off in sounds.json, so gags are silent.' }
    if ($it.Command) {
      try { $null = Send '/cmd' $it.Command; Start-Sleep -Seconds 8 } finally { Restore-Mood }
    } else {
      $null = Send '/play' $it.Name                                 # the bridge puts his mood back
    }
    return
  }

  $mood = $it.Show.StartsWith('s ')
  try {
    if ($connected) { $null = Send ($mood ? '/cmd' : '/play') $it.Show }
    $null = Send '/sound' "play $($it.Name)"
    if ($connected -and $mood) { Start-Sleep -Seconds 5 }
  } finally {
    if ($connected -and $mood) { Restore-Mood }
  }
}

try { $status = Invoke-RestMethod "$bridge/status" -TimeoutSec 3 } catch {
  Write-Host "The bridge isn't running. Start it with tools\win\Resume-Bridge.ps1, or install it with tools\win\Install-Bridge.ps1." -ForegroundColor Red
  exit 1
}

if ($List) { Show-Items; exit 0 }
if ($Play) {
  $it = Find-Item $Play
  if (-not $it) { Write-Host "No sound called '$Play'. -List shows them all." -ForegroundColor Red; exit 1 }
  Start-Item $it
  exit 0
}

Show-Items
if (-not $status.sound) { Write-Warning 'He is muted, so gags are silent. Enter m to unmute him.' }
while ($true) {
  $choice = "$(Read-Host 'Number or name (l = list, m = mute on/off, q = quit)')".Trim()
  if ($choice -in '', 'q') { break }
  try {
    if ($choice -eq 'l') { Show-Items; continue }
    if ($choice -eq 'm') { Write-Host "Sound is $(Send '/sound' 'toggle')."; continue }
    $it = Find-Item $choice
    if (-not $it) { Write-Host "There's no '$choice' in the list."; continue }
    Write-Host "$($it.About)..."
    Start-Item $it
  } catch {
    Write-Host "That didn't work: $($_.Exception.Message)" -ForegroundColor Red      # and carry on
  }
}

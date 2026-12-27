# Lump on Windows

To set him up, follow [Build one](../../README.md#build-one) in the main README. This page covers the scripts and what to do when something goes wrong.

Run everything from PowerShell 7, in the repo's main folder.

## Scripts

| Script | What it does | Options |
|---|---|---|
| `Check-Device.ps1` | Says whether Lump is plugged in, and on which COM port. Start here if anything can't find him. | |
| `Find-Board.ps1` | Prints Lump's COM port. `Flash.ps1` and `Setup-WiFi.ps1` use it to find him. | |
| `Flash.ps1` | Builds and flashes him over USB. For the first install, or to recover him. Pauses the bridge while it runs. | `-Port COM3`, `-NoArt` (skip his drawings), `-Pacing` (slower, if a flash fails) |
| `Setup-WiFi.ps1` | Puts him on a 2.4 GHz Wi-Fi network, or changes it. Needs the USB cable. Pauses the bridge while it runs. | `-Port COM3`, `-Forget` (clear his Wi-Fi details) |
| `ForceUpdate.ps1` | Sends everything again over Wi-Fi, even if it hasn't changed. For everyday updates, `python tools\ota.py` sends only what's different. | `-Art`, `-App`, `-Address` |
| `Install-Bridge.ps1` | Installs the bridge, or updates it after you pull changes. | `-Uninstall` (see [Uninstall](../../README.md#uninstall)) |
| `Pause-Bridge.ps1` | Stops the bridge until you resume it or next log in. | |
| `Resume-Bridge.ps1` | Starts it again. | |
| `Test-Sounds.ps1` | A menu of every animation that has a sound. Pick one to see and hear it. | `-Play shock`, `-List` |
| `Open-Settings.ps1` | Opens `config.json` in Notepad, creating it if needed. | |

## What's different from a Mac

- **Files.** The bridge, its settings and its logs are in `%LOCALAPPDATA%\desk-buddy`.
- **Starting up.** The bridge and the Chat and Cowork helper are scheduled tasks, `DeskBuddyBridge` and `DeskBuddyAppWatch`, that start when you log in.
- **Chat and Cowork.** The helper reads button and status labels from the Claude app's window. The app stops updating them when it's minimised or closed to the tray, so Lump ignores it until you open it again. Claude Code isn't affected. The helper checks every 2 seconds; to change that, set `"app_scan_seconds"` in `config.json` (1 or more). There's no need to restart anything.
- **Usage limits.** The bridge asks Claude Code for them, so there's no status line to install.
- **Sounds.** `"volume"` in `sounds.json` takes effect straight away. After changing `"voice"`, run `Install-Bridge.ps1` again to remake his sounds.
- **Menu-bar Lump.** This is macOS only.

## Troubleshooting

`http://127.0.0.1:47823/status` shows what the bridge is doing. Its logs are `bridge.log` and, for crashes, `bridge.out`.

| Problem | Try this |
|---|---|
| A script "is not digitally signed" | Windows blocks scripts from a downloaded ZIP. Use `git clone`, or run `Get-ChildItem tools\win -Recurse -Filter *.ps1 \| Unblock-File`. |
| `pio` isn't recognised | Open a new terminal. If that doesn't help, add the folder pip named when it installed PlatformIO to your PATH. |
| "No CH343 COM port found" | Run `Check-Device.ps1`. It's usually a charge-only cable or a missing driver (`drivers\win\Driver\SETUP.EXE`). |
| "More than one board could be Lump" | Unplug the others, or give his port with `-Port COM3`. |
| Flashing fails part-way | Run `Flash.ps1 -Pacing`. |
| "doesn't answer like Lump" during Wi-Fi setup | It's the wrong port, or he hasn't been flashed yet. Your password wasn't sent. |
| `lump.local` can't be found | Some networks block these names. `Setup-WiFi.ps1` offers to save his IP address instead. For a one-off, use `ForceUpdate.ps1 -Address` or `ota.py --host`. |
| Lump doesn't react | Open the status page. `device` should be `true`. If the page doesn't open, run `Resume-Bridge.ps1`. |
| His colour doesn't follow your usage limits | On the status page, `usage_watch` should be `ok`. Otherwise it says what went wrong. |
| He never plays clips | They need Wi-Fi, and you have to make them first (step 5 in the main README). `bridge.log` says why if one can't be sent. |
| The bridge doesn't start when you log in | Run `Get-ScheduledTask DeskBuddyBridge \| Get-ScheduledTaskInfo` and look at `LastRunTime`. |
| Windows won't let the installer change the scheduled task | Run `Install-Bridge.ps1` once from an administrator PowerShell. |

## Other files

| File | What it is |
|---|---|
| `appwatch.py` | The Chat and Cowork helper. |
| `keep_running.py` | What the scheduled tasks run. It restarts the bridge or helper if it crashes. |
| `tests/` | `Test-Flash.ps1`, `Test-SetupWiFi.ps1` and `Test-ForceUpdate.ps1` don't touch Lump. `Test-Bridge.ps1` restarts the installed bridge. |

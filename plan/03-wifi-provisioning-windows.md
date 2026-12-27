# 03 - Wi-Fi provisioning on Windows

**Goal:** `pwsh tools\win\Setup-WiFi.ps1` puts Lump on Wi-Fi, after which `tools/ota.py` can update him wirelessly. No firmware changes, and macOS behaviour stays the same.

**Status:** working on Windows 11. With the board on USB, `Setup-WiFi.ps1` joined the network, `lump.local` resolved, `ota.py --art` reached him, his clock was set from the internet, and he rejoined on charger power. `ForceUpdate.ps1` then sent both the drawings and the program over Wi-Fi (about 10 s of transfer), and he came back running the new copy. `-Forget` took him off the network, and setting him up again put him back. Still to do: a run on a Mac. The board shows up on COM3 as USB `1A86:55D3`.

## What provisioning does

The script sends one line over USB: network name, password, pairing token and time zone. The board saves them in its own flash, restarts and joins the network as `lump.local`. After that he rejoins by himself whenever he has power.

USB keeps working alongside Wi-Fi:

- The bridge tries USB first and falls back to Wi-Fi. While on Wi-Fi it looks for a cable every 5 seconds.
- Custom clips and `ota.py` updates always go over Wi-Fi, even with the cable in.
- Changing or forgetting the Wi-Fi details only works over USB.

Until the bridge (04) and hooks (05) are in place, Lump can be on Wi-Fi but won't react to Claude on Windows.

## Files to touch

| File | Change |
|---|---|
| `tools/win/Setup-WiFi.ps1` | New. The command Windows users run. |
| `tools/win/ForceUpdate.ps1` | New. Runs `ota.py --force`, to resend everything (or just `-Art` / `-App`) over Wi-Fi. |
| `tools/platform_os.py` | New. OS-specific helpers shared by the Python tools. |
| `tools/wifi_setup.py` | Use the helpers, add `--port`, fix `--forget`, check `lump.local` on Windows. |
| `tools/ota.py` | Read the config from `runtime_dir()`. |
| `tests/test_platform_os.py` | New. Runs without a board. |
| `tools/win/tests/Test-SetupWiFi.ps1`, `Test-ForceUpdate.ps1` | New. Same style as `Test-Flash.ps1`. |

## `tools/win/Setup-WiFi.ps1`

A thin wrapper in the same style as `Flash.ps1`. The prompts and serial protocol stay in `wifi_setup.py`, so they live in one place for both systems.

1. Requires PowerShell 7. Parameters: `-Port COM3` (autodetected if omitted) and `-Forget`.
2. Finds the port with `Find-Board.ps1`, shared with `Flash.ps1`. Only Lump's exact chip counts (`1A86:55D3`), since the same maker's other chips are on many Arduino-style boards. With none it points to `Check-Device.ps1`; with several it lists them and asks for `-Port`.
3. Reuses `tools\.venv`, creating it if missing. It installs `pyserial` and `tzlocal` if either can't be imported; the venv `Flash.ps1` creates has no `tzlocal`.
4. Runs `wifi_setup.py --port <port>`, plus `--forget` if asked, and passes on its exit code.

It does not take the password as a parameter, because that would leave it in the shell history. It also doesn't pause the bridge itself; `wifi_setup.py` does that around the serial session.

## `tools/platform_os.py`

| Helper | macOS (unchanged) | Windows |
|---|---|---|
| `runtime_dir()` | `~/.desk-buddy` | `%LOCALAPPDATA%\desk-buddy` |
| `list_serial_ports()` | `/dev/cu.usbmodem*` | `serial.tools.list_ports`, matching USB ID `1A86:55D3` |
| `current_ssid()` | `ipconfig getsummary en0` | `netsh wlan show interfaces` |
| `posix_tz()` | last line of `/etc/localtime` | last line of the zone's `tzdata` file |
| `pause_bridge()` / `resume_bridge()` | `launchctl bootout` / `bootstrap` | `schtasks /End` / `/Run` on `DeskBuddyBridge` |

- **Runtime folder:** `DESKBUDDY_HOME` wins on both systems if set, because the bridge already supports it.
- **Ports:** match the exact USB ID rather than the description, as the PowerShell scripts do.
- **Network name:** a convenience only. Return `""` on any failure so the user types it. It will be blank on a PC using Ethernet with Wi-Fi off, and Windows 11 24H2 can refuse `netsh` when location access is denied.
- **Bridge:** pausing and resuming do nothing harmful before phase 04 has created the task.

### Time zone

The board needs a POSIX rule such as `GMT0BST,M3.5.0/1,M10.5.0`. `tzlocal` turns the Windows zone into an IANA name and also installs `tzdata`, whose files end in that rule:

```python
def _tz_footer(data: bytes) -> str:
    rule = data.rstrip(b"\n").rsplit(b"\n", 1)[-1].decode()
    return rule if re.fullmatch(r"[A-Za-z<>+\-0-9,./:]+", rule) else ""

def _windows_tz() -> str:
    import tzlocal
    from importlib.resources import files
    name = tzlocal.get_localzone_name()
    return _tz_footer(files("tzdata").joinpath("zoneinfo", *name.split("/")).read_bytes())
```

Checked with tzlocal 5.4.5 and tzdata 2026.6: all 142 Windows zones that `tzlocal` maps gave a valid rule. This replaces the earlier idea of a hand-generated `tz_to_posix.py` table.

On failure, return `""` and never `UTC0`. The firmware trusts a saved zone over the bridge's clock, so a wrong `UTC0` could make Lump sleep at the wrong hours. If no zone has been saved, he uses the bridge's clock.

## `tools/wifi_setup.py`

- Replace the macOS-only code with the helpers above, and take the runtime folder from `runtime_dir()`.
- Add `--port`; without it, use the first port from `list_serial_ports()`.
- Make the messages fit both systems ("computer" instead of "Mac", and the right flash script).
- **Check it's Lump:** ask for his Wi-Fi status before sending anything. If he doesn't answer, stop, so the password never goes to another board.
- **Fix `--forget`:** create the runtime folder before saving. Today, if the folder doesn't exist, it wipes the board's details and then crashes.
- **Check the name on Windows:** once the board reports `wifi=connected`, look up `lump.local` (IPv4 only, a few tries). If that fails, offer to save the `ip=` value from the board's reply as `lump_host`. Warn that the address can change unless it's reserved on the router.

The password prompt needs no change. `getpass` hides typing on Windows, but it reads from the console, so recommend PowerShell over Git Bash.

## `tools/ota.py`

Read `config.json` from `runtime_dir()`. It currently hardcodes `~/.desk-buddy`, so on Windows it would never find the pairing token that setup saved. Update the "No pairing token" message to show the real path.

## Left for phase 04

`buddy_bridge.py` needs two related changes there: `runtime_dir()` for its files, and `list_serial_ports()` in place of its `/dev/cu.usbmodem*` search. Without the second, it would never find COM3 and could only use Wi-Fi.

## How to test this phase

Without the board:

1. `python -m unittest discover -s tests -p test_platform_os.py` covers the runtime folder and its override, port matching, `netsh` output (connected, Wi-Fi off, access denied) and the time zone rule. The macOS paths are mocked.
2. `pwsh tools\win\tests\Test-SetupWiFi.ps1` checks that the script parses, finds the port, and fails clearly when no board is present.

With the board on USB:

1. Run `pwsh tools\win\Setup-WiFi.ps1` and enter the network name and password. Expect the password to stay hidden and "Lump is on Wi-Fi" at the end.
2. Note whether opening COM3 restarts him. The script allows for it either way.
3. Check that `lump.local` resolves: `Resolve-DnsName lump.local -Type A`.
4. Run `tools\.venv\Scripts\python.exe tools\ota.py --art`. It should reach him and either send the drawings or say they're up to date.
5. Power him from a charger and repeat step 4 to prove he rejoins without the PC.
6. Run `Setup-WiFi.ps1 -Forget`, check it prints "Wi-Fi forgotten", then set him up again.

Someone with a Mac should run `wifi_setup.py` once before this is merged.

## Requirements and assumptions

- The network must be 2.4 GHz and reachable from the PC. A guest network that isolates devices won't work.
- The config lives in `%LOCALAPPDATA%\desk-buddy`, not `~/.desk-buddy`.

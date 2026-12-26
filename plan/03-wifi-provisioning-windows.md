# 03 - Wi-Fi provisioning on Windows

**Goal:** make `tools/wifi_setup.py` work on Windows. It's 99% portable Python; three things are macOS-specific.

## macOS-only lines in `wifi_setup.py` (today)

| Line (approx) | What it does on macOS | Windows replacement |
|---|---|---|
| `ports = sorted(glob.glob("/dev/cu.usbmodem*"))` | List USB-serial ports | `pyserial`'s `serial.tools.list_ports.comports()` filtered on "CH343" / "USB-Enhanced-SERIAL" |
| `subprocess.run(["ipconfig","getsummary","en0"], …)` → regex for `SSID :` | Current Wi-Fi SSID as default | `subprocess.run(["netsh","wlan","show","interfaces"], …)` → regex for `^\s*SSID\s*:\s*(.+)$` (ignore `BSSID`) |
| `open("/etc/localtime","rb")` footer parse → POSIX TZ string | POSIX time zone for the board's clock | Use `tzlocal` package (`pip install tzlocal`) → IANA name → map to POSIX via a small built-in table OR use `zoneinfo.ZoneInfo(name)._tzname_metadata` (hacky). Recommended: ship a small `tz_to_posix.py` dict covering the top 400 zones, fall back to UTC |
| `subprocess.run(["launchctl","bootout", f"gui/{os.getuid()}/{BRIDGE}"])` | Pause the bridge | Call `schtasks /End /TN DeskBuddyBridge` on Windows (or `Stop-ScheduledTask -TaskName DeskBuddyBridge`) |
| `subprocess.run(["launchctl","bootstrap", …])` | Resume the bridge | `schtasks /Run /TN DeskBuddyBridge` |

## Cleanest refactor: a thin `platform_os.py` shim

Rather than fork `wifi_setup.py` into two files, add `tools/platform_os.py` with a small, testable surface:

```python
# tools/platform_os.py
"""Cross-platform helpers for the Mac/Windows ports of desk-buddy."""
import os, platform, re, subprocess, sys, glob
from pathlib import Path

IS_WIN = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"

def runtime_dir() -> Path:
    if IS_WIN:
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "desk-buddy"
    return Path.home() / ".desk-buddy"

def list_serial_ports() -> list[str]:
    import serial.tools.list_ports as p
    matches = []
    for x in p.comports():
        d = (x.description or "") + " " + (x.manufacturer or "")
        if "CH343" in d or "USB-Enhanced-SERIAL" in d or (IS_MAC and "/cu.usbmodem" in x.device):
            matches.append(x.device)
    if IS_MAC and not matches:
        matches = sorted(glob.glob("/dev/cu.usbmodem*"))
    return matches

def current_ssid() -> str:
    if IS_WIN:
        try:
            out = subprocess.run(["netsh","wlan","show","interfaces"],
                                 capture_output=True, text=True, timeout=3).stdout
            for line in out.splitlines():
                m = re.match(r"^\s*SSID\s*:\s*(.+)$", line)
                if m and "BSSID" not in line:
                    return m.group(1).strip()
        except Exception: pass
        return ""
    # macOS
    try:
        out = subprocess.run(["ipconfig","getsummary","en0"],
                             capture_output=True, text=True, timeout=3).stdout
        m = re.search(r"^\s*SSID : (.+)$", out, re.M)
        return m.group(1).strip() if m and "redacted" not in m.group(1) else ""
    except Exception:
        return ""

def posix_tz() -> str:
    if IS_WIN:
        try:
            from tz_to_posix import WIN_TO_POSIX  # bundled table
            import tzlocal
            iana = str(tzlocal.get_localzone())
            return WIN_TO_POSIX.get(iana, "UTC0")
        except Exception:
            return "UTC0"
    # macOS
    try:
        data = open("/etc/localtime","rb").read()
        footer = data.rstrip(b"\n").rsplit(b"\n", 1)[-1].decode()
        return footer if re.fullmatch(r"[A-Za-z<>+\-0-9,./:]+", footer) else ""
    except Exception:
        return ""

def pause_bridge():
    if IS_WIN:
        subprocess.run(["schtasks","/End","/TN","DeskBuddyBridge"], capture_output=True)
    else:
        subprocess.run(["launchctl","bootout",
                        f"gui/{os.getuid()}/com.deskbuddy.bridge"], capture_output=True)

def resume_bridge():
    if IS_WIN:
        subprocess.run(["schtasks","/Run","/TN","DeskBuddyBridge"], capture_output=True)
    else:
        plist = Path.home() / "Library/LaunchAgents/com.deskbuddy.bridge.plist"
        subprocess.run(["launchctl","bootstrap",
                        f"gui/{os.getuid()}", str(plist)], capture_output=True)
```

Then `wifi_setup.py` becomes:

```python
from platform_os import list_serial_ports, current_ssid, posix_tz, pause_bridge, resume_bridge, runtime_dir
...
ports = list_serial_ports()
...
```

No OS forks in `wifi_setup.py` itself.

## `tz_to_posix.py`

The ESP32's `setenv("TZ", "...", 1); tzset();` wants the POSIX TZ format (e.g. `EST5EDT,M3.2.0,M11.1.0`). Windows doesn't have `/etc/localtime`. Options:

1. **Static table.** Bundle `tz_to_posix.py` mapping ~400 IANA names to POSIX strings, generated from the IANA tzdata source at build time. Zero runtime cost. **Recommended.**
2. **Use `tzdata` package + compile at runtime.** Heavier; parses tzif files in pure Python.
3. **Ask the board to use NTP without TZ, and set UTC-only.** Simplest but loses DST - rejected because Lump's "sleep at night" feature depends on local time.

Generation script (one-time, committed as `tools/windows/gen_tz_table.py`):

```python
# Reads /usr/share/zoneinfo on a mac or Linux box and emits WIN_TO_POSIX = {...}
# Run this on a Mac, commit the output.
```

## USB password prompt - getpass on Windows

`getpass.getpass()` works on Windows (uses `msvcrt.getch`), **but** inside Git Bash / MSYS it falls back to a visible prompt with a warning. Document that: "use PowerShell, not Git Bash, for `wifi_setup.py`." Alternatively, detect `MSYSTEM` env var and print a helpful error.

## How to test this phase

1. `python tools\wifi_setup.py` with the board plugged in.
2. It should:
  - Autodetect the CH343 COM port.
  - Pre-fill the current SSID from `netsh wlan show interfaces`.
  - Accept the password without echoing.
  - Not crash on `posix_tz()`.
  - Pause the bridge (if installed) during the serial session.
  - Print "Lump is on Wi-Fi."
3. `python tools\wifi_setup.py --forget` should blank the credentials on the board.
4. Unit-test `platform_os.py` on both OSes.

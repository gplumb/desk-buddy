"""What differs between macOS and Windows for the desk-buddy tools: where the runtime folder is, how
to find the board's USB port, the current Wi-Fi name, the time zone, and pausing the bridge."""
import glob, os, re, subprocess, sys

IS_WIN = sys.platform.startswith("win")

WCH_VID = 0x1A86                                   # USB vendor ID of the board's CH343 serial chip
BRIDGE_TASK = "DeskBuddyBridge"                    # Windows scheduled task
BRIDGE_AGENT = "com.deskbuddy.bridge"              # macOS LaunchAgent

FLASH_SCRIPT = "tools/win/Flash.ps1" if IS_WIN else "tools/mac/flash.sh"
WIFI_SCRIPT = "tools/win/Setup-WiFi.ps1" if IS_WIN else "tools/wifi_setup.py"


def runtime_dir():
    """Where config.json, sounds and logs live. DESKBUDDY_HOME overrides it, as in the bridge."""
    if os.environ.get("DESKBUDDY_HOME"):
        return os.environ["DESKBUDDY_HOME"]
    if IS_WIN:
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        return os.path.join(base, "desk-buddy")
    return os.path.expanduser("~/.desk-buddy")


def list_serial_ports():
    """USB serial ports that look like the board."""
    if IS_WIN:
        from serial.tools import list_ports
        return [p.device for p in list_ports.comports() if p.vid == WCH_VID]
    return sorted(glob.glob("/dev/cu.usbmodem*"))


def current_ssid():
    """The Wi-Fi network this computer is on, or "" if that can't be told (no Wi-Fi, or no permission)."""
    try:
        if IS_WIN:
            out = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True,
                                 encoding="oem", errors="replace", timeout=3).stdout
            m = re.search(r"^[ \t]*SSID[ \t]*:[ \t]*(\S.*)$", out, re.M)      # not the BSSID line
            bad = "\ufffd"                                                   # a name we couldn't decode
        else:
            out = subprocess.run(["ipconfig", "getsummary", "en0"], capture_output=True, text=True, timeout=3).stdout
            m = re.search(r"^\s*SSID : (.+)$", out, re.M)
            bad = "redacted"
        return m.group(1).strip() if m and bad not in m.group(1) else ""
    except Exception:
        return ""


def _tz_footer(data):
    """The POSIX rule on the last line of a time zone file."""
    rule = data.rstrip(b"\n").rsplit(b"\n", 1)[-1].decode()
    return rule if re.fullmatch(r"[A-Za-z<>+\-0-9,./:]+", rule) else ""


def posix_tz():
    """Your time zone as a POSIX rule (e.g. EST5EDT,M3.2.0,M11.1.0), which is what the ESP32's clock
    understands. "" if unknown, never a guess: the board trusts this over the bridge's clock."""
    try:
        if IS_WIN:
            import tzlocal                             # brings the tzdata package with it on Windows
            from importlib.resources import files
            name = tzlocal.get_localzone_name()
            return _tz_footer(files("tzdata").joinpath("zoneinfo", *name.split("/")).read_bytes())
        with open("/etc/localtime", "rb") as f:
            return _tz_footer(f.read())
    except Exception:
        return ""


def pause_bridge():
    """Stop the bridge so it lets go of the USB port. Harmless if it isn't installed."""
    if IS_WIN:
        subprocess.run(["schtasks", "/End", "/TN", BRIDGE_TASK], capture_output=True)
    else:
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{BRIDGE_AGENT}"], capture_output=True)


def resume_bridge():
    if IS_WIN:
        subprocess.run(["schtasks", "/Run", "/TN", BRIDGE_TASK], capture_output=True)
    else:
        plist = os.path.expanduser(f"~/Library/LaunchAgents/{BRIDGE_AGENT}.plist")
        subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", plist], capture_output=True)

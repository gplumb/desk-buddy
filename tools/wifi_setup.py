"""Put Lump on your Wi-Fi.

Run it yourself with the board plugged into the computer by USB (data cable).
On a Mac:
    ~/.desk-buddy/venv/bin/python tools/wifi_setup.py          # set up / change network
    ~/.desk-buddy/venv/bin/python tools/wifi_setup.py --forget # turn Wi-Fi off again
On Windows, in PowerShell (it gets Python ready, then runs this script):
    pwsh tools/win/Setup-WiFi.ps1
    pwsh tools/win/Setup-WiFi.ps1 -Forget
    options: --port <port> (default: the first board found)

It asks for the network name and password (the password isn't shown, logged or saved on the
computer: it goes straight over USB into the board's own flash), makes a pairing token so only your
bridge can drive him over the network, and tells him your time zone so he can keep time from
the internet. The token goes into config.json in the runtime folder (~/.desk-buddy, or
%LOCALAPPDATA%\\desk-buddy on Windows) for the bridge.
The ESP32 only does 2.4 GHz Wi-Fi.
"""
import argparse, getpass, json, os, re, secrets, socket, sys, time

import serial

import platform_os
from platform_os import FLASH_SCRIPT, current_ssid, list_serial_ports, pause_bridge, posix_tz, resume_bridge

HOME = platform_os.runtime_dir()
CONFIG = os.path.join(HOME, "config.json")
LUMP = "lump.local"


def save_config(cfg):
    os.makedirs(HOME, exist_ok=True)
    with open(CONFIG + ".tmp", "w") as f:
        json.dump(cfg, f, indent=2)
    os.replace(CONFIG + ".tmp", CONFIG)


def read_lines(ser, until, secs, quiet=False):
    """Print (unless quiet) the board's lines until one contains `until` (or time runs out); return it."""
    end = time.time() + secs
    buf = b""
    while time.time() < end:
        buf += ser.read(256)
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            text = line.decode(errors="replace").strip()
            if text and not quiet and not text.startswith(("ok mode", "ESP-ROM", "Build:", "rst:", "SPIWP", "mode:", "load:", "entry")):
                print("  board:", text)
            if until in text:
                return text
    return None


def is_lump(ser):
    """Does Lump answer on this port? Asked before sending a password: other boards use the same USB chip.
    (A few tries: opening the port may have restarted him.)"""
    for _ in range(4):
        ser.write(b"W\n"); ser.flush()
        if read_lines(ser, "ok wifi=", 2, quiet=True):
            return True
    return False


def resolves(host, tries=4):
    for i in range(tries):
        if i:
            time.sleep(1)
        try:
            socket.getaddrinfo(host, 80, socket.AF_INET, socket.SOCK_STREAM)
            return True
        except OSError:
            pass
    return False


def check_name(cfg, status):
    """Windows can't always look up .local names: if it can't find lump.local, offer to save his
    address instead. A host name you put in config.json yourself is left alone."""
    host = cfg.get("lump_host") or LUMP
    if host != LUMP and not re.fullmatch(r"[\d.]+", host):
        return
    print(f"Looking for {LUMP}...")
    if resolves(LUMP):
        if host != LUMP:                            # an address saved by an earlier run
            cfg["lump_host"] = LUMP
            save_config(cfg)
        return
    m = re.search(r"\bip=(\d+\.\d+\.\d+\.\d+)", status)
    if not m:
        print(f"Windows can't find {LUMP}, and he didn't give an address. Run this again in a minute.")
        return
    ip = m.group(1)
    print(f"Windows can't find {LUMP} on this network, but he is at {ip}.")
    if input(f"Use {ip} instead? [Y/n]: ").strip().lower() in ("", "y", "yes"):
        cfg["lump_host"] = ip
        save_config(cfg)
        print("Saved. That address can change unless you reserve it on your router; if it does, run this again.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--forget", action="store_true", help="turn Wi-Fi off again")
    ap.add_argument("--port", help="the board's serial port (default: the first one found)")
    a = ap.parse_args()
    forget = a.forget
    port = a.port or next(iter(list_serial_ports()), None)
    if not port:
        sys.exit("Lump isn't plugged in by USB (needs a data cable).")
    cfg = {}
    if os.path.exists(CONFIG):
        with open(CONFIG, encoding="utf-8-sig") as f:
            cfg = json.load(f)

    if forget:
        line = "w"
    else:
        default = current_ssid()
        ssid = input(f"Wi-Fi network name{f' [{default}]' if default else ''}: ").strip() or default
        if not ssid:
            sys.exit("No network name given.")
        password = getpass.getpass(f"Password for {ssid} (not shown): ")
        if "\t" in ssid + password or "\n" in ssid + password:
            sys.exit("Tabs and newlines can't be sent; sorry.")
        token = cfg.get("lump_token") or secrets.token_hex(12)
        tz = posix_tz()
        line = f"w {ssid}\t{password}\t{token}\t{tz}"

    # the bridge holds the USB port: pause it while we talk to the board
    pause_bridge()
    time.sleep(1)
    status = None
    try:
        ser = serial.Serial(); ser.port, ser.baudrate, ser.timeout = port, 115200, 0.3
        ser.dtr = False; ser.rts = False
        try:
            ser.open()
        except serial.SerialException as e:
            sys.exit(f"Can't open {port}: {e}\nIs another program (a serial monitor?) using it?")
        if not is_lump(ser):
            sys.exit(f"Whatever is on {port} doesn't answer like Lump, so nothing was sent to it.\n"
                     f"Check the port, or flash him first ({FLASH_SCRIPT}).")
        ser.reset_input_buffer()
        ser.write((line + "\n").encode()); ser.flush()
        del line                                    # don't keep the password around
        if not read_lines(ser, "restarting", 5):
            sys.exit(f"The board didn't confirm. Try again, or flash him again ({FLASH_SCRIPT}).")
        if forget:
            cfg.pop("lump_token", None)
        else:
            cfg["lump_token"] = token
            cfg.setdefault("lump_host", LUMP)
        save_config(cfg)
        if forget:
            print("Wi-Fi forgotten.")
            return
        read_lines(ser, "lump ready", 8)
        print("Joining the network...")
        for _ in range(20):
            ser.write(b"W\n"); ser.flush()
            status = read_lines(ser, "ok wifi=", 2)
            if status and "wifi=connected" in status:
                break
            time.sleep(1)
        ser.close()
    finally:
        resume_bridge()

    if not (status and "wifi=connected" in status):
        print("\nHe saved the details but hasn't joined yet. Check the network name and password")
        sys.exit("(and that it's a 2.4 GHz network), then run this again.")
    if platform_os.IS_WIN:
        check_name(cfg, status)
    print("\nLump is on Wi-Fi. You can unplug him from the computer and power him from any USB charger:")
    print(f"the bridge will find him at {cfg['lump_host']} within a few seconds.")


if __name__ == "__main__":
    main()

"""What differs between macOS and Windows for the desk-buddy tools: where the runtime folder is, how
to find the board's USB port, playing a sound, the current Wi-Fi name, the time zone, and pausing the bridge."""
import array, glob, io, os, re, shutil, subprocess, sys, tempfile, time, wave

IS_WIN = sys.platform.startswith("win")

BOARD_USB = (0x1A86, 0x55D3)                       # USB vendor and product ID of the board's CH343 serial chip
BRIDGE_TASK = "DeskBuddyBridge"                    # Windows scheduled task
BRIDGE_AGENT = "com.deskbuddy.bridge"              # macOS LaunchAgent

FLASH_SCRIPT = "tools/win/Flash.ps1" if IS_WIN else "tools/mac/flash.sh"
WIFI_SCRIPT = "tools/win/Setup-WiFi.ps1" if IS_WIN else "tools/wifi_setup.py"

LOCAL_APPDATA = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")


def runtime_dir():
    """Where config.json, sounds and logs live. DESKBUDDY_HOME overrides it, as in the bridge."""
    if os.environ.get("DESKBUDDY_HOME"):
        return os.environ["DESKBUDDY_HOME"]
    if IS_WIN:
        return os.path.join(LOCAL_APPDATA, "desk-buddy")
    return os.path.expanduser("~/.desk-buddy")


def list_serial_ports():
    """USB serial ports that look like the board."""
    if IS_WIN:
        from serial.tools import list_ports
        return [p.device for p in list_ports.comports() if (p.vid, p.pid) == BOARD_USB]
    return sorted(glob.glob("/dev/cu.usbmodem*"))


def louder(path, volume):
    """A 16-bit WAV file's contents, with its volume changed (1 leaves it alone)."""
    with open(path, "rb") as f:
        data = f.read()
    if volume == 1:
        return data
    with wave.open(io.BytesIO(data)) as w:
        params, samples = w.getparams(), array.array("h", w.readframes(w.getnframes()))
    samples = array.array("h", [max(-32768, min(32767, int(v * volume))) for v in samples])
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setparams(params); w.writeframes(samples.tobytes())
    return out.getvalue()


class WinSound:
    """Windows only: a WAV playing in the background, with the parts of subprocess.Popen the bridge uses.
    Windows plays one of these at a time for each program: starting another stops the one before."""
    now = None                                     # the one playing. Windows reads its data as it goes, so it has to be kept

    def __init__(self, path, volume):
        import ctypes
        self.data = louder(path, volume)
        with wave.open(io.BytesIO(self.data)) as w:
            length = w.getnframes() / w.getframerate()
        self.call = ctypes.WinDLL("winmm").PlaySoundW       # Python's own winsound can't play from memory in the background
        self.call.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_uint32]
        if not self.call(self.data, None, 0x1 | 0x2 | 0x4):  # SND_ASYNC, SND_NODEFAULT (no beep instead), SND_MEMORY
            raise OSError("Windows couldn't play it (is there a speaker?)")
        self.ends, WinSound.now = time.monotonic() + length, self

    def poll(self):
        return None if WinSound.now is self and time.monotonic() < self.ends else 0

    def terminate(self):
        if WinSound.now is self:
            self.call(None, None, 0)
            WinSound.now = None


def play_sound(path, volume=1.0):
    """Start playing a WAV and return at once. The result has poll() (None while it plays) and terminate()."""
    if IS_WIN:
        return WinSound(path, volume)
    return subprocess.Popen(["afplay", "-v", str(volume), path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def front_process(of_pid=None):
    """Windows only: the full path of the program whose window is in front (or of this process), or ""."""
    import ctypes
    from ctypes import wintypes
    user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")     # our own copies: argtypes don't leak
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    kernel.OpenProcess.restype, kernel.OpenProcess.argtypes = wintypes.HANDLE, [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    pid = wintypes.DWORD(of_pid or 0)
    if not pid.value:
        user.GetWindowThreadProcessId(user.GetForegroundWindow(), ctypes.byref(pid))
    handle = kernel.OpenProcess(0x1000, False, pid.value) if pid.value else None       # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        buf, size = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
        return buf.value if kernel.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)) else ""
    finally:
        kernel.CloseHandle(handle)


def is_claude_app(path):
    """Is this program the Claude desktop app? (The Claude Code CLI is called claude.exe too.)"""
    return bool(re.search(r"\\(WindowsApps\\Claude_[^\\]*\\app|AnthropicClaude(\\[^\\]+)?)\\claude\.exe$", path, re.I))


def claude_windows():
    """Windows only: handles of the Claude desktop app's open windows. Not minimised ones or those closed to
    the tray: the app stops updating them, so they would go on saying what they said when you put them away."""
    import ctypes
    from ctypes import wintypes
    user, found, claude = ctypes.WinDLL("user32"), [], {}
    each = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = [each, wintypes.LPARAM]
    user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    for f in (user.GetWindowTextLengthW, user.IsWindowVisible, user.IsIconic): f.argtypes = [wintypes.HWND]
    def look(hwnd, _):
        name, pid = ctypes.create_unicode_buffer(64), wintypes.DWORD()
        if not user.IsWindowVisible(hwnd) or user.IsIconic(hwnd): return True
        user.GetClassNameW(hwnd, name, 64)
        if name.value == "Chrome_WidgetWin_1" and user.GetWindowTextLengthW(hwnd):      # Electron's own; the untitled ones are spares
            user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value not in claude: claude[pid.value] = is_claude_app(front_process(pid.value))
            if claude[pid.value]: found.append(hwnd)
        return True
    user.EnumWindows(each(look), 0)
    return found


def claude_cli():
    """Windows only: Claude Code's own program, or "" if there isn't one. The desktop app brings a copy,
    used if Claude Code isn't installed separately."""
    exe = shutil.which("claude.exe") or os.path.join(os.path.expanduser("~"), ".local", "bin", "claude.exe")
    if os.path.isfile(exe):
        return exe
    def version(path):
        m = re.search(r"claude-code[/\\](\d+(?:\.\d+)*)[/\\]", path)
        return [int(n) for n in m.group(1).split(".")] if m else []
    return max(glob.glob(os.path.join(LOCAL_APPDATA, "Claude-Data", "claude*", "claude-code", "*", "*", "claude.exe")),
               key=version, default="")


def find_browser():
    """Chrome, or a browser built on it, for turning his drawings into clips (tools/export_frames.py)."""
    if IS_WIN:
        roots = [os.environ.get(v) for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
        found = [os.path.join(r, *p) for p in (("Google", "Chrome", "Application", "chrome.exe"), ("Microsoft", "Edge", "Application", "msedge.exe"))
                 for r in roots if r]
    else:
        found = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", shutil.which("google-chrome"), shutil.which("chromium")]
    return next((p for p in found if p and os.path.exists(p)), "google-chrome")


def build_cpp(src, include, exe):
    """Compile one C++ file into a program: clang++ on macOS, Visual Studio's compiler on Windows."""
    if not IS_WIN:
        subprocess.run(["clang++", "-O2", "-std=c++17", "-I", include, src, "-o", exe], check=True)
        return
    installer = os.path.join(os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)", "Microsoft Visual Studio", "Installer")
    try:
        vs = subprocess.run([os.path.join(installer, "vswhere.exe"), "-latest", "-products", "*", "-requires",
                             "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath", "-utf8"],
                            capture_output=True, encoding="utf-8", check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        vs = ""
    if not vs:
        raise RuntimeError('this needs a C++ compiler. Install Visual Studio Build Tools with "Desktop development with C++", then try again')
    with tempfile.TemporaryDirectory(prefix="lump-build-") as tmp:
        bat = os.path.join(tmp, "build.bat")               # the compiler needs the settings vcvars64.bat makes
        with open(bat, "w") as f:                          # paths go in as variables, so any characters are fine
            f.write('@call "%LUMP_VS%\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul || exit /b 1\n'
                    '@cl /nologo /O2 /EHsc /std:c++17 /I "%LUMP_INC%" "%LUMP_SRC%" /Fe:built.exe\n')
        env = {**os.environ, "LUMP_VS": vs, "LUMP_INC": include, "LUMP_SRC": src, "PATH": installer + ";" + os.environ["PATH"]}
        run = subprocess.run(["cmd.exe", "/d", "/c", r".\build.bat"], cwd=tmp, env=env, capture_output=True, encoding="oem", errors="replace")
        if run.returncode:
            raise RuntimeError("the C++ compiler failed:\n" + run.stdout + run.stderr)
        shutil.move(os.path.join(tmp, "built.exe"), exe)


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

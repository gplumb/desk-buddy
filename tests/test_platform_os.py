"""Tests for the macOS/Windows helpers and the Wi-Fi setup that uses them. No board needed:

    python -m unittest discover -s tests -p test_platform_os.py

Needs pyserial. The real time zone lookup also needs tzlocal, and is skipped without it.
"""
import contextlib, importlib.util, io, json, os, sys, tempfile, types, unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import platform_os
import wifi_setup

NETSH_UP = """
There is 1 interface on the system:

    Name                   : WiFi
    State                  : connected
    SSID                   : My Home: 2.4
    AP BSSID               : aa:bb:cc:dd:ee:ff
    Profile                : Something else
"""
NETSH_OFF = "    Name                   : WiFi\n    State                  : disconnected\n"
NETSH_DENIED = "Network shell commands need location permission to access WLAN information.\n"
STATUS = "ok wifi=connected ssid=Home ip=192.168.1.42 rssi=-50 clock=none client=none"


def on(windows):
    return mock.patch.object(platform_os, "IS_WIN", windows)


def ran(stdout):
    return mock.patch.object(platform_os.subprocess, "run", return_value=types.SimpleNamespace(stdout=stdout))


class ClaudeCli(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="deskbuddy-cli-")
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        for p in (mock.patch.object(platform_os, "LOCAL_APPDATA", self.tmp),
                  mock.patch.object(platform_os.shutil, "which", return_value=None),
                  mock.patch.object(platform_os.os.path, "expanduser", return_value=os.path.join(self.tmp, "home"))):
            p.start(); self.addCleanup(p.stop)

    def put(self, *path):
        exe = os.path.join(self.tmp, *path, "claude.exe")
        os.makedirs(os.path.dirname(exe))
        open(exe, "w").close()
        return exe

    def test_none_installed(self):
        self.assertEqual(platform_os.claude_cli(), "")

    def test_newest_desktop_copy_then_your_own(self):
        self.put("Claude-Data", "claude_x", "claude-code", "2.1.99", "aaa")
        newest = self.put("Claude-Data", "claude_x", "claude-code", "2.1.358", "bbb")
        self.assertEqual(platform_os.claude_cli(), newest)
        own = self.put("home", ".local", "bin")
        self.assertEqual(platform_os.claude_cli(), own)


class RuntimeDir(unittest.TestCase):
    def test_override_wins_on_both(self):
        for windows in (True, False):
            with on(windows), mock.patch.dict(os.environ, {"DESKBUDDY_HOME": "elsewhere"}):
                self.assertEqual(platform_os.runtime_dir(), "elsewhere")

    def test_defaults(self):
        with mock.patch.dict(os.environ), mock.patch.object(platform_os, "LOCAL_APPDATA", "appdata"):
            os.environ.pop("DESKBUDDY_HOME", None)      # other test files set it
            with on(True):
                self.assertEqual(platform_os.runtime_dir(), os.path.join("appdata", "desk-buddy"))
            with on(False):
                self.assertEqual(platform_os.runtime_dir(), os.path.expanduser("~/.desk-buddy"))


class Ports(unittest.TestCase):
    def test_windows_matches_the_boards_chip(self):         # and not, say, an Arduino with a CH340 (1A86:7523)
        found = [types.SimpleNamespace(device=d, vid=v, pid=p) for d, v, p in
                 (("COM1", None, None), ("COM3", 0x1A86, 0x55D3), ("COM4", 0x0403, 0x6001), ("COM5", 0x1A86, 0x7523))]
        with on(True), mock.patch("serial.tools.list_ports.comports", return_value=found):
            self.assertEqual(platform_os.list_serial_ports(), ["COM3"])

    def test_mac_globs(self):
        with on(False), mock.patch.object(platform_os.glob, "glob", return_value=["/dev/cu.usbmodem2", "/dev/cu.usbmodem1"]):
            self.assertEqual(platform_os.list_serial_ports(), ["/dev/cu.usbmodem1", "/dev/cu.usbmodem2"])


class FrontApp(unittest.TestCase):
    def test_desktop_app_not_the_cli(self):
        for path, want in ((r"C:\Program Files\WindowsApps\Claude_20.3155.1.0_x64__pzs8sxrjxfjjc\app\Claude.exe", True),
                           (r"C:\Users\me\AppData\Local\AnthropicClaude\app-1.2.3\claude.exe", True),
                           (r"C:\Users\me\.local\bin\claude.exe", False), ("", False),
                           (r"C:\Users\me\AppData\Local\Claude-Data\claude_x\claude-code\2.1.358\abc\claude.exe", False)):
            with self.subTest(path=path):
                self.assertEqual(platform_os.is_claude_app(path), want)

    @unittest.skipUnless(sys.platform.startswith("win"), "Windows only")
    def test_front_process_answers(self):
        self.assertIsInstance(platform_os.front_process(), str)       # "" when the PC is locked


class Ssid(unittest.TestCase):
    def test_windows(self):
        for out, want in ((NETSH_UP, "My Home: 2.4"), (NETSH_OFF, ""), (NETSH_DENIED, ""),
                          ("    SSID                   : \n    State : x\n", ""), ("    SSID : caf\ufffd\n", "")):
            with self.subTest(out=out), on(True), ran(out):
                self.assertEqual(platform_os.current_ssid(), want)

    def test_mac(self):
        for out, want in (("  BSSID : x\n  SSID : Home\n", "Home"), ("  SSID : <redacted>\n", "")):
            with self.subTest(out=out), on(False), ran(out):
                self.assertEqual(platform_os.current_ssid(), want)

    def test_command_missing(self):
        for windows in (True, False):
            with on(windows), mock.patch.object(platform_os.subprocess, "run", side_effect=FileNotFoundError):
                self.assertEqual(platform_os.current_ssid(), "")


class TimeZone(unittest.TestCase):
    def test_footer(self):
        self.assertEqual(platform_os._tz_footer(b"TZif2\x00\xff\nGMT0BST,M3.5.0/1,M10.5.0\n"), "GMT0BST,M3.5.0/1,M10.5.0")
        self.assertEqual(platform_os._tz_footer(b"TZif2\nnot a rule\n"), "")

    def test_mac_reads_localtime(self):
        with on(False), mock.patch("builtins.open", mock.mock_open(read_data=b"TZif2\nEST5EDT,M3.2.0,M11.1.0\n")):
            self.assertEqual(platform_os.posix_tz(), "EST5EDT,M3.2.0,M11.1.0")

    def test_unknown_is_blank_not_utc(self):
        with on(True), mock.patch.dict(sys.modules, {"tzlocal": None}):
            self.assertEqual(platform_os.posix_tz(), "")

    @unittest.skipUnless(importlib.util.find_spec("tzlocal") and importlib.util.find_spec("tzdata"), "needs tzlocal and tzdata")
    def test_windows_zone(self):
        for zone, rule in (("Europe/London", "GMT0BST,M3.5.0/1,M10.5.0"), ("Asia/Kolkata", "IST-5:30"), ("Not/AZone", "")):
            with self.subTest(zone=zone), on(True), mock.patch("tzlocal.get_localzone_name", return_value=zone):
                self.assertEqual(platform_os.posix_tz(), rule)


class Bridge(unittest.TestCase):
    def test_commands(self):
        for windows, words in ((True, (["schtasks", "/End"], ["schtasks", "/Run"])),
                               (False, (["launchctl", "bootout"], ["launchctl", "bootstrap"]))):
            with on(windows), ran("") as run, mock.patch.object(os, "getuid", return_value=501, create=True):
                platform_os.pause_bridge(); platform_os.resume_bridge()
                self.assertEqual(tuple(c.args[0][:2] for c in run.call_args_list), words)


class FakeBoard:
    """A serial port that answers like the firmware."""
    def __init__(self, lump=True): self.sent, self.out, self.lump = [], b"", lump
    def open(self): pass
    def close(self): pass
    def flush(self): pass
    def reset_input_buffer(self): self.out = b""
    def read(self, n):                              # a line at a time, as the real one arrives
        line, nl, self.out = self.out.partition(b"\n"); return line + nl
    def write(self, data):
        self.sent.append(data.decode())
        if not self.lump: self.out += b"Hello from some other board\n"
        elif data == b"W\n": self.out += STATUS.encode() + b"\n"
        elif data == b"w\n": self.out += b"ok wifi forgotten, restarting\n"
        else: self.out += b"ok wifi saved ssid=Home, restarting\nlump ready\n"


class WifiSetup(unittest.TestCase):
    def run_setup(self, *args, answers=(), found=True, windows=True, cfg=None, lump=True):
        """Run main() against the fake board in a runtime folder that doesn't exist yet (unless cfg is given)."""
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        home = os.path.join(tmp.name, "desk-buddy"); config = os.path.join(home, "config.json")
        if cfg is not None:
            os.makedirs(home)
            with open(config, "w") as f: json.dump(cfg, f)
        self.board, self.shown = FakeBoard(lump), io.StringIO()
        with contextlib.ExitStack() as s:
            for p in (mock.patch.object(wifi_setup, "HOME", home), mock.patch.object(wifi_setup, "CONFIG", config), on(windows),
                      mock.patch.object(wifi_setup.serial, "Serial", return_value=self.board),
                      mock.patch.object(wifi_setup, "current_ssid", return_value=""),
                      mock.patch.object(wifi_setup, "posix_tz", return_value="GMT0"),
                      mock.patch.object(wifi_setup, "resolves", return_value=found),
                      mock.patch.object(wifi_setup.getpass, "getpass", return_value="hunter22"),
                      mock.patch.object(wifi_setup.time, "sleep"), mock.patch("builtins.input", side_effect=list(answers)),
                      mock.patch.object(sys, "argv", ["wifi_setup.py", "--port", "COM3", *args]),
                      contextlib.redirect_stdout(self.shown)):
                s.enter_context(p)
            pause = s.enter_context(mock.patch.object(wifi_setup, "pause_bridge"))
            resume = s.enter_context(mock.patch.object(wifi_setup, "resume_bridge"))
            wifi_setup.main()
        pause.assert_called_once(); resume.assert_called_once()
        with open(config) as f: return json.load(f)

    def test_setup(self):
        cfg = self.run_setup(answers=["Home"])
        self.assertEqual(cfg["lump_host"], "lump.local")
        self.assertEqual(self.board.sent[1], f"w Home\thunter22\t{cfg['lump_token']}\tGMT0\n")
        self.assertNotIn("hunter22", self.shown.getvalue() + json.dumps(cfg))

    def test_forget_without_a_runtime_folder(self):
        self.assertEqual(self.run_setup("--forget"), {})
        self.assertEqual(self.board.sent, ["W\n", "w\n"])

    def test_nothing_is_sent_to_another_board(self):
        clock = iter(range(0, 10_000))                      # so waiting for an answer takes no real time
        for args in ((), ("--forget",)):
            with mock.patch.object(wifi_setup.time, "time", lambda: next(clock)), self.assertRaises(SystemExit) as stop:
                self.run_setup(*args, answers=["Home"], lump=False)
            self.assertIn("nothing was sent", str(stop.exception))
            self.assertEqual(set(self.board.sent), {"W\n"})

    def test_forget_keeps_other_settings(self):
        self.assertEqual(self.run_setup("--forget", cfg={"lump_token": "x" * 24, "my_email": "a@b"}), {"my_email": "a@b"})

    def test_name_not_found_offers_the_address(self):
        self.assertEqual(self.run_setup(answers=["Home", ""], found=False)["lump_host"], "192.168.1.42")
        self.assertEqual(self.run_setup(answers=["Home", "n"], found=False)["lump_host"], "lump.local")

    def test_saved_address_goes_back_to_the_name(self):
        self.assertEqual(self.run_setup(answers=["Home"], cfg={"lump_host": "10.0.0.9"})["lump_host"], "lump.local")

    def test_own_host_name_is_left_alone(self):
        self.assertEqual(self.run_setup(answers=["Home"], found=False, cfg={"lump_host": "lump.lan"})["lump_host"], "lump.lan")

    def test_mac_does_not_check_the_name(self):
        self.assertEqual(self.run_setup(answers=["Home"], found=False, windows=False)["lump_host"], "lump.local")


if __name__ == "__main__":
    unittest.main()

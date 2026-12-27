"""Reports Chat and Cowork activity in the Claude desktop app to the desk-buddy bridge (Windows).

Chat and Cowork have no hooks, so this reads the names of the app's buttons, tabs and status areas
through UI Automation, the accessibility system built into Windows, and posts them to the bridge
(http://127.0.0.1:47823/app). tools/appwatch does the same on macOS, and sends the same report. The
rules for what counts as "working" or "needs you" live in the bridge (class AppPages).

What it sends, for each conversation on screen (not Claude Code's: hooks cover those):
  buttons   the ones that stop Claude or answer it, e.g. "Stop response", "Allow once"
  statuses  what the status areas say, e.g. "Claude is responding"
  markers   short texts that read like a status, e.g. "Asking a question"
and for the whole app:
  sidebar   conversations with a status badge: {"row": "Work priorities", "status": "Awaiting answer"}
  tabs      the section tabs, e.g. "Code, awaiting your input"
  live      whether anything in the app has changed lately: if not, "working" isn't to be trusted for long
  labels    the usage button, e.g. "Usage: 2% of 5-hour limit, ..."
Only wording it knows is sent. The app repeats bits of messages in button names, status areas and loose
text, so anything else on screen is ignored, and so is the box you type in. Nothing leaves this computer.

It needs the app's window to be open; behind other windows is fine. Minimised or closed to the tray, the
app stops updating its labels, so the window is left out until you open it again.

The scheduled task DeskBuddyAppWatch runs it (tools/win/Install-Bridge.ps1). To see what it reads:
  %LOCALAPPDATA%\\desk-buddy\\venv\\Scripts\\python.exe tools\\win\\appwatch.py --show
"""
import ctypes, json, os, re, sys, time, urllib.request
from collections import namedtuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]            # platform_os.py is next to this once installed, one up in the repo
import platform_os

SCAN_EVERY = 2                  # seconds between scans; "app_scan_seconds" in config.json overrides it
SLOW_SCAN = 20                  # ...but wait at least this many times as long as the last scan took
LIVE = 5 * 60                   # nothing in the app has changed for this long: its labels may be stuck
REPORT_EVERY = 30               # report this often even if nothing changed, so the bridge knows we're here
ENDPOINT = "http://127.0.0.1:47823/app"
HOME = platform_os.runtime_dir()
CONFIG_FILE = os.path.join(HOME, "config.json")

# The wording it knows. Each has to match the whole name, so that a message can't slip through.
BUTTON = re.compile(r"stop( \w+)?|(always |don.?t )?(allow|approve|deny|reject|decline)( \w+){0,3}", re.I)
STATUS = re.compile(r"claude (is \w+|finished the response)|running a command|working…?|running|thinking|responding", re.I)
MARKER = re.compile(r"(claude is )?(asking a question|(awaiting|waiting for) (your )?(\w+)|needs (your )?(approval|permission|input|an answer)|approval needed)", re.I)
USAGE = re.compile(r"usage: .{1,90}", re.I)
SECTION = re.compile(r"(claude|chat|cowork|code)(, .{1,40})?", re.I)       # not the tabs of open files
ANSWERED = re.compile(r"^answer sent\. (?=\w)", re.I)                      # "Answer sent. Claude is responding."
BADGE = re.compile(r"^(?P<row>.+?)[\s,]+(?P<status>awaiting \w+|needs (?:you|your \w+|\w+)|asking a question|working|running|responding|thinking)$", re.I)

# One thing on screen. kind: "page", "tab", "button", "row" (a link), "status", "text", "message" (yours or
# Claude's, or the box you type in: only the buttons and status areas in there count) or "" (anything else)
Node = namedtuple("Node", "kind name children", defaults=("", ()))


def text_in(node):
    """A status area's own name, or the text inside it."""
    if node.name:
        return node.name
    return " ".join(t for t in (text_in(c) if c.kind != "text" else c.name for c in node.children) if t)


def snapshot(windows, account="personal"):
    """What the bridge gets for one copy of the app, from its windows (Nodes)."""
    snap = {"account": account, "pages": {}, "sidebar": [], "tabs": [], "labels": []}

    def add(items, value):
        if value and value not in items: items.append(value)

    def walk(node, page, private=False):
        name = node.name.strip()
        private = private or node.kind == "message"
        if private and node.kind in ("text", "row", ""): name = ""
        if node.kind == "page" and name:
            page = None if name.endswith("Claude Code") else snap["pages"].setdefault(name, {"buttons": [], "statuses": [], "markers": []})
        elif node.kind == "tab" and SECTION.fullmatch(name):
            add(snap["tabs"], name)
        if node.kind == "button" and USAGE.fullmatch(name):
            add(snap["labels"], name)
        if page is not None:
            if node.kind == "row":
                badge = BADGE.match(name)
                if badge and len(name) <= 200:
                    add(snap["sidebar"], {"row": badge["row"][:80], "status": badge["status"]})
            elif node.kind == "button" and BUTTON.fullmatch(name):
                add(page["buttons"], name[:80])
            elif node.kind == "status":
                said = text_in(node).strip()
                if ANSWERED.match(said): said = ANSWERED.sub("", said).rstrip(".")
                if MARKER.fullmatch(said): add(page["markers"], said)
                if STATUS.fullmatch(said): add(page["statuses"], said)
            elif node.kind == "text" and MARKER.fullmatch(name):
                add(page["markers"], name[:80])
        for c in node.children:
            walk(c, page, private)

    for w in windows:
        walk(w, None)
    return snap


class Pace:
    """How long to wait between scans. Reads config.json again whenever it changes."""
    def __init__(self, path=CONFIG_FILE):
        self.path, self.mtime, self.every = path, None, SCAN_EVERY

    def setting(self):
        try:
            m = os.path.getmtime(self.path)
            if m != self.mtime:
                with open(self.path, encoding="utf-8-sig") as f:
                    v = json.load(f).get("app_scan_seconds", SCAN_EVERY)
                self.mtime = m
                ok = isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and v < float("inf")
                self.every = max(1, v) if ok else SCAN_EVERY
        except FileNotFoundError:
            self.mtime, self.every = None, SCAN_EVERY
        except Exception:
            pass                                           # half saved, perhaps: keep the last good one
        return self.every

    def wait(self, took):
        return max(self.setting(), took * SLOW_SCAN)


class Reader:
    """Reads the app's windows. Everything about a window comes in one request, which takes 5 to 120 ms."""
    CONTROL = {50000: "button", 50031: "button", 50002: "button", 50005: "row", 50007: "row", 50030: "page",
               50013: "tab", 50019: "tab", 50017: "status", 50020: "text", 50004: "message"}      # UIA control type ids

    def __init__(self):
        import comtypes.client
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as uia
        self.api = comtypes.client.CreateObject(uia.CUIAutomation8, interface=uia.IUIAutomation2)
        self.api.TransactionTimeout = 5000                 # ms: don't hang if the app does
        self.want = self.api.CreateCacheRequest()
        self.want.TreeScope = uia.TreeScope_Subtree
        self.want.AutomationElementMode = uia.AutomationElementMode_None
        for prop in (30003, 30005, 30101): self.want.AddProperty(prop)           # control type, name, ARIA role
        self.known = set()

    def _node(self, el, depth=0):
        kids = el.GetCachedChildren() if depth < 60 else None
        kind = "message" if el.GetCachedPropertyValue(30101) in ("article", "textbox") else self.CONTROL.get(el.CachedControlType, "")
        return Node(kind, el.CachedName or "",
                    [self._node(kids.GetElement(i), depth + 1) for i in range(kids.Length)] if kids else [])

    def windows(self):
        """The app's windows as Nodes, or None if there's nothing to go on yet."""
        handles, nodes, fresh = platform_os.claude_windows(), [], False
        for h in handles:
            try: node = self._node(self.api.ElementFromHandleBuildCache(h, self.want))
            except Exception: continue                     # it closed, or it's busy
            if h in self.known: nodes.append(node)
            else: fresh = True                             # the first look only wakes up its accessibility tree
        self.known = set(handles)
        return None if fresh and not nodes else nodes


class Changes:
    """Whether the app's windows have changed in the last few minutes."""
    def __init__(self):
        self.seen, self.at = None, 0.0

    def live(self, windows, now):
        seen = hash(repr(windows))
        if seen != self.seen: self.seen, self.at = seen, now
        return now - self.at < LIVE


def post(body):
    req = urllib.request.Request(ENDPOINT, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=2): return True
    except OSError:
        return False                                       # the bridge isn't running: try again next time


def main():
    show = "--show" in sys.argv
    if sys.stderr is None:                                 # pythonw has no output: keep crashes in a file
        sys.stdout = sys.stderr = open(os.path.join(HOME, "appwatch.out"), "a", buffering=1, encoding="utf-8", errors="replace")
    reader, pace, changes, last, sent = Reader(), Pace(), Changes(), None, 0.0
    while True:
        t0 = time.monotonic()
        windows = reader.windows()
        took = time.monotonic() - t0
        if windows is not None:
            report = {"trusted": True, "copies": [dict(snapshot(windows), live=changes.live(windows, t0))] if windows else []}
            body = json.dumps(report).encode()
            if show:
                if body != last: print(f"{time.strftime('%H:%M:%S')} ({took * 1000:.0f} ms)", json.dumps(report, indent=1, ensure_ascii=False), flush=True)
                last = body
            elif (body != last or t0 - sent > REPORT_EVERY) and post(body):
                last, sent = body, t0
        time.sleep(pace.wait(took))


if __name__ == "__main__":
    main()

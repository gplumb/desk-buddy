"""Hook Claude Code up to Lump.

    python3 tools/install_hooks.py                      # ~/.claude/settings.json
    python3 tools/install_hooks.py --config-dir ~/.claude-work   # a second Claude Code config
    python3 tools/install_hooks.py --uninstall

Adds one small async hook per Claude Code event that matters to Lump. Each hook POSTs the event's
JSON to the bridge on 127.0.0.1:47823 and never blocks or fails Claude Code. On macOS it also installs
the status line (tools/mac/statusline.sh, which feeds your usage limits to his colour) unless you already
have a status line of your own; on Windows the bridge asks Claude Code for the limits itself. Running it
again changes nothing; settings.json is backed up first.
"""
import argparse, json, os, shutil, sys, time

import platform_os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNTIME = os.path.expanduser("~/.desk-buddy")
HOOK_CMD = ("curl -s -m 1 -o /dev/null -H 'Content-Type: application/json' "
            "--data-binary @- http://127.0.0.1:47823/hook || true")
# Windows: with "args", Claude Code starts cmd.exe itself, so it doesn't matter which shell it would use.
# "& exit /b 0" hides the failure when the bridge is down, and "Expect:" stops curl waiting for a go-ahead
# before it sends more than 1 MB (it would run into the 1 s limit and drop the event).
HOOK_ARGS_WIN = ["/d", "/c", "curl.exe", "-s", "-m", "1", "-o", "NUL", "-H", "Expect:",
                 "--data-binary", "@-", "http://127.0.0.1:47823/hook", "&", "exit", "/b", "0"]
# events without a tool name take no matcher
EVENTS = {"SessionStart": "*", "UserPromptSubmit": None, "PreToolUse": "*", "PermissionRequest": "*",
          "PostToolUse": "*", "PostToolUseFailure": "*", "Notification": "*", "Elicitation": "*",
          "Stop": None, "StopFailure": "*", "SubagentStop": "*", "SessionEnd": "*"}
MARK = "127.0.0.1:47823/"


def ours(group):
    return any(MARK in " ".join([h.get("command") or "", *map(str, h.get("args") or [])]) for h in group.get("hooks", []))


def our_hook():
    run = {"command": "cmd.exe", "args": HOOK_ARGS_WIN} if platform_os.IS_WIN else {"command": HOOK_CMD}
    return {"type": "command", **run, "async": True, "timeout": 5}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config-dir", default="~/.claude", help="Claude Code config folder (default ~/.claude)")
    ap.add_argument("--uninstall", action="store_true", help="remove Lump's hooks and status line")
    args = ap.parse_args()

    path = os.path.join(os.path.expanduser(args.config_dir), "settings.json")
    settings = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            settings = json.load(f)
        shutil.copy2(path, f"{path}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
    hooks = settings.setdefault("hooks", {})
    status_cmd = os.path.join(RUNTIME, "statusline.sh")

    changed = []
    for event, matcher in EVENTS.items():
        groups = hooks.get(event, [])
        if args.uninstall:
            kept = [g for g in groups if not ours(g)]
            if len(kept) != len(groups):
                changed.append(event)
                if kept: hooks[event] = kept
                else: hooks.pop(event, None)
        elif not any(ours(g) for g in groups):
            group = {"hooks": [our_hook()]}
            if matcher: group = {"matcher": matcher, **group}
            hooks[event] = groups + [group]
            changed.append(event)
    if not hooks:
        settings.pop("hooks")

    line = settings.get("statusLine") or {}
    if platform_os.IS_WIN:
        pass                                  # the bridge gets the usage limits itself (class UsageWatch)
    elif args.uninstall:
        if line.get("command") == status_cmd:
            settings.pop("statusLine"); changed.append("statusLine")
    else:
        os.makedirs(RUNTIME, exist_ok=True)
        shutil.copy2(os.path.join(ROOT, "tools", "mac", "statusline.sh"), status_cmd)
        os.chmod(status_cmd, 0o755)
        if not line:
            settings["statusLine"] = {"type": "command", "command": status_cmd}; changed.append("statusLine")
        elif line.get("command") != status_cmd:
            print(f"You already have a status line ({line.get('command')}), so it was left alone.\n"
                  f"Lump's usage colour needs {status_cmd} to see the status line JSON: call it from yours.")

    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2, ensure_ascii=False)
        f.write("\n")
    verb = "Removed" if args.uninstall else "Added"
    print(f"{verb}: {', '.join(changed)}" if changed else "Nothing to change.")
    print(f"({path})")


if __name__ == "__main__":
    sys.exit(main())

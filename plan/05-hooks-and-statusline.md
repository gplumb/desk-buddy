# 05 - Claude Code hooks and usage limits on Windows

**Goal:** `python tools\install_hooks.py` connects Claude Code to Lump on Windows, in the terminal and in the desktop app's Code tab, and the bridge reads your usage limits itself. macOS behaviour stays the same.

**Status:** built and running on Windows 11 with Claude Code 2.1.358. In a terminal session Lump works, jumps at a permission prompt and celebrates, and Claude Code shows no errors with the bridge paused. The open desktop app picked up the hooks without a restart and reported a finished reply. The bridge reads both usage limits. Still to check: a permission prompt in the desktop app, and a run on a Mac.

## What we tested

| Question | Result |
|---|---|
| Which shell runs hooks? | Git Bash if it's installed, otherwise PowerShell (from the docs). Never `cmd.exe`, which this plan used to assume. |
| The `cmd.exe` command planned before | **Harmful.** Git Bash reads `& exit /b 0` differently: the event arrives empty, the hook exits with 2, and Claude Code blocks the prompt. |
| The macOS command, unchanged | Works in Git Bash, and stays quiet when the bridge is down. |
| `curl.exe` started directly, no shell | Works, but shows "hook failed" when the bridge is down. |
| Claude Code's built-in `http` hooks | Not supported for `SessionStart`, can't be async, and show errors when the bridge is down. |
| `cmd.exe` started directly, no shell | **Chosen.** All events arrive, accents and emoji included, and nothing is shown when the bridge is down. |
| Does `cmd.exe` flash a window? | No. None appeared with the desktop app's copy of Claude Code running without a console. |
| Permission prompts | `PermissionRequest` arrives, then `Notification` (`permission_prompt`). |
| Sessions already open | Pick up new hooks without a restart. |
| Real bridge | Followed a test session from working to done to idle. |
| Settings file | `%USERPROFILE%\.claude\settings.json`, so the current `~/.claude` default is right. |

### The desktop app

- **Code tab:** uses the same settings file, according to the docs. Past desktop sessions on this PC ran hooks from user-level plugins, and the app's own copy of Claude Code delivered every event with the chosen hook.
- **Usage limits:** the status line didn't run in a desktop-style session, so the bridge asks the CLI instead (see "Usage limits").
- **Chat and Cowork:** not covered by these hooks. That's phase 09.

## The hook

On Windows, each event gets:

```python
HOOK_WIN = {"type": "command", "command": "cmd.exe",
            "args": ["/d", "/c", "curl.exe", "-s", "-m", "1", "-o", "NUL", "-H", "Expect:",
                     "--data-binary", "@-", "http://127.0.0.1:47823/hook", "&", "exit", "/b", "0"],
            "async": True, "timeout": 5}
```

- With `args`, Claude Code starts the program directly, so it doesn't matter whether Git Bash is installed.
- `& exit /b 0` is correct here because `cmd.exe` really does run it. It hides the failure when the bridge is down.
- `-H Expect:` keeps large events. Without it, `curl` waits for a go-ahead before sending more than 1 MB, hits the 1-second limit and drops the event. With it, 30 MB arrived in 0.2 s. The macOS command probably has the same problem; leave it for the Mac test run.
- There's no `Content-Type` header, because it would need quoting and the bridge doesn't check it.
- Keep `async`. With the bridge down, a call can take the full second before it gives up.

The events and matchers in `install_hooks.py` are all still valid.

## Usage limits

The bridge gets them by running Claude Code's own usage command:

```
claude -p "/usage" --output-format json --no-session-persistence --strict-mcp-config --settings "{\"disableAllHooks\":true}"
```

Tested from the bridge's own Python, with no window:

- It takes about 0.9 s, makes no model call and costs nothing.
- It gives both limits, which belong to the account, so terminal and desktop use both count.
- `disableAllHooks` is needed. Without it the check runs the session hooks, and Lump would think you'd started a new session.

The answer is text inside the JSON's `result`:

```
Current session: 1% used · 18m of 5h · resets Dec 27, 3:10pm (Europe/London)
Current week (all models): 2% used · day 2 of 7 · resets Jan 2, 2027, 8am (Europe/London)
```

```python
USAGE_LINE = re.compile(r"^Current (session|week \(all models\)): (\d+(?:\.\d+)?)% used", re.M)
```

In the bridge:

- Map `session` to `five_hour` and `week` to `seven_day`, and pass them to `set_usage()` with `source="cli"`. Leave out the reset time; regular checks replace it.
- Check every 5 minutes while Claude is in use, and every 30 minutes otherwise, so his colour recovers after a limit resets. Name both constants at the top of `buddy_bridge.py`.
- Run it on its own thread with a 20 s timeout, `CREATE_NO_WINDOW`, no input, and the runtime folder as its working folder.
- Find `claude.exe` on PATH, then at `%USERPROFILE%\.local\bin\claude.exe`, then the desktop app's newest copy under `%LOCALAPPDATA%\Claude-Data\claude*\claude-code\`. That copy answered in 1.1 s.
- The wording could change in a later version. If neither line matches, keep the last reading and log it once. `usage_watch` in `/status` says `ok` or what went wrong.
- Windows only for now, and only the main account. macOS keeps its status line.

### Alternatives

- **Status line (`Statusline.ps1`):** a corrected version worked, but only in terminal sessions. It also takes about 0.4 s of PowerShell per update, and does nothing for people who already have a status line. The version planned before printed nothing, because `$input` is a reserved name in PowerShell.
- **The desktop app's usage button:** it's readable, for example `Usage: Weekly · all models: 2%, Resets Sat 8:00 AM`, and the bridge already understands that wording. It only showed one limit and needs the window open. The phase 09 helper picks it up as an extra.

## Files to touch

| File | Change |
|---|---|
| `tools/install_hooks.py` | Use the Windows hook, and skip the status line on Windows. Details below. |
| `tools/buddy_bridge.py` | Check usage limits through the CLI on Windows. |
| `tests/test_install_hooks.py` | New. Runs on temporary folders, for both systems. |
| `tests/test_bridge.py` | Add usage checks, using saved text instead of the real CLI. |

In `install_hooks.py`:

- `ours()` only looks for the bridge address in `command`. Make it look in `args` too, or running the installer twice would add everything twice and `--uninstall` would miss it.
- Leave the status line alone on Windows. On macOS, keep installing `tools/mac/statusline.sh`.
- Read and write `settings.json` as UTF-8. Python's default on Windows can garble accented characters.
- Keep today's behaviour: back up the file first, leave other hooks alone, and don't replace an existing status line.

## How to test this phase

Without Lump:

1. `python -m unittest discover -s tests -p test_install_hooks.py` covers a new install, a second run that changes nothing, uninstall, other hooks and an existing status line left alone, accented characters, and both systems' commands.
2. `test_bridge.py` covers reading both limits, wording it doesn't recognise, a missing `claude`, and a timeout.

With the bridge running:

1. Run `python tools\install_hooks.py`. Check that a backup was made and existing settings are still there.
2. In a terminal session, send a prompt. Lump works, then celebrates. Then test a permission prompt, which is Claude Code asking "Do you want to proceed?" before it runs a command or edits a file. Switch the session to manual mode, because auto mode answers most of these itself, and ask it to create a folder. Lump jumps until you answer.
3. Check that `usage` in `http://127.0.0.1:47823/status` matches `/usage` in Claude Code, and that the check doesn't add a session or make Lump react.
4. Repeat step 2 in the desktop app's Code tab, including the permission prompt. Sessions there have been starting in auto mode on this PC, so switch to manual first. The app shows the question its own way, and we haven't yet seen the event arrive from it.
5. Run `Pause-Bridge.ps1` and send a prompt. Claude Code should show no errors. Then run `Resume-Bridge.ps1`.
6. Run `python tools\install_hooks.py --uninstall`. Only Lump's hooks are removed.

## Still to check

- A plain permission prompt in the desktop app (step 4). A question from Claude in the Code tab did send `PermissionRequest`, and Lump went to "needs you".
- A PC without Git Bash. The hook doesn't use it, but we haven't tried one.
- Claude Code installed through npm. The bridge only looks for `claude.exe`, so usage limits may be missing there.
- Usage limits on a PC with only the desktop app. The app's copy of Claude Code answers here, but this PC is also signed in through the terminal.
- A run on a Mac.

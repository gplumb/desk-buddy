# 09 - Chat and Cowork status on Windows (`appwatch`)

**Goal:** Lump reacts to Chat and Cowork in the Claude desktop app on Windows, as he does on macOS.

**Status:** planned. Build it after the bridge (04) and hooks (05); it needs a running bridge to report to.

## What it does

Chat and Cowork have no hooks. On macOS, `tools/appwatch/main.swift` reads the app's accessibility tree and posts button labels, status text and sidebar badges to the bridge at `/app`. The bridge decides what counts as "working" or "needs you".

The Windows version does the same through **UI Automation**, the accessibility system built into Windows. The bridge's rules stay shared.

## What we know so far

Tested on Windows 11 with Claude desktop 20.3155.1.0:

| Check | Result |
|---|---|
| Permission | No prompt needed |
| Content | About 645 elements: buttons, tabs, separate pages, 64 status areas |
| First scan | Only 15 elements; the full set was there 2 seconds later |
| Scan time | 30 to 120 ms |
| CPU | No consistent increase at one scan a second; the app's own use varied more than the scans did |
| Window closed to the tray | No window found, so nothing to read |

Still to check, before writing the helper:

1. Labels during a Chat reply ("Stop response", "Claude is responding").
2. Labels while Cowork is working and while it waits for an answer.
3. What can be read when the window is minimised, or fully covered by another one.
4. CPU over a longer run, including any lasting cost of the app keeping its accessibility tree switched on.

## Files to touch

| File | Change |
|---|---|
| `tools/win/appwatch.py` | New. The helper. |
| `tools/win/Install-Bridge.ps1` | Install the `uiautomation` package and a second scheduled task, `DeskBuddyAppWatch`; remove it on `-Uninstall`. |
| `tools/buddy_bridge.py` | Only if the Windows labels differ from the ones it matches today. |
| `tests/test_appwatch_win.py` | New. Uses made-up element trees, so it needs neither the app nor Windows. |

A separate task, as on macOS, means a stuck scan can't hold up the bridge.

## The helper

- Find windows owned by the desktop app's `Claude.exe`. Match the full path, because the Claude Code CLI is also called `claude.exe`.
- Send the same report as the Mac helper: `{"trusted": true, "copies": [{"account", "pages", "sidebar", "tabs", "labels"}]}`.
- Fetch names and types in one cached request per scan, not one call per element.
- Ignore the first scan of a new window.
- Skip the content of Claude Code pages, since hooks cover those, but keep the section tabs.
- **Privacy:** same limits as macOS. Send only short control labels, status text and conversation titles, only to `127.0.0.1`. Never send or log message text.
- Report one account, `personal`. Several copies of the app side by side can come later.

## How often to poll

Scan every **2 seconds**, the same as the Mac helper. The measurements above show no problem with that. The figure lives in one place, at the top of `appwatch.py`:

```python
SCAN_EVERY = 2      # seconds between scans; "app_scan_seconds" in config.json overrides it
```

The helper re-reads `config.json` when it changes, as the bridge does, so the rate can be changed without reinstalling or restarting anything. Ignore values that aren't numbers, and treat anything under 1 as 1.

Two safeguards, whatever the setting:

- **Nothing to read:** with no Claude window, or the PC locked, skip the scan and only look for a window.
- **Slow scans:** wait at least 20 times as long as the last scan took. A 100 ms scan still fits the 2 s default; a 500 ms scan means a 10 s gap.

Post a report only when something changed, plus one every 30 s, as the Mac helper does.

The bridge's own polling is covered in `04-bridge-install-windows.md`.

## How to test this phase

1. `python -m unittest discover -s tests -p test_appwatch_win.py`: labels become the right report, Claude Code content is skipped, and the wait follows `app_scan_seconds`, bad values and slow scans included.
2. Ask something in Chat. Lump works while it replies, then celebrates.
3. Give Cowork a task that needs an answer. Lump waves, and stops once you reply.
4. Repeat 2 with Claude behind another window, then minimised. Write down what works.
5. Close Claude to the tray, then quit it. Lump doesn't get stuck on "working".
6. Leave it running for 10 minutes with Claude idle and compare CPU with the helper stopped. Aim for under 1% of one core for the helper, with no clear rise in the app.

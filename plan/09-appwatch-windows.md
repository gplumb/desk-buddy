# 09 - Chat and Cowork status on Windows (`appwatch`)

**Goal:** Lump reacts to Chat and Cowork in the Claude desktop app on Windows, as he does on macOS.

**Status:** built, installed and tried with Lump on Windows 11 with Claude desktop 20.3155.1.0. It works while the app's window is open, including behind other windows. See "Still to check" for the rest.

## What it does

Chat and Cowork have no hooks. On macOS, `tools/appwatch/main.swift` reads the app's accessibility tree and posts button labels, status text and sidebar badges to the bridge at `/app`. The bridge decides what counts as "working" or "needs you".

`tools/win/appwatch.py` does the same through **UI Automation**, the accessibility system built into Windows. The bridge's rules stay shared. No permission prompt is needed.

The app's **Code** tab isn't covered here, because hooks already do that (05), permission prompts included. That also goes for plain chats started from the Code tab. This helper is for the **Claude** tab, where Chat and Cowork now share one page.

## What we found

| What | What the app shows |
|---|---|
| Replying | Button `Stop response`, status `Claude is responding`, sidebar badge `Running` |
| Asking you a question | Status `Asking a question`, sidebar badge `Awaiting answer` |
| Carrying on after your answer | Status `Answer sent. Claude is responding.` |
| Finished | Status `Claude finished the response`, no badge |
| A new chat | Called `Claude` or `New chat`, and `Untitled` in the sidebar, until it gets its title a few seconds into the reply. The title can change again later. |

| Window | Can he follow it? |
|---|---|
| Open, or completely covered by another window | Yes |
| Minimised, or closed to the tray | No. It can still be read, but the labels freeze until you open it again. |

A scan takes about 20 to 30 ms. The helper used 0.28% of one core over 50 seconds that included a reply.

## Files

| File | Change |
|---|---|
| `tools/win/appwatch.py` | New. The helper. |
| `tools/platform_os.py` | Finds the app's open windows. |
| `tools/win/keep_running.py` | Can run the helper as well as the bridge. |
| `tools/win/Install-Bridge.ps1` | Installs `comtypes` and a second scheduled task, `DeskBuddyAppWatch`; `-Uninstall` removes both tasks. |
| `tools/buddy_bridge.py` | Renamed chats, windows that go away and come back, long jobs, and "Needs your input". |
| `tests/test_appwatch_win.py`, `tests/test_bridge.py` | Tests with made-up windows, so they need neither the app nor Windows. |
| `tools/win/tests/Test-Bridge.ps1` | Checks the installed helper too. |

A separate task, as on macOS, means a stuck scan can't hold up the bridge.

## How it behaves

- **Only known wording is sent.** The app repeats bits of messages in button names, status areas and loose text, so anything the helper doesn't recognise is dropped, and so is the box you type in. It sends conversation titles too. Everything goes to `127.0.0.1` only. If the app's wording changes, update the patterns at the top of `appwatch.py`.
- **Minimised or in the tray:** the window is left out. If Claude was working, Lump carries on for up to 3 minutes. Open the window in that time and he picks up where Claude is; after that he goes quiet. If Claude was waiting for you, he stops jumping.
- **A new chat getting its title** stays one job, with no celebration halfway.
- **Long jobs:** Lump keeps working for as long as the app's labels keep changing. If nothing in the app changes for 5 minutes, he gives up 8 minutes later.
- **One account**, `personal`. Several copies of the app side by side can come later.

## How often it looks

Every **2 seconds**, the same as the Mac helper. `"app_scan_seconds"` in `config.json` changes it without a restart; values under 1 count as 1, and anything that isn't a number is ignored. It always waits at least 20 times as long as the last scan took. It reports when something changed, and every 30 seconds.

The bridge's own polling is covered in `04-bridge-install-windows.md`.

## How to test this phase

1. `python -m unittest discover -s tests`
2. `pwsh tools\win\Install-Bridge.ps1`, then `pwsh tools\win\tests\Test-Bridge.ps1`.
3. In the app's **Claude** tab, ask for a 600-word story. Lump works, then celebrates.
4. Ask: "Ask me a multiple-choice question about my favourite colour, then write a haiku about it". Lump jumps until you answer. The second half matters: if you only ask for a question, Claude may put a quiz in its reply and finish, and then nothing is waiting for you.
5. Start another story, minimise the window, and open it again after 30 seconds. Lump shouldn't be stuck on "working".

To see what the helper reads: `%LOCALAPPDATA%\desk-buddy\venv\Scripts\python.exe tools\win\appwatch.py --show`

## Still to check

- A permission prompt in Cowork. Creating a file didn't cause one, so the wording is a guess based on the Mac rules (`Allow`, `Deny` and so on).
- Quitting the app while it's working, and locking the PC. Quitting should look the same as minimising. If the labels freeze while it's locked, the 5-minute limit above covers it.
- CPU over a longer run, including any cost to the app itself.
- A run on a Mac: the bridge changes apply there too.

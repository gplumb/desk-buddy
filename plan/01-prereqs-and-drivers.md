# 01 - Prerequisites and drivers (Windows)

**Goal:** a Windows 10 or 11 user can see what to install before they start, **without needing an IDE**.

**Done:** the list is in `README.md`, under "Build one". People install the tools themselves, so there's no install script.

## Why each one is needed

| Thing | Needed by |
|---|---|
| **PowerShell 7** | Every script in `tools\win` (`#Requires -Version 7.0`). |
| **Python 3.11+** | The bridge, flashing, Wi-Fi setup, hooks, making clips. The README gives 3.14, which is what this was built and tested with. |
| **Git** | Cloning the repo. Git Bash isn't needed. |
| **PlatformIO Core** | `Flash.ps1`, `ota.py` and `ForceUpdate.ps1`. They need `pio` on PATH. |
| **CH343 driver** | Anything over USB. Windows has no driver for this chip. |
| **Visual Studio C++ tools** (optional) | Making clips and baking his drawings. See `10-clips-windows.md`. |
| **FFmpeg** (optional) | `export_frames.py --gif`. |

The scripts install their own Python packages.

## Details worth knowing

- **PATH.** winget's Python adds itself and its `Scripts` folder to PATH, so `python -m pip install platformio` is enough for `pio` to work in a new terminal. With `--user`, or if pip can't write to Python's own folder, `pio` goes in `%APPDATA%\Python\Python314\Scripts` instead, which has to be added to PATH by hand.
- **The driver is in the repo**, at `drivers\win\Driver\SETUP.EXE` (signed by WCH), for convenience. It comes from WCH's [download page](https://www.wch-ic.com/downloads/CH343SER_ZIP.html), which the README links to. `.gitattributes` keeps git from changing it (see `07-git-crlf.md`).
- **`curl.exe`** is used by the hooks and has come with Windows since Windows 10 version 1803.

## Not needed on Windows

- **Xcode, Homebrew and `jq`:** only the Mac scripts use them.
- **An IDE:** everything runs from a terminal.
- **Google Chrome:** Edge does the same job. Chrome is used if it's installed.

## How to test this phase

On a clean Windows PC or VM, follow the README's list. In a new PowerShell 7 window:

1. `python --version` gives 3.11 or later, and `pio --version` gives PlatformIO Core 6 or later.
2. With the driver installed and the board plugged in, `tools\win\Check-Device.ps1` finds it.
3. Only the installers ask for administrator rights.

Checked so far: the winget names exist, and winget's Python sets PATH. The full list hasn't been tried on a clean PC.

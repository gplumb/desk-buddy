# 01 - Prerequisites and drivers (Windows)

**Goal:** from a clean Windows 10/11 box, get every tool the rest of the port needs, **without pulling in an IDE**. One `.ps1` the user runs once.

## What the user must have

| Thing | Why | How to get it |
|---|---|---|
| **Windows 10 (1803+) or Windows 11** | `curl.exe` and native mDNS (`*.local`) ship from this build on | - |
| **PowerShell 7 (`pwsh`)** | Modern JSON, `&&`/`||`, consistent across OS versions | `winget install --id Microsoft.PowerShell -e` |
| **Python 3.11+** with "Add to PATH" | Bridge, `ota.py`, `wifi_setup.py`, PlatformIO | `winget install --id Python.Python.3.12 -e` |
| **Git for Windows** (optional but recommended) | Gives Git Bash - a convenient POSIX shell for running the existing `.sh` scripts if desired | `winget install --id Git.Git -e` |
| **PlatformIO Core (CLI only)** | Firmware build/upload | `python -m pip install --user platformio` then make sure `%APPDATA%\Python\Python312\Scripts` is on PATH (or use `python -m platformio` everywhere) |
| **WCH CH343SER driver** | USB-serial chip on the ESP32-S3-LCD-1.3-C. Windows has **no built-in driver** for CH343 (it has one for CH340, not CH343). | Download from `https://www.wch-ic.com/downloads/CH343SER_ZIP.html`, run `SETUP.EXE`, approve. Driver version ≥ 1.5 is known-good.<br><br>Run `tools\win\Check-Device.ps1` once installed.|
| **FFmpeg** (optional) | Only if you want `tools/export_frames.py --gif` to produce GIFs | `winget install --id Gyan.FFmpeg -e` |
| **Visual Studio C++ tools** | His extra animations. The repo has them as source, so each PC converts them (`export_frames.py`). Lump works without them, but never plays a clip. It's a download of several GB. | Visual Studio with "Desktop development with C++", or the free Build Tools: `winget install --id Microsoft.VisualStudio.2022.BuildTools -e --override "--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"`. See `10-clips-windows.md`. |
| **Chromium browser for `--bake`** | Only if you'll bake art locally (`export_frames.py --bake`) | **Nothing to install - Microsoft Edge ships with Windows 11 and will be used automatically.** If you'd rather use Chrome, `winget install --id Google.Chrome -e` and `export_frames.py` will pick it up; Chrome takes precedence when both are present. |

## Explicitly NOT required (unlike macOS)

- **Xcode / Xcode command-line tools** - only used on macOS for `swiftc` (`appwatch`, `lumpbar`) and `codesign`. `lumpbar` isn't being ported, and the Windows `appwatch` (09) is Python. Only making clips needs a compiler (see the table).
- **Homebrew** - replaced by `winget`.
- **`jq`** - replaced by PowerShell's `ConvertFrom-Json`.
- **An IDE** - everything runs from `pwsh` or Git Bash.
- **Google Chrome** - Microsoft Edge is already installed on every Windows 11 box, is the same Chromium codebase, and accepts every flag `export_frames.py` passes (`--headless=new`, `--disable-gpu`, `--user-data-dir=…`, `--no-first-run`, `--no-default-browser-check`). The rendering backend (Skia) is the same, so the baker's pixel-diff tolerances (`MAX_MEAN=2.0`, `MAX_FAR=300` in `tools/export_frames.py`) absorb any sub-pixel rasterization noise. Code change required: extend the `CHROME` resolver in `tools/export_frames.py:42-43` to also look for `msedge.exe` at `%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe` (and the `%ProgramFiles%` fallback) after the existing Chrome/Chromium probes. The `CHROME` env var remains an escape hatch for users who want to force a specific binary.

## The script: `tools/win/Install-Prereqs.ps1`

Drop-in sketch (full version written in Phase 1):

```powershell
#Requires -Version 7.0
$ErrorActionPreference = 'Stop'

function Need($id, $name) {
  if (winget list --id $id -e 2>$null | Select-String -Quiet $id) {
    Write-Host "[ok] $name"
  } else {
    Write-Host "[installing] $name"
    winget install --id $id -e --accept-package-agreements --accept-source-agreements
  }
}

Need 'Microsoft.PowerShell'       'PowerShell 7'
Need 'Python.Python.3.12'         'Python 3.12'
Need 'Git.Git'                    'Git for Windows'

# C++ compiler, for his extra animations. It's a big download, so ask first, and skip it if any Visual Studio has it
$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
$cpp = if (Test-Path $vswhere) { & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath }
if ($cpp) { Write-Host '[ok] C++ compiler' }
elseif ((Read-Host 'Install the C++ compiler for his extra animations (several GB)? [y/N]') -eq 'y') {
  winget install --id Microsoft.VisualStudio.2022.BuildTools -e --accept-package-agreements --accept-source-agreements `
    --override '--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended'
}

# PlatformIO: pip, user scope
python -m pip install --user --upgrade platformio
$pioScripts = Join-Path $env:APPDATA 'Python\Python312\Scripts'
if ($env:Path -notlike "*$pioScripts*") {
  [Environment]::SetEnvironmentVariable(
    'Path', "$([Environment]::GetEnvironmentVariable('Path','User'));$pioScripts", 'User')
  Write-Host "[note] PATH updated; open a new terminal for 'pio' to resolve."
}

# CH343 driver: download, verify, launch installer
$ch343Url = 'https://www.wch-ic.com/downloads/file/418.html'  # verify current link before shipping
$dst = Join-Path $env:TEMP 'CH343SER.ZIP'
Invoke-WebRequest -Uri $ch343Url -OutFile $dst
$expected = 'TODO_SHA256_HERE'  # pin this in Phase 1
$actual = (Get-FileHash $dst -Algorithm SHA256).Hash
if ($actual -ne $expected) { throw "CH343 driver hash mismatch: got $actual" }
Expand-Archive $dst -DestinationPath (Join-Path $env:TEMP 'CH343SER') -Force
Start-Process (Join-Path $env:TEMP 'CH343SER\SETUP.EXE') -Verb RunAs -Wait
```

**Open questions to resolve before writing the real script:**
- What's the canonical WCH download URL that we're willing to pin? The site's URLs are brittle. Fallback: bundle a copy under `tools/win/vendor/` with a note about the WCH license.
- Do we want to support PS 5.1 as a fallback (drop the `#Requires -Version 7.0`)? Current plan: no.

## How to test this phase

1. Spin up (or roll back) a Windows VM with nothing installed.
2. Run `pwsh tools\win\Install-Prereqs.ps1`.
3. Reopen the terminal. Check:
  - `python --version` → 3.12+
  - `pio --version` → PlatformIO Core 6+
  - `curl.exe --version` → built-in
  - Device Manager → "USB-Enhanced-SERIAL-A CH343 (COMx)" appears when the board is plugged in.
4. Nothing above requires admin except the driver installer.

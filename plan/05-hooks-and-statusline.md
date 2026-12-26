# 05 - Claude Code hooks and status line on Windows

**Goal:**
- `tools/install_hooks.py` installs hook commands that work when Claude Code runs them on Windows.
- `tools/statusline.sh` (bash + jq) gets a sibling `tools/windows/Statusline.ps1`.

## Problem 1: hook command is a bash one-liner

`install_hooks.py` embeds:

```
HOOK_CMD = ("curl -s -m 1 -o /dev/null -H 'Content-Type: application/json' "
            "--data-binary @- http://127.0.0.1:47823/hook || true")
```

Claude Code on Windows runs hooks through `cmd.exe`. On `cmd.exe`:
- `/dev/null` is invalid; must be `NUL`.
- `||` works but there's no POSIX `true`; use `& exit /b 0`.
- Single-quoted `'Content-Type: application/json'` is treated literally by `cmd.exe` (no quoting). Use double quotes, escaped where needed.
- `curl` exists as `curl.exe` on Win10 1803+.

Windows command:

```
curl.exe -s -m 1 -o NUL -H "Content-Type: application/json" --data-binary @- http://127.0.0.1:47823/hook & exit /b 0
```

## Fix: OS-detect inside `install_hooks.py`

```python
import sys

HOOK_CMD_POSIX = ("curl -s -m 1 -o /dev/null -H 'Content-Type: application/json' "
                  "--data-binary @- http://127.0.0.1:47823/hook || true")
HOOK_CMD_WIN   = ('curl.exe -s -m 1 -o NUL -H "Content-Type: application/json" '
                  '--data-binary @- http://127.0.0.1:47823/hook & exit /b 0')

HOOK_CMD = HOOK_CMD_WIN if sys.platform.startswith("win") else HOOK_CMD_POSIX
```

## Fix: status line

Today `settings.json`'s `statusLine.command` is set to `~/.desk-buddy/statusline.sh` (absolute, expanded). On Windows we need `%LOCALAPPDATA%\desk-buddy\Statusline.ps1` **invoked via `pwsh.exe`** because Claude Code won't execute a `.ps1` directly through `cmd.exe`'s default associations:

```python
runtime = platform_os.runtime_dir()
if sys.platform.startswith("win"):
    status_script = runtime / "Statusline.ps1"
    shutil.copy2(ROOT / "tools" / "windows" / "Statusline.ps1", status_script)
    status_cmd = f'pwsh -NoProfile -ExecutionPolicy Bypass -File "{status_script}"'
else:
    status_script = runtime / "statusline.sh"
    shutil.copy2(ROOT / "tools" / "statusline.sh", status_script)
    status_script.chmod(0o755)
    status_cmd = str(status_script)
settings["statusLine"] = {"type": "command", "command": status_cmd}
```

## `tools/windows/Statusline.ps1`

```powershell
#Requires -Version 7.0
$input = [Console]::In.ReadToEnd()

# Forward to the bridge (fire-and-forget, ignore errors)
try {
  Invoke-RestMethod -Uri 'http://127.0.0.1:47823/usage' -Method Post `
    -Body $input -ContentType 'application/json' -TimeoutSec 1 | Out-Null
} catch {}

# Print the compact status line
try {
  $o = $input | ConvertFrom-Json
  $parts = @()
  if ($o.model.display_name)                     { $parts += $o.model.display_name }
  if ($null -ne $o.rate_limits.five_hour.used_percentage) {
    $parts += ('5h {0}%' -f [math]::Floor($o.rate_limits.five_hour.used_percentage))
  }
  if ($null -ne $o.rate_limits.seven_day.used_percentage) {
    $parts += ('week {0}%' -f [math]::Floor($o.rate_limits.seven_day.used_percentage))
  }
  ($parts -join ' · ')
} catch { '' }
```

Zero external deps; uses only built-in cmdlets.

## settings.json location on Windows

Claude Code uses `%APPDATA%\Claude\settings.json` on Windows (the `AppData\Roaming` path), **not** `~/.claude/settings.json`. Verify this against the CLI docs before shipping, and change the default in `install_hooks.py`:

```python
DEFAULT_CONFIG_DIR = (
    Path(os.environ["APPDATA"]) / "Claude"
    if sys.platform.startswith("win")
    else Path("~/.claude").expanduser()
)
```

**Action item:** confirm the exact path with the user / the Claude Code docs during Phase 4. If it's `%USERPROFILE%\.claude` on Windows too (which it may well be - Claude Code tends to use POSIX-ish paths even on Windows), then the default stays `~/.claude` and expands correctly via `os.path.expanduser`.

## Async behavior

`"async": true` in the hook group is respected cross-platform by Claude Code; no change needed.

## How to test this phase

1. Install the bridge (Phase 4) so there's something listening on port 47823.
2. `python tools\install_hooks.py`.
3. Open settings.json - the right file, with the right command string for Windows.
4. Start Claude Code in a terminal; send a prompt.
5. Watch `%LOCALAPPDATA%\desk-buddy\bridge.out` for incoming hook POSTs.
6. The status line should print "Opus 4.7 · 5h 12% · week 3%" (or similar) in Claude Code's status area.
7. `python tools\install_hooks.py --uninstall` removes exactly what it installed.

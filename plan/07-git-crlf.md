# 07 - Git line endings on Windows

**Observed:** on a fresh checkout at `D:\code\github\buddy` with `core.autocrlf=false`, `git status` shows **every file as modified**. No actual content changed; the files exist in HEAD with one line-ending style and in the working tree with another.

## Why

Git for Windows' installer often sets `core.autocrlf=true` by default, which converts LF→CRLF on checkout and CRLF→LF on commit. If the repo has no `.gitattributes` (this one doesn't), the working-tree copies get CRLF but HEAD stays LF - showing everything modified until the user commits or explicitly resets.

On this machine, `core.autocrlf=false` - so it may be something else: a previous checkout with `autocrlf=true` wrote CRLF-wrapped files, then the setting flipped. Or the working tree was updated by a non-git tool.

## Fix

Two parts, both safe:

### 1. Add `.gitattributes`

```
# .gitattributes - normalise line endings across platforms
* text=auto eol=lf

# Keep these in their native form
*.png binary
*.jpg binary
*.gif binary
*.bin binary
*.stl binary
*.ttf binary
*.wav binary

# Shell scripts and Python: force LF even on Windows
*.sh    text eol=lf
*.py    text eol=lf

# PowerShell: CRLF is the Windows convention
*.ps1   text eol=crlf
*.psm1  text eol=crlf
*.cmd   text eol=crlf
*.bat   text eol=crlf
```

Commit this on `Windows`. Then on any machine (Mac or Windows):

```bash
git add --renormalize .
git commit -m "Normalise line endings"
```

This produces one tidy renormalisation commit, after which `git status` is clean.

### 2. Document the recommended `core.autocrlf`

With `.gitattributes` in place, `core.autocrlf` becomes advisory. Recommend:

- **Windows:** `git config --global core.autocrlf true` (so new files edited in notepad-style tools get stored as LF).
- **macOS/Linux:** `git config --global core.autocrlf input`.

Add a short note in `README-Windows.md`.

## What to do right now on the `Windows` branch

Because the user asked us only to **plan**, not implement:

- Do **not** commit the `.gitattributes` yet.
- Do **not** run `git add --renormalize`. Both go in Phase 0 implementation after the plan is agreed.

The branch `Windows` currently contains the plan folder and nothing else.

## Why this matters for the port

- Shell scripts (`.sh`) with CRLF line endings fail with `/usr/bin/env\r: No such file or directory` in Git Bash and WSL. Must be LF.
- PowerShell is fine with either but conventionally CRLF.
- Python is fine with either but tooling (black, ruff) and diffs are noisier with mixed endings.
- The `firmware/data/lump.bin` file is binary: if `autocrlf=true` touches it without `.gitattributes`, it will corrupt it. Explicit `*.bin binary` rule prevents that - this alone is reason enough to add `.gitattributes` before anything else on Windows.

## Verification

After the renormalise commit, on this Windows checkout:

```bash
git status      # should be clean
file tools/mac/flash.sh  # "ASCII text" (not "with CRLF line terminators")
```

And on the current (pre-fix) state:

```bash
git diff --stat HEAD   # show the spurious diff
git diff tools/mac/flash.sh | head -5   # look for ^M markers (CR → LF or LF → CR)
```

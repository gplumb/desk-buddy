# 07 - Line endings

**Goal:** the same files on every system, whatever Git's `core.autocrlf` is set to, and no files shown as modified when nothing changed.

**Status:** done, in `.gitattributes`.

## The rules

| Files | Line endings |
|---|---|
| Everything that's text | LF, on Windows too. Shell scripts don't run with CRLF. |
| `*.ps1`, `*.psm1`, `*.cmd`, `*.bat` | CRLF on disk, the Windows convention |
| `drivers/` | Never touched |
| Pictures, `.bin`, `.clip`, `.stl`, fonts, sounds | Never touched |

`core.autocrlf` no longer matters in this repo, so there's nothing to set.

## What was wrong

- **Files shown as modified.** Git held LF, but most files on this PC had CRLF, left over from a checkout with `core.autocrlf=true`. It's `false` now. 272 files here were changed to LF, and the PowerShell scripts to CRLF. Git already held nearly all of them as LF, so only `firmware/platformio.ini` and `plan/02-flashing-windows.md` show up in the commit.
- **The USB driver was broken in git.** `CH343SER.INF` is signed, and Microsoft's catalog (`CH343SER.CAT`) lists its exact fingerprint. Git had stored both copies with LF, which don't match it, so anyone who cloned without CRLF conversion got a driver whose signature fails. The commit puts the original bytes back. The two header files in `drivers/win/LIB` are restored too.

## Other checkouts

After pulling this, a checkout that still has the old line endings can be refreshed. **This throws away uncommitted changes**, so commit or stash first:

```bash
git rm --cached -r -q .
git reset --hard
```

## How it was checked

- Checked out all the files with `core.autocrlf` set to `true`, `false` and `input`: identical each time, no CR in any `.sh` or `.py` file.
- The fingerprint of each `CH343SER.INF` is in its catalog.
- All the unit tests and the PowerShell tests pass.

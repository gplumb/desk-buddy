# Mac testing handover

For a new Claude session on a Mac. **[You]** marks steps that need a person.

**Goal:** show that the `windows` branch still does everything `main` does on a Mac, so it can be merged.

**Status:** not started. The Windows port (plans 01 to 10) is finished and running on Windows 11, but none of it has run on a Mac. The Mac scripts moved to `tools/mac`, and the bridge, clip maker, Wi-Fi setup and firmware are shared, so all of them need checking.

## Before leaving Windows
- **[You]** Commit and push everything, including this plan.
- **[You]** Run `tools\win\Pause-Bridge.ps1`, or both computers will try to drive Lump. The bridge starts again at the next Windows log-on.
- **[You]** Lump accepts one pairing token. To keep both computers paired, copy `lump_token` into the Mac's `~/.desk-buddy/config.json` yourself before setting up Wi-Fi there. Never commit it or paste it into a chat. Otherwise, run `Setup-WiFi.ps1` again on Windows afterwards.

## Start on the Mac
- Make a fresh clone. The branch's history was rewritten, so don't pull into an old one: `git clone -b windows https://github.com/gplumb/desk-buddy.git`
- **[You]** Open Claude Code there and say: "Read `.claude/rules.md`, `README.md` and `plan/11-mac-test.md`, then start the Mac tests."
- If Lump is already set up on this Mac, back up `~/.desk-buddy` and `~/.claude/settings.json`, and note what works today.

## 1. Install, following the README exactly
- `git status` is clean, and the scripts start without permission or line-ending errors.
- `tools/mac/flash.sh` builds, flashes and wakes him. If the upload fails, check the esptool version first: the script doesn't pin one, and Windows used 5.7.0.
- `tools/mac/install_bridge.sh` works twice in a row. `/status` shows `device: true` and `link: usb`.
- **[You]** Allow `deskbuddy-appwatch` under Accessibility.
- The unit tests pass. Expect 3 skipped: two are Windows only, and one needs `tzlocal`.

## 2. Claude Code, Chat and Cowork
- `install_hooks.py` run twice changes nothing the second time, and keeps other hooks. The status line works, and his colour follows usage.
- In a real session he works, reads during searches, directs helpers while agents run, jumps at a permission prompt, and celebrates. `/status` says `working` for the typing, scribbling, hammering, pacing, reading and team animations.
- **[You]** In the Claude app, try a Chat reply, a question, and a Cowork task with a permission prompt (not yet seen on Windows either).
- `claude_in_front` changes within a few seconds of switching apps.

## 3. Wi-Fi, sound and clips
- **[You]** Run `wifi_setup.py` and type the password. He joins, and `lump.local` answers. A blank network suggestion is fine: macOS can hide the name.
- **[You]** Move him from the Mac to a charger: `link` becomes `wifi`. Plug him back in: it returns to `usb`.
- `ota.py` sends only what differs. A second run sends nothing.
- **[You]** Listen for moments and tap gags. `volume` and `enabled` in `sounds.json` take effect straight away.
- `export_frames.py --clip all` makes all 234 clips. Play `coffee`, and save one GIF (needs ffmpeg).
- `export_frames.py --bake --out /tmp/lump.bin` succeeds. Using `--out` leaves the committed drawings alone.

## 4. Menu-bar Lump and uninstall
- `tools/lumpbar/build.sh` works with the committed pictures, and the app shows him typing for all six animations listed in section 2.
- Run `bake.py`, build again, and rerun the unit tests. Don't commit the new pictures without asking.
- Last of all, follow the README's Uninstall section. Other hooks and settings survive. Reinstall if he's staying on the Mac.

## Rules and finish
- Fix small Mac problems as they turn up, with a test where possible. Ask before changing how shared code behaves on Windows. Don't commit or push unless asked.
- Record each check here as passed, failed or not tested, with the macOS and Python versions. Correct any README step that was wrong.
- Back on Windows, pull. If shared code changed, rerun the tests and `Install-Bridge.ps1`. Then run `Resume-Bridge.ps1`.
- Merge into `main` only when sections 1 to 3 pass. Still to decide: the README's clone address, and whether WCH allows its driver to be included.

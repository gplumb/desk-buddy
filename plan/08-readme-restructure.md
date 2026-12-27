# 08 - README restructure

**Goal:** make setup easy to follow on Windows and macOS without two copies of everything.

**Done.** The first plan was separate install pages under `docs/`. We kept one README instead, because the setup steps are the same on both systems and only the commands differ.

## What's where

- **`README.md`**
  - **The introduction**, "What he does" and the pictures haven't changed.
  - **Build one** has the pre-requisites for macOS and Windows, then one **First-run** list with both commands for each step. "Lump on your Mac" is now "Menu-bar Lump (macOS only)".
  - **The later sections** give Mac commands, and Windows ones where they aren't the same apart from `python3`.
- **`tools/win/README.md`** lists every Windows script and its options, what's different from a Mac, and troubleshooting. GitHub shows it under the `tools/win` folder.

When a script in `tools/win` is added or its options change, update `tools/win/README.md`.

## Before merging

The clone address in First-run is `csimpkins22/desk-buddy`. That repo has none of the Windows work until this branch is merged there.

## How to test this phase

1. Every script, option and link in the two files exists.
2. Every user script in `tools\win` is listed.
3. Someone who hasn't seen the project can follow it on a clean Windows PC, and on a Mac.

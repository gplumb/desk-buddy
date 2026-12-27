# Lump, a desk buddy for Claude

<img src="design/media/lump-header.jpg" alt="Lump wearing sunglasses under a disco ball inside a small glass display" width="100%">

Lump is a little orange blob that sits on my desk and tells me what Claude is doing. He works while Claude works, waves when it needs me, and celebrates when it finishes.

I started with [Joe Bentham’s Lump](https://github.com/joebentham/desk-buddy). In this fork, I added a custom flipbook-style vector renderer that redraws each frame on the board from drawing instructions, a way to send him new animations over Wi-Fi, and a Claude Code skill that can make one and play it on the device. There are over 300 animations now, so depending on when you look over, he might be reacting to a failed test, having coffee, or riding a bike across the moon.

**[See Lump in action in the animation gallery.](https://csimpkins22.github.io/desk-buddy/)**

## What he does

- Shows whether Claude is working, waiting for you, or done. The counters in the corners tell you how many sessions are in each state.
- Goes from tangerine to red as you get close to your Claude usage limits.
- Reacts when you tap the glass. Sometimes it’s a banana peel. Sometimes it’s a cartoon bomb.
- Can also warn you about an upcoming meeting, hold up a letter for a Slack VIP, make little ocarina sounds, and go to sleep at night.

<img src="design/media/scenes-morning.jpg" alt="Lump waking up, drinking coffee, staring, and winking" width="100%">
<img src="design/media/scenes-daydream.jpg" alt="Lump bouncing to the moon, riding a rainbow, parachuting, and cycling" width="100%">
<img src="design/media/scenes-evening.jpg" alt="Lump sitting in flames, flipping a table, surviving a cartoon bomb, and stargazing" width="100%">

## Build one

You’ll need:

- A **Waveshare / SpotPear ESP32-S3-LCD-1.3** prism display. The one used here is the **ESP32-S3-LCD-1.3-C** option from [this listing](https://www.aliexpress.com/item/1005009887388696.html). Keep the stock case if you want to use the [3D-printable monitor mount](enclosure/print/).
- A **USB-C data cable** for the first flash.
- A **Mac** or a **Windows 10 or 11 PC** to run the bridge, and **Claude Code**. The Claude desktop app is optional and adds Chat and Cowork status.
- The tools for your computer, below.

### macOS

#### Pre-requisites

- Python 3
- [PlatformIO](https://platformio.org/) (`brew install platformio`)
- Xcode command line tools (`xcode-select --install`)

### Windows

#### Pre-requisites

Install the tools from any terminal:

| Tool | What it’s for | Install |
|---|---|---|
| [PowerShell 7](https://aka.ms/powershell) | Runs the scripts in `tools\win`. The PowerShell that comes with Windows is too old. | `winget install --id Microsoft.PowerShell -e` |
| [Python](https://www.python.org/downloads/) 3.11 or later | Runs the bridge and the tools. If you use the website’s installer, tick “Add python.exe to PATH”. | `winget install --id Python.Python.3.14 -e` |
| [Git](https://git-scm.com/downloads/win) | Downloads this repo. | `winget install --id Git.Git -e` |
| [PlatformIO](https://platformio.org/) | Builds the firmware. Install it last, from a new PowerShell 7 window. | `python -m pip install platformio` |

#### Optional tools

| Tool | What it’s for | Install |
|---|---|---|
| [Visual Studio Build Tools](https://visualstudio.microsoft.com/downloads/), several GB | Making his clips. Lump works without it, but his clips won’t play until you’ve made them. Skip it if you have Visual Studio with “Desktop development with C++”. | See below |
| [FFmpeg](https://ffmpeg.org/download.html) | Saving clips as GIFs. | `winget install --id Gyan.FFmpeg -e` |

```powershell
winget install --id Microsoft.VisualStudio.2022.BuildTools -e --override "--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
```

#### USB driver

Windows doesn’t come with a driver for this board. You can get one from [WCH](https://www.wch-ic.com/downloads/CH343SER_ZIP.html), or use the copy checked into this repo (`drivers\win\Driver`). Run `SETUP.EXE`, approve the administrator prompt, and choose **Install**.

### First-run

On either system, download the repo:

```bash
git clone https://github.com/csimpkins22/desk-buddy.git
cd desk-buddy
```

Then run these from that folder. On Windows, use PowerShell 7.

1. **Flash the display.** Plug it in with the USB cable.
   - **macOS:** run `tools/mac/flash.sh`. The script paces the upload because this board’s USB-serial chip can drop bytes during a standard PlatformIO upload on macOS.
   - **Windows:** run `tools\win\Check-Device.ps1`. It tells you whether Windows can see the device, and what to try if it can’t. Then run `tools\win\Flash.ps1`.
2. **Install the bridge.** It starts by itself whenever you log in.
   - **macOS:** run `tools/mac/install_bridge.sh`. If you use the Claude desktop app, allow `deskbuddy-appwatch` under **System Settings → Privacy & Security → Accessibility** so it can read Chat and Cowork status.
   - **Windows:** run `tools\win\Install-Bridge.ps1`. Chat and Cowork status needs no extra permission, but it only works while the Claude app’s window is open, not minimised.
3. **Connect Claude Code.** This backs up `~/.claude/settings.json`, keeps your existing hooks, and adds the session hooks. On a Mac it also adds a usage status line. Start a Claude Code session and Lump should wake up.
   - **macOS:** run `python3 tools/install_hooks.py`.
   - **Windows:** run `python tools\install_hooks.py`.
4. **Set up Wi-Fi if you want clips or wireless updates.** Leave the USB cable connected and use a 2.4 GHz network. The script sends the password directly to the board over USB. Once it’s done, you can power Lump from a USB charger or a monitor port.
   - **macOS:** run `~/.desk-buddy/venv/bin/python tools/wifi_setup.py`.
   - **Windows:** run `tools\win\Setup-WiFi.ps1`.
5. **Make his clips, if you want them.** These are his extra animations. They need Wi-Fi. Making them also needs Google Chrome on a Mac, or the Build Tools above on Windows.
   - **macOS:** run `python3 tools/export_frames.py --clip all`.
   - **Windows:** run `python tools\export_frames.py --clip all`.

To update him over Wi-Fi later, run `python3 tools/ota.py` (`python tools\ota.py` on Windows). To update the bridge, run its install script again.

The rest of this page gives commands as you’d type them on a Mac. Unless it says otherwise, they work on Windows if you type `python` instead of `python3`. The [Windows guide](tools/win/README.md) lists every Windows script and covers troubleshooting.

### Calendar, Slack, and sound

Lump’s settings are in `~/.desk-buddy` on a Mac and `%LOCALAPPDATA%\desk-buddy` on Windows. The bridge picks up changes to `config.json` as you make them. On Windows, `tools\win\Open-Settings.ps1` opens it for you.

| Setting | What it does |
|---|---|
| `calendar_ics` | Takes a private iCal URL. Lump turns blue over the 10 minutes before a meeting and plays an alert. |
| `my_email` | Lets the calendar integration skip meetings you’ve declined. |
| `slack_token` | Takes a Slack user token (`xoxp-…`) from your private Slack app. DMs and mentions can trigger a paper plane. The read-only scopes are `im:read`, `im:history`, `mpim:read`, `mpim:history`, `users:read`, and `search:read`. |
| `slack_vips` | Takes names as they appear in Slack. Lump holds up a letter while a DM from one of them is unread. |
| `auto_clips` | Set to `false` to turn off automatic clip playback. |

Lump has no speaker, so his sounds play on the computer running the bridge. Sound settings live in `sounds.json` in the same folder. Set `"enabled": false` to mute him. For a second Claude Code profile, run `python3 tools/install_hooks.py --config-dir ~/.claude-work`.

### Menu-bar Lump (macOS only)

There’s also a tiny version that sits by your MacBook’s notch, or in the menu bar on a Mac without one. It mirrors the desk display and hides when your desk monitor is connected and the physical Lump is online. Right-click to choose a desk monitor or select **All the Time**. You can also open **Lump** from Spotlight to get to that menu.

```bash
python3 tools/lumpbar/bake.py  # Requires Google Chrome
zsh tools/lumpbar/build.sh     # Builds and opens ~/Applications/Lump.app
```

To start it at login, add `Lump.app` under **System Settings → General → Login Items**.

### Uninstall

1. **Disconnect Claude Code.** Run `python3 tools/install_hooks.py --uninstall`. It removes only Lump’s hooks and status line. If you set up a second profile, run it again with the same `--config-dir`.
2. **Remove the bridge.** Run `tools/mac/install_bridge.sh --uninstall` on a Mac, or `tools\win\Install-Bridge.ps1 -Uninstall` on Windows.
3. **Delete what’s left, if you like.** Lump’s settings, sounds, and clips stay in `~/.desk-buddy` (`%LOCALAPPDATA%\desk-buddy` on Windows). That includes any calendar link or Slack token you added. On a Mac, delete `~/Applications/Lump.app` too if you built it.

## Make him do something new

Open Claude Code in this repo and ask it to make Lump do something. “Make him juggle” is enough to get started. The `lump-clip` skill writes the clip, bakes it, and plays it on the display. Fast mode can get an idea onto the screen in about a minute. There’s also a mode that reviews every frame.

If you want to write one yourself, start with [`coffee.js`](design/clips/coffee.js) and the [clip guide](design/clips/README.md). [`design/clip_kit.js`](design/clip_kit.js) has props, faces, and camera moves you can reuse.

```bash
python3 tools/export_frames.py --clip coffee --sheet coffee.png
python3 tools/export_frames.py --clip coffee --gif coffee.gif
python3 tools/export_frames.py --clip all
curl -X POST --data coffee 127.0.0.1:47823/play
```

Making clips needs a browser and a C++ compiler. On a Mac, that’s Google Chrome and the Xcode command line tools. On Windows, it’s Edge, which is already installed (Chrome is used instead if you have it), and Visual Studio or its free Build Tools with “Desktop development with C++”. GIF export needs ffmpeg. Clips need Wi-Fi and a computer that’s awake. The display can keep up to 32 clips in memory until it restarts. While Claude works, Lump types, scribbles, hammers, or paces at random. He reads while Claude searches or reads, and directs two helpers while agents run. The bridge can also play clips automatically when Claude finishes, runs tests, searches, edits files, starts an agent, needs an answer, or sits idle.

## How the drawing works

Claude drew Lump in code. His face, transitions, and tap reactions all live in [`design/lump.html`](design/lump.html). When you bake the art, the exporter records the Canvas drawing calls and checks that the ESP32 renderer can reproduce each frame. Most frames fit in about a kilobyte, roughly an eighth of what they took as pixels. Frames the renderer can’t reproduce are stored as pixels. The board plays them at 24 fps.

To work on his core animations, start the preview and open <http://localhost:8767/lump.html#gags>. The page reloads when you save, and you can pause and step through the frames.

```bash
python3 tools/export_frames.py 8767
```

When you’re happy with the result, bake it with `python3 tools/export_frames.py --bake`. It needs the same browser and compiler as making clips. That writes `firmware/data/lump.bin`. Send it over Wi-Fi with `python3 tools/ota.py --art`, or use `tools/mac/flash.sh` (`tools\win\Flash.ps1` on Windows) over USB.

## Where things live

| Path | What’s there |
|---|---|
| [`tools/buddy_bridge.py`](tools/buddy_bridge.py) | The bridge. It combines Claude’s session events and optional inputs into a state for the display. |
| [`tools/appwatch/`](tools/appwatch/) | The Swift helper that reads Chat and Cowork status on a Mac. |
| [`tools/mac/`](tools/mac/) and [`tools/win/`](tools/win/) | The setup scripts for each system. The Windows folder also has its own Chat and Cowork helper and a [guide](tools/win/README.md). |
| [`tools/platform_os.py`](tools/platform_os.py) | What differs between macOS and Windows, shared by the Python tools. |
| [`firmware/src/main.cpp`](firmware/src/main.cpp) and [`firmware/src/vec.h`](firmware/src/vec.h) | The frame player, drawing code, and device protocol. |
| [`tools/export_frames.py`](tools/export_frames.py) | The frame exporter and renderer checks. |
| [`design/device/`](design/device/) | The Blender model and video scripts. The model uses the real dimensions of the prism and plays Lump’s actual animations on its screen. |
| [`enclosure/`](enclosure/) | The adjustable monitor mount and [ready-to-print files](enclosure/print/). |

The bridge exposes `http://127.0.0.1:47823/status` for debugging and `http://127.0.0.1:47823/play` for listing animations. You can run the bridge tests without the display.

```bash
~/.desk-buddy/venv/bin/python -m unittest discover -s tests
```

On Windows:

```powershell
& "$env:LOCALAPPDATA\desk-buddy\venv\Scripts\python.exe" -m unittest discover -s tests
```

## Credit and license

Lump was created by [Joe Bentham](https://github.com/joebentham/desk-buddy). The code and 3D models are [MIT](LICENSE). The character, drawings, animations, and sounds are [CC BY-NC 4.0](LICENSE-ART.md). Credit Joe if you share your build or remix.

The USB driver in [`drivers/win`](drivers/win/) is © WCH. It’s included for convenience and isn’t covered by these licenses.

# Flipper Zero — DedSec / Watch Dogs pack

A Flipper Zero project in a Watch Dogs / DedSec style for **Unleashed firmware** (`unlshd-093c`, API 88.9):

1. **DedSec Uplink** — one Flipper app + one Windows tray companion talking over Bluetooth LE:
   a live PC monitor, a status board for your **Codex** and **Claude Code** sessions, a pocket
   **cmd.exe**, and **RF Hunter** — a passive Sub-GHz / NFC-field logger whose records the companion
   imports into an investigation window on the PC.
2. **Desktop animations** — nine original 1-bit Watch Dogs style idle animations for the dolphin desktop.

![DedSec Uplink screens](docs/uplink_screens.png)

*SYS · Codex sessions · session details · CMD · approval alert · update offer*

![Desktop animations](docs/animations.gif)

## DedSec Uplink

| Tab | What it shows |
|---|---|
| **SYS** | CPU, RAM, network and disk load (bars with autoscale, or text) and a CPU history graph |
| **CDX** | Codex sessions (`codex --profile …` and the desktop app): working / needs you / your turn, sub-agents, what each is doing |
| **CLD** | Claude Code sessions (CLI and the Code tab of Claude Desktop), progress from the todo list |
| **CMD** | A remote shell: type on the Flipper, it runs in a persistent shell on the PC, output and exit code come back |
| **RF** | RF Hunter: passive Sub-GHz scan / capture / follow and NFC-field detection, journal on the SD card; every capture is decoded on the spot (KeeLoq, Princeton/EV1527, CAME, Nice, Starline, weather sensors...) and Follow is a Geiger counter |

- **Blackout**: OK on the SYS tab (or a lost link, if you turn that on) minimises everything, mutes the PC and covers every monitor with a DedSec lock screen; the PIN or the Flipper opens it again.
- **Stays awake while the key is near**: as long as the Flipper is connected, the PC will not sleep or auto-lock; walk away and it drops back to its usual schedule.
- **Vibrates** when a session needs you (question / approval, or the agent finished its turn) and when the console replies.
- **Four font sizes** (Micro, Small, Normal, Large) for every tab; Cyrillic in session names, details and console output.
- **Vertical mode** for holding the Flipper upright.
- **Automatic updates**: the companion follows the GitHub releases, installs new Flipper app versions over BLE and replaces itself.
- **Settings** on the Flipper: vibration, LED, screen wake, indicators, font size, orientation, tab order, RF options.
- Companion: a DedSec tray panel, no settings to manage — it starts with Windows, keeps its Claude Code hooks on and updates itself and the Flipper app automatically; the RF analyzer, which can also put a PC's RF records on the Flipper to take them to another PC.

![RF Hunter tab](docs/uplink_rf.png)

![Blackout and the Geiger counter](docs/uplink_blackout.png)

![Vertical mode](docs/uplink_vertical.png)

![Tray panel](docs/companion_tray.png)

Full documentation: **[uplink/README.md](uplink/README.md)**.

### Install

1. Download from [Releases](https://github.com/liullinil/flipper-dedsec/releases/latest):
   - `dedsec_uplink.fap` → copy to `SD/apps/Bluetooth/` on the Flipper (qFlipper, the mobile app or the SD card).
     Later versions arrive over the air.
   - `DedSecUplink.exe` → run it on Windows (no Python needed). It sits in the tray and finds the Flipper by itself.
2. On the Flipper: **Apps → Bluetooth → DedSec Uplink**.

## Desktop animations

Original pixel art *inspired by* the games (not copied assets): WATCH_DOGS wordmark, Blume/ctOS boot, DEDSEC
decrypt, hooded skull, Legion W, brush-ring W, spray WD2, LED operator mask, ctOS breach terminal.
Details, previews and how they rotate: **[assets/README.md](assets/README.md)**.

## Repository

| Path | Contents |
|---|---|
| [`apps/dedsec_uplink`](apps/dedsec_uplink) | The Flipper app (C, built with `ufbt`), including the RF Hunter engine |
| [`uplink`](uplink) | The Windows companion (Python; also built as a single `.exe`), including the RF analyzer |
| [`assets`](assets) | Animation sources, built `.bm` frames, previews |
| [`tools`](tools) | Build scripts, Flipper USB helpers, the [screen renderer](tools/uplink_render) |
| [`docs`](docs) | Images, the RF Hunter specification and protocol |

## Build from source

```bash
cd apps/dedsec_uplink && ufbt                     # -> dist/dedsec_uplink.fap
python tools/build_anims.py                       # -> assets/dolphin/*
python -m pip install -r uplink/requirements.txt
pythonw uplink/dedsec_uplink.pyw                  # or build the .exe, see uplink/README.md
```

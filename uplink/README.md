# DedSec Uplink

The paired Flipper app and Windows companion show PC load, Codex and Claude Code sessions,
and a pocket terminal. From the tray you can edit scripts, try the pairing demo and install firmware.

![Screens](../docs/uplink_screens.png)

*SYS · Codex sessions · session details · CMD · approval alert · update offer
(rendered from the app's drawing code with [`tools/uplink_render`](../tools/uplink_render))*

| Part | Where | Does |
|---|---|---|
| Flipper app | [`apps/dedsec_uplink`](../apps/dedsec_uplink) → `SD/apps/Bluetooth/dedsec_uplink.fap` | Own BLE service, the screens, vibration, keyboard for commands, self-update |
| Companion | `uplink/` (Python) or `DedSecUplink.exe` | Tray panel; collects load and agent state, runs commands, keeps itself and the Flipper app up to date |

The 1.7 release targets the DedSec Flipper Zero firmware and Windows 10/11 with Bluetooth LE.

## Connect the session monitor

Open **Apps → Bluetooth → DedSec Uplink** on the Flipper. In Windows Bluetooth settings,
choose **Add device → Bluetooth → DedSec <name>** and enter the PIN shown on the Flipper.
Launch `DedSecUplink.exe` and open **CDX** or **CLD** on the Flipper. The companion
reconnects to the PIN-paired Uplink device when it is nearby. If two paired Uplink devices
are advertising, close the app on the other Flipper.

When upgrading from 1.5.x, install the new firmware using the firmware OTA steps below
or copy the new FAP to the SD card first. The older FAP advertises an unpaired profile.

## Tabs

- **SYS** — CPU, RAM, network, disk. *Bars* mode autoscales network and disk to a rolling maximum
  (there is no fixed ceiling); *Text* mode shows exact up/down and read/write rates. CPU history graph.
  OK here is **Blackout**: the PC's own DedSec lock screen (see below).
- **CDX** — Codex sessions (`codex --profile router` in a terminal and the Codex desktop app). Sub-agents
  appear as `- name nickname` rows under their root; the root shows `done/total` sub-agents.
- **CLD** — Claude Code sessions (CLI and the Code tab of Claude Desktop); progress from the todo list.
- **CMD** — remote shell. Type a command on the Flipper, it runs on the PC, the output and `[exit N]` come back.
  On Windows the companion uses a ConPTY pseudo-terminal, so interactive programs such as `codex`
  can start. While a command is running, press OK again to send another line to its stdin.

Status icons: spinner = working · blinking `!` = needs your answer or approval · `>_` = your turn.
Idle sessions are left out of the lists. A finished session (`>_`) stays until you open its details
and close them again; it comes back when it needs you next time.
Session names, details and console output support **Cyrillic** in every font size.

The header shows the tabs (a blinking `!` marks a tab that needs you), three signal bars for the link
(one bar = the PC has gone quiet for a few seconds) and `SET` for the settings.

## Controls

| Key | Action |
|---|---|
| ◀ ▶ | switch tabs; ▶ on the last tab opens the settings |
| ▲ ▼ | select a session · scroll the details · scroll the console |
| OK | open / close session details; on CMD: type a command, or input for the running one; on SYS: Blackout the PC (OK again to confirm, or restore it) |
| OK (hold) | settings |
| Back | back / exit; on CMD while a command runs: cancel it (Ctrl+C) |

When a session starts waiting for you the Flipper vibrates, blinks the LED and shows
`!! APPROVAL NEEDED !!` (a question or approval) or `>> YOUR TURN <<` (the agent finished its turn).
OK on the banner opens that session.

## Blackout

![Blackout](../docs/uplink_blackout.png)

OK on the SYS tab asks `BLACKOUT THE PC?`; OK again and the companion minimises every window, mutes the
sound and covers every monitor with a DedSec lock screen. One of eight scenes is picked at random, each
with its own accent palette, so it never looks the same twice: a glitching wordmark, code rain, the
profiler reticle, a scanned skyline, circuit traces, a radar sweep, an animated equalizer or the ctOS
node map (no skulls). On top: the clock, a ticker of taglines, a **PIN** field and a **POWER OFF** button
(click it twice). The PIN unlocks it; so does OK on the Flipper's SYS tab, which shows `>> BLACKOUT <<` —
the Flipper is the key. On unlock the windows come back where they were and the sound is unmuted (if it
was on).

**Coming back unlocks.** When you return and the Flipper reconnects after you were away, the screen
lifts by itself — no PIN needed, the key is in your pocket. A blackout you made at the desk, with the
Flipper right next to the PC, stays until OK on the Flipper or the PIN, so a brief Bluetooth hiccup can
never open it.

The curtain itself does not fight the operating system: it never calls any power API and never blocks
Windows' own lock or sleep. Only Alt+Tab and Alt+F4 are swallowed so a stray key cannot tear it down;
the Windows key, Win+L and Ctrl+Alt+Del all pass through. This is a privacy curtain, not a Windows
credential provider. (While the Flipper is still connected the PC is held awake — see *Stays awake
while the key is connected* below — so a blackout you make at the desk stays lit; walk away and the
link drops, and the machine sleeps and locks as usual.)

## Stays awake while the key is connected

While the Flipper — the key — is connected over Bluetooth, the PC will not go to sleep, turn its
display off, or slide to the lock screen on its own. You are sitting at the desk with the key in
reach, so the machine stays awake under you. The moment the key goes away (you walk off, close the
Uplink app, or pause the uplink) the hold is released and the PC sleeps and auto-locks on its usual
schedule again — which is also what lets *Auto Blackout* and Windows' own lock take over.

It is a transient request (`SetThreadExecutionState`), not a settings change: nothing is written to
your power plan or registry, and the hold is dropped the instant the link drops or the companion
quits — there is nothing left pinned awake if it ever crashes. On by default; set `"keep_awake": false`
in `config.json` to let the PC sleep and lock as usual even with the Flipper linked.

**Auto Blackout** (tray panel, off by default): the PC blacks out by itself when the Flipper's link is
lost for 45 s, which is what happens when you walk away with the Flipper in your pocket, and lifts again
when you come back and it reconnects. It arms ten minutes after the companion starts (the panel shows
`ARMS IN n MIN`), so after a reboot there is time to turn it off; closing the Uplink app on the Flipper
on purpose, or pausing the uplink, never triggers it. The first use asks for a PIN (4-12 digits, `SET BLACKOUT PIN` in the panel changes it later); it is
stored as a salted PBKDF2 hash in `config.json`. `BLACKOUT NOW` in the panel locks straight away.

## Vertical mode and font sizes

*Settings → Orientation → Vertical* turns the main screens by 90° for holding the Flipper upright:
sessions get two lines each (name, then progress and what the agent is doing), details and console
output wrap to the narrow screen. The on-screen keyboard and the settings list stay horizontal.

![Vertical screens](../docs/uplink_vertical.png)

*Settings → Font size* sets the text of every tab, smallest to largest: **Micro** (4×6, 7 sessions per
screen), **Small** (5×7, 6), **Normal** (6×12, 5) and **Large** (7×13, 4), all with Cyrillic. SYS
meters, session lists and details, the console and the alerts follow it and rearrange
themselves: Large puts the SYS meters in two columns, drops the key
hints when the screen runs out. Only the tab bar keeps its size.

![Font sizes](../docs/uplink_fonts.png)

## Settings (hold OK)

Saved to `SD/apps_data/dedsec_uplink/.uplink.settings`.

| Setting | Values |
|---|---|
| Vibration | on / off (works even in Unleashed stealth mode) |
| Vibrate on cmd reply | on / off |
| LED alerts | on / off |
| Wake screen on alert | on / off |
| Indicators | Bars / Text |
| Font size | Micro / Small / Normal / Large — for everything below the tab bar |
| Orientation | Horizontal / Vertical (main screens) |
| Tab 1…4 | SYS / CDX / CLD / CMD / Off — order and visibility of the tabs |
| Version | shows the installed version; OK installs a pending update |

## Pocket cmd.exe

On the CMD tab press OK, type a command on the on-screen keyboard and choose **save**. It runs in one
persistent `cmd.exe` on the PC, so `cd` and environment changes stick between commands. Output streams back
line by line; at the end you get `[exit N]` with the real exit code and a short vibration. Back cancels a
running command: Ctrl+C first, and after 2 seconds the command and everything it started are closed.

- The Flipper keyboard capitalizes the first letter (`Ver`, `Dir`). Windows commands are case-insensitive.
- Up to 400 output lines per command; ordinary commands running over 2 minutes are stopped.
  Interactive programs (Python, Codex, a `set /p` question) stay until you answer with OK or press Back.
- The shell runs in a pseudo-terminal (ConPTY) in UTF-8 (`chcp 65001`), so Cyrillic names come through.
- cmd by default; `"shell": "powershell"` in `%LOCALAPPDATA%\DedSecUplink\config.json` switches it.
- Programs launched with `start` from this shell close when it stops or the companion quits.

The connection requires an authenticated Windows Bluetooth bond. Remote commands are disabled
on new installations. To enable CMD on your own paired PC, set `"cmd_enabled": true` in
`%LOCALAPPDATA%\DedSecUplink\config.json` and restart the companion.

## Over-the-air updates

### Install the full firmware

1. Exit the Flipper app to the device's home screen. Turn on Bluetooth under **Settings → Bluetooth**.
   In Windows Bluetooth settings pair **Flipper <name>** using the PIN on the Flipper. This stock
   profile and the **DedSec <name>** app profile each have their own pairing.
2. In the Uplink tray open **Firmware OTA…**. Select your paired Flipper by name and address.
   The default source is the latest DedSec F7 package on GitHub. **Choose .tgz…** selects a
   local update package for an offline install.
3. Choose **Install and reboot Flipper**. Uplink checks the release's SHA-256, uploads the
   files to your microSD card and verifies each stored file with the Flipper's MD5 RPC.
   If the transfer is interrupted, select the same package again. Verified files are reused.
4. The Flipper's stock updater checks the manifest and loader. Watch the Flipper screen
   through the reboot and resource installation, then open **DedSec Uplink** again.

### Update the FAP and companion

The companion checks the latest [GitHub release](https://github.com/liullinil/flipper-dedsec/releases)
every 30 minutes. When the connected Flipper runs an older app it installs the new one by itself:

1. it downloads `dedsec_uplink.fap` from the release and checks its GitHub SHA-256;
2. it streams the file over BLE in base64 chunks with an acknowledgement window (lost chunks are re-sent;
   apps older than 1.2.0 get one chunk at a time, every BLE write stays within the Flipper's 243-byte buffer);
3. the app writes it next to itself, checks size and CRC-32, replaces its own `.fap` and restarts.

The Flipper shows `UPDATING` with the progress; Back cancels (the companion tries again 10 minutes later).
The first version with OTA support (v1.1.0) has to be installed once by hand.

## Companion

### Run

- **No Python:** download `DedSecUplink.exe` from the release and run it.
- **From source:** `python -m pip install -r requirements.txt`, then `pythonw dedsec_uplink.pyw`.
  `bleak` is pinned to 0.22.3 because 1.x does not import on Python 3.9.0.

A hooded-skull icon appears in the tray (Windows may hide it under the `^` arrow next to the clock).
The ring shows the link: green connected, yellow searching, grey paused, red error.

Click the icon to see the connection, session counts, versions and update progress. The panel opens
the script library, Bluetooth pairing demo, firmware updater and Blackout controls.

- **Start with Windows** and the **Claude Code hooks** are switched on at every start (if something turned
  them off, they come back).
- **Updates are automatic.** Every 30 minutes the companion checks the latest release. `DedSecUplink.exe`
  downloads its new version, swaps itself and restarts; a Flipper app older than the release gets the new
  `.fap` over Bluetooth while it is connected (a failed attempt is retried after 10 minutes).
- The optional remote shell uses `cmd`. Enable it with `"cmd_enabled": true` in
  `%LOCALAPPDATA%\DedSecUplink\config.json`. The same file keeps the Blackout
  settings (`blackout_auto`, the hashed `blackout_pin`) and the keep-awake toggle (`keep_awake`, on by
  default — the PC stays awake and unlocked while the Flipper is connected).

Command line (`.exe` or `.pyw`): `--console` (log to the console), `--dump` (print one data frame, no BLE),
`--install-autostart` / `--uninstall-autostart`, `--install-claude-hooks` / `--remove-claude-hooks`.
Log: `%LOCALAPPDATA%\DedSecUplink\uplink.log`; each self-update notes its steps in `update.log` next to it.
Only one copy runs at a time.

### Build the .exe

Run in PowerShell inside `uplink/` with Python 3.11 on Windows and MSVC installed.
The result is `dist/DedSecUplink.exe` at the repository root.

```powershell
.\hook\build.bat
python -m pip install -r requirements.txt pyinstaller==6.22.3
python -m PyInstaller --noconfirm --onefile --windowed --name DedSecUplink --distpath ../dist --workpath ../build/uplink-exe --specpath . --collect-submodules bleak --collect-submodules bleak_winrt --collect-all winpty --hidden-import pystray._win32 --add-data "uplink/demos;uplink/demos" --add-binary "hook/uplink_hook.exe;." dedsec_uplink.pyw
```

### Where session state comes from

Nothing in Codex or Claude is changed; the companion only reads their logs.

**Codex** — `~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl` and names from `~/.codex/session_index.jsonl`:
`task_started` → working; `task_complete` → your turn (for 20 min), then idle; `request_user_input_async` →
a question waits for you; `*approval_request*` events → approval needed; reasoning summaries, commands and file
edits → "what it is doing"; sub-agents from `session_meta.source.subagent`.

**Claude Code** — `~/.claude/projects/*/*.jsonl`: a user prompt → working; `stop_hook_summary` / `end_turn` →
your turn; a pending `AskUserQuestion` / `ExitPlanMode` → waits for you; the session title, todo progress and
current step come from the transcript.

### Claude Code hooks (precise state)

Without hooks, permission prompts are guessed from the transcript. With hooks, Claude Code itself reports the
transitions. The companion installs them at every start; by hand: `--install-claude-hooks`, or:

```bash
python install_claude_hooks.py            # add
python install_claude_hooks.py --remove   # remove
```

This adds `Notification`, `Stop`, `SubagentStop` and `UserPromptSubmit` hooks to `~/.claude/settings.json`
(merged with your own hooks, a `settings.json.bak-*` backup is kept). Each hook appends one line to
`%LOCALAPPDATA%\DedSecUplink\claude_events.jsonl`. The hook is a tiny native program
(`hook/uplink_hook.c`, copied to `%LOCALAPPDATA%\DedSecUplink\uplink_hook.exe`) that takes about 20 ms, so
Claude does not wait for it; without it the Python script is used. Restart Claude Code sessions (or run
`/hooks`) after the first install.

## Protocol

Service `de5ec000-1d00-4a1e-8b5e-0f11e7ca1000`, advertised as 16-bit UUID `0xDED5`, name `DedSec <flipper name>`.
Text lines, `|`-separated, UTF-8.

PC → Flipper (write, `de5ec001-…`):

```
H|host                                   hello
S|cpu|ram|disk|rd|wr|up|dn|used|total    load, rates in KB/s
L|X|count                                list size (X = Codex, C = Claude)
I|X|idx|key|state|done|total|age|attn|name|detail
O|seq|text   X|seq|code   W|cwd           command output / exit code / shell directory
N|tag|size                               a newer release exists
UB|tag|size|crc32   UD|offset|base64   UE|tag     update transfer
BO|active|auto                           Blackout: the lock screen is up (1/0); auto 0 off, 1 arming, 2 armed
B                                        the PC is going away
```

Flipper → PC (notify, `de5ec002-…`):

```
C|seq|command   T|seq|text   K|seq       run / send stdin text / cancel a command
V|version                                app version (on connect and every 30 s)
U|tag   UA|written                       request an update / acknowledge bytes written
BO|1   BO|0                              Blackout the PC / restore it (SYS tab)
BB                                       the app is closing on purpose (never an auto Blackout)
```

`state`: `W` working, `A` needs an answer or approval, `I` your turn, `S` idle.
`attn` grows every time a session starts waiting for you; the Flipper vibrates when it grows.

## Build the Flipper app

```bash
cd apps/dedsec_uplink
ufbt            # -> dist/dedsec_uplink.fap
ufbt launch     # install over USB and start
```

Notes for Unleashed 093c: the firmware only reports "connected" after pairing, so the link counts as alive
while data flows (8 s timeout). The default Bluetooth profile (for the phone) is restored when the app exits.

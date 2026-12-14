# PicoCalc as an sclang terminal for BrickCollider

Date: 2026-12-14
Status: **ready to pick up.** Daniel agreed the direction on 2026-12-14. Nothing
is built yet. Start with Phase 0.
Related: [portable-performance-ecosystem.md](../overview/portable-performance-ecosystem.md),
[related-repos.md](../related-repos.md)

## Goal

A battery-powered, portable livecoding pair:

- the **TrimUI Brick** running BrickCollider makes the sound, and
- the **ClockworkPi PicoCalc** is the terminal: a full keyboard and a bigger
  screen where Daniel types SuperCollider code.

The PicoCalc does **not** run `sclang`. Its Raspberry Pi Pico is far too small.
It only sends what is typed and shows what comes back. `sclang` runs on the Brick
in the final setup, and on the appliance during development.

```text
Final (portable)                        Development (on the appliance)

PicoCalc ──link──▶ Brick                PicoCalc ──USB──▶ appliance (lab)
 keyboard,          sclang REPL           keyboard,       bridge + sclang REPL
 screen             scsynth (JACK)        screen               │ OSC (UDP 57110)
                                                               ▼
                                                       Brick: scsynth (JACK)
```

During development the appliance is the hub. The PicoCalc plugs into it over
USB. `sclang` runs on the appliance and drives the Brick's `scsynth` over the
network. That proves the terminal and the editing flow before anything has to
fit on the Brick. In the end the PicoCalc connects straight to the Brick, and
the appliance is no longer needed.

## Facts this design relies on (checked 2026-12-14)

- BrickCollider bundles a **headless `sclang` 3.11.2** that compiles `.scd`
  patches on the Brick in 3–6 s while audio keeps playing (BrickCollider
  README). It is used as a compiler on demand, **not as an interactive REPL**.
  So a REPL on the Brick needs `sclang` running permanently alongside
  `scsynth`. Its CPU and memory cost on the Brick has not been measured.
  - The ecosystem document says "BrickCollider currently lacks `sclang`". That
    predates or overlooks the bundled compiler. Treat it as: no interactive
    `sclang` yet.
- `scsynth` on the Brick takes OSC on UDP 57110. BrickCollider's UI already
  controls it that way.
- The Brick has **one USB-C port**. It already works as a USB host for the
  OpenDeck knob controller (ALSA MIDI). Plugging anything in drops adb over USB,
  so development uses adb over WiFi.
- An earlier PicoCalc port,
  [reverbrick/orca-picocalc](https://github.com/reverbrick/orca-picocalc), was a
  failed attempt (Daniel, 2026-12-14). Don't base the terminal firmware on it.
  Start from the Pico SDK and ClockworkPi's own PicoCalc examples instead.

## Phases

Each phase ends in something Daniel can try. Stop and report at the end of each
phase.

### Phase 0: verify the unknowns (no building)

1. Which Pico board is in this PicoCalc (Pico, Pico W, Pico 2, Pico 2 W)? Does
   it have WiFi?
2. Can the Pico's own USB port be reached on the PicoCalc, so it shows up as a
   USB CDC serial device to the host? Or is only a charging port exposed?
3. Does the Brick's stock kernel have `cdc_acm` (for `/dev/ttyACM*`)? Check with
   `adb shell` while the PicoCalc is plugged in, or check the kernel config.
4. Measure `sclang` running idle and evaluating code next to `scsynth` on the
   Brick: CPU at the current buffer setting, RAM, and any xruns.
5. Record the answers here, under "Findings".

### Phase 1: PicoCalc terminal (MMBasic program, done)

Decided after Phase 0: no new firmware. The terminal is an MMBasic program
(`picoterm.bas`) on the stock PicoMite firmware. The link is the mainboard
USB-C (CH340 to UART0), which is also MMBasic's console, so all traffic is
framed (see the terminal repo's `PROTOCOL.md`).

- A line editor with history, and a block mode for multi-line code (F1). Send
  with Enter in line mode or F2 in any mode. Ctrl+Enter isn't possible: the
  keyboard sends it as a plain Enter.
- Output pane with 200 lines of scrollback and error highlighting.
- F3 stops all sound (`CmdPeriod.run;`), F4 boots the server (`s.boot;`), F5
  clears the output.
- Done when: typing on the PicoCalc, plugged into any Linux machine, reaches the
  host and text sent back shows on the PicoCalc. The host test tool
  `host/picoterm_host.py` stands in for a serial terminal, because the frames
  use control bytes.

### Phase 2: development bridge on the appliance

- A small service on the Debian host (`lab`). It reads the PicoCalc's serial
  port, feeds `sclang`'s interpreter, and sends `sclang`'s output back.
- `sclang` targets the Brick's `scsynth` remotely:
  `Server.remote(\brick, NetAddr("<brick-ip>", 57110))`.
- This is development tooling only. It is not part of the production appliance
  runtime, so the boundary in [architecture.md](../overview/architecture.md)
  stays untouched. Run it on Debian, not in the Buildroot image.
- Done when: code typed on the PicoCalc plays on the Brick through the
  appliance.

### Phase 3: move `sclang` to the Brick

- Run `sclang` as a persistent REPL service on the Brick, next to `scsynth`.
  Base it on Phase 0's measurements, and only if they show it fits.
- Choose the link from Phase 0's findings:
  - **USB serial:** the PicoCalc is a CDC device on the Brick's port. A small
    unpowered hub would be needed to keep the knob controller plugged in too.
    Check the Brick can power both.
  - **WiFi:** if the PicoCalc's Pico has WiFi, it can talk to the Brick over
    TCP/UDP. This leaves the USB port free for the knob controller.
- The code for this phase lives in the BrickCollider repo, not here.
- Done when: the PicoCalc and the Brick work together on batteries, with no
  other computer.

## Where the work lives

| Part | Repository |
|---|---|
| This plan, findings, appliance-side bridge | `PlayableElectronics/sc-adat-appliance` (this repo) |
| Brick-side `sclang` REPL service | [reverbrick/brickcollider](https://github.com/reverbrick/brickcollider) |
| PicoCalc terminal (MMBasic program and host protocol tool) | `~/projects/picocalc-sclang-terminal` on the Debian host, a local git repo. Ask Daniel before creating `reverbrick/picocalc-sclang-terminal` on GitHub. |

## For Claude picking this up

1. Read this file, [status.md](../status.md) and the ecosystem document.
2. Clone BrickCollider next to this repo if it is missing.
3. Do Phase 0. Most of it needs Daniel to plug hardware in or look at the
   PicoCalc. Ask him for what you can't check yourself.
4. Update "Findings" below and `docs/status.md`, and tick the item on Daniel's
   "Project to-do" sheet if you can reach it.
5. Don't start a later phase until Daniel has seen the findings of the one
   before it.

## Findings

### Phase 0, first pass (2026-12-14, from the Debian host, no Brick connected)

- **A Pico is plugged into the Debian host and shows up as USB CDC serial.**
  It is `/dev/ttyACM0` at USB 2-1.2, full speed, `2e8a:000a`, "Raspberry Pi
  Pico", serial `E66480454F51C72C`. That is the Pico SDK's `stdio_usb` device.
  **Still open: is this the PicoCalc, and what firmware is it running?** If it
  is the PicoCalc, item 2 is answered: yes, the Pico's own USB reaches the host.
- **Item 1 (board):** still open. USB can't tell a Pico (RP2040) from a Pico 2
  (RP2350) or tell whether it has WiFi. Someone needs to look at the board: the
  chip marking says RP2040 or RP2350, and a W board has a metal shield and an
  antenna at the end opposite the USB port.
- **The plan's adb-over-WiFi assumption is wrong for this Brick.** BrickCollider
  `docs/phase4/README.md` says `adb tcpip` stops adbd on this firmware. The
  same doc says the knob controller and adb over USB worked **at the same time**,
  so a hub (or a pass-through on the controller) already shares the port. Use
  adb over USB through that setup for items 3 and 4.
- **Item 3 (cdc_acm):** not checked. The Brick kernel is 4.9.191 and exposes
  `/proc/config.gz` (BrickCollider `docs/phase1-hardware.md`), so check with
  `adb shell "zcat /proc/config.gz | grep -E 'USB_ACM|USB_SERIAL'"`.
- **Item 4 (persistent sclang):** not measured. Known budget: jackd uses about
  126 MB RSS and scsynth about 122 MB, leaving about 637 MB available
  (BrickCollider `docs/phase2-3-audio.md`). BrickCollider earlier dropped an
  "sclang on the Brick" experiment in favour of OSC from a Mac. No numbers from
  that experiment are recorded.
- **Debian host gaps:** `adb` is not installed, there is no serial terminal
  (picocom, minicom or screen), and the user `reverbrick` is not in the
  `dialout` group, so it can't open `/dev/ttyACM0`. All three are host
  diagnostics that AGENTS.md allows.

### Phase 0, second pass (2026-12-14, PicoCalc at the Debian host)

- **The calc runs PicoMite MMBasic V6.00.02 RC23, RP2040 Edition**, with
  `OPTION PLATFORM PicoCalc` and `OPTION CPUSPEED 200000`. Free flash space
  692224 bytes. Read from the calc's screen (`OPTION LIST`) and over serial
  (`? MM.DEVICE$` = `PicoMite`, `? MM.VER` = `6.0002`).
- **Item 1 (board):** RP2040. The firmware is PicoMite, not WebMite, so there is
  **no WiFi path** even if the board is a Pico W. The WiFi link option in
  Phase 3 is out unless the firmware changes.
- **Item 2 (USB):** both USB ports reach the host, but they do different jobs.
  - The **Pico's micro-USB** is `/dev/ttyACM0` (`2e8a:000a`). MMBasic ignores it
    because of `OPTION SERIAL CONSOLE COM1,GP0,GP1`.
  - The **mainboard USB-C** carries data through a **CH340** (`1a86:7523`,
    `/dev/ttyUSB0`) to the Pico's UART on GP0/GP1. MMBasic's console answers
    there at 115200 baud. The first cable tried was charge-only; a data cable
    is needed.
- **MMBasic is probably enough; no firmware replacement for now.** The
  terminal can be an MMBasic program: read the I2C keyboard, draw on the LCD,
  and talk to the host over COM1 (GP0/GP1 → CH340 → USB-C). That needs
  `OPTION SERIAL CONSOLE DISABLE` so the program can `OPEN "COM1:115200"` as a
  data port, which keeps sclang traffic apart from keyboard input. Not tried
  yet: it changes the calc's options, so ask Daniel first. Undo with
  `OPTION SERIAL CONSOLE COM1,GP0,GP1`.
- **Item 3 now has to check `ch341` as well as `cdc_acm`.** If the Brick is
  cabled to the USB-C, it needs `CONFIG_USB_SERIAL_CH341`:
  `adb shell "zcat /proc/config.gz | grep -E 'USB_ACM|USB_SERIAL'"`.
- **Debian host gaps closed:** `reverbrick` is in `dialout` and `adb` is
  installed.

### Phase 0, third pass (2026-12-14, Brick on USB via adb, BrickCollider running)

- **Item 3 (USB serial on the Brick):** kernel 4.9.191 has
  `CONFIG_USB_SERIAL_CH341=y` (also CP210X, FTDI, PL2303) but
  **`CONFIG_USB_ACM` is not set**. The Pico's micro-USB (CDC ACM) would not work
  on the Brick. The PicoCalc's mainboard USB-C (CH340) is the way in, and it
  needs no kernel changes. Not yet tried: the PicoCalc plugged into the Brick
  itself, which also needs the Brick's port in host mode.
- **sclang is already on the Brick:** BrickCollider bundles a headless sclang
  3.11.2 at `/mnt/SDCARD/BrickCollider/bin/sclang` for compiling patches.
- **Item 4 (persistent sclang next to scsynth), measured** with BrickCollider
  running from Tools at 128×3 at 48 kHz (8 ms), playing `bc_perf` (637 UGens,
  scsynth about 19.5% average DSP load):
  - sclang ran as a REPL: `tail -f <file> | sclang -u 57130`, started with
    `start-stop-daemon -b`. Code ending in ESC (`\033`) is evaluated. Single-
    and multi-line blocks work, and errors come back as sclang's normal error
    text.
  - Startup to the welcome banner took about **3 s**. **RSS 38.5 MB**, the
    same idle and under load.
  - Idle: sclang about 0% CPU, **0 xruns** in 15 s.
  - A silent pattern (10 notes/s from a Routine on `SystemClock`, sent with
    `NetAddr` straight to scsynth on 57110): scsynth went from about 19.5% to
    25% average DSP load. **0 xruns** in 30 s and again in 15 s.
  - A heavy language-side job (2,000,000 `sqrt.sin` in a forked function) took
    0.95 s of one core. **0 xruns**.
  - Baseline without sclang: 0 xruns in 30 s.
  - All test state was removed afterwards (`/d_free`, sclang stopped, temp
    files deleted).
- **Conclusion:** sclang fits on the Brick next to the running instrument,
  with room to spare. Phase 3's "only if it fits" condition is met for this
  load. Not tested: long sessions, garbage-collection pauses, or a busy sclang
  scheduling many timed events on `TempoClock` while the UI redraws.
- **Phase 0 is done.** Proposed link for later phases: PicoCalc running an
  MMBasic terminal program → mainboard USB-C (CH340) → Brick `/dev/ttyUSB0`
  → a small bridge → sclang. The Phase 2 Debian bridge can use the same cable
  (the host sees `/dev/ttyUSB0` too).

### Phase 1 (2026-12-14)

- `OPTION SERIAL CONSOLE DISABLE` is accepted on this PicoCalc build but
  ignored, even after `CPU RESTART`: `OPTION PLATFORM PicoCalc` keeps the
  console on COM1 (GP0/GP1). The Pico's micro-USB never carries the console. So
  the USB-C is both the console and the data link. Frames (RS…US) and host
  rules keep host text out of the MMBasic prompt.
- Measured on the calc: `OPTION CONSOLE SERIAL` and `SCREEN` work inside a
  program. Bytes from the host reach `INKEY$` unchanged. One 40-column text row
  takes about 10 ms, clearing the screen 117 ms, and a `BLIT` scroll 716 ms
  (too slow, so the program repaints only changed rows instead).
- Key codes: Enter 13, Backspace 8, Tab 9, Esc 27, arrows 128–131, F1–F4
  145–148. Ctrl+Enter is 13.
- Working with the echo host: single lines and blocks reach the host, replies
  show on the calc, history works, and Ctrl+C quits back to the prompt cleanly.

### Phase 2 (2026-12-14)

- **Changed from the plan:** sclang runs **on the Brick**, not on `lab`. `lab`
  has no SuperCollider, and the Brick's scsynth listens only on 127.0.0.1
  (opening it to WiFi needs `bc start --net`: unauthenticated OSC). The bridge
  runs on `lab` (`picoterm_host.py --brick`) and drives BrickCollider's bundled
  sclang 3.11.2 over adb, so Phase 3 only has to move the bridge.
- The Brick's adb has no shell protocol v2 (`-T` fails) and the Brick has no
  `stty`, so `adb shell` stdin is a cooked, echoing pty. Instead sclang runs as
  a `start-stop-daemon` daemon reading `tail -f /tmp/picoterm/in`. Each block
  is appended base64-encoded with one `adb shell` call, and the log is tailed
  back. Code ends with 0x0C (evaluate and print `-> result`). ESC evaluates
  silently.
- `s = Server.remote(\brick, 127.0.0.1:57110)` with `initialNodeID 100000` and
  `maxLogins 2` (BrickCollider runs scsynth with `-l 2`). sclang logs in as
  client 1, so it gets its own default group (67108865) at the head of the root
  group. Its synths run before `bc_master` (root tail), so they pass through
  BrickCollider's limiter and LEVEL. BrickCollider's patch stays in group 1.
- **Stop-all was dangerous and is now fixed.** Stock `CmdPeriod` calls
  `Server.freeAll` on local servers, and 127.0.0.1 counts as local: F3 would
  have freed BrickCollider's patch, `bc_master` and the recorder. The bridge
  sets `CmdPeriod.freeServers = false` and adds a stop-all action that empties
  only sclang's own default group. Checked with node-tree dumps: after F3 only
  the calc's synth is gone, and `1 group → 3000 bc_drone` and `2800 bc_master`
  remain. A freshly started sclang also empties its group first, because it
  reuses node IDs from 100000.
- "ready" is posted only after the login, so scsynth's login-after-crash notice
  stays in the bridge log.
- **Phase 2 done (2026-12-14):** Daniel typed
  `x = {SinOsc.ar(440, 0, 0.1) ! 2}.play` on the PicoCalc and it played on the
  Brick next to BrickCollider's patch. F3 stopped only that synth.
- Checked end to end from the calc: `1+1` → `-> 2`, `s.serverRunning` →
  `-> true`, `s.clientID` → `-> 1`, and syntax errors come back with sclang's
  full error text.
- **Uploading the calc program:** `--upload` sends Ctrl+C, `AUTOSAVE`, lines
  30 ms apart, Ctrl+Z, then `LIST ALL` and compares the result with the file
  (ignoring case and whitespace) before `RUN`. The check caught two real
  failures: keys typed during an upload ended up inside the program, and 10 ms
  pacing dropped lines.
- **Uploading with the calc on the Brick (Phase 3):** the Brick's sclang has
  a working `SerialPort` class, so the same procedure can run there as a
  one-shot sclang script after `adb push`. No new binaries.

### Phase 3 (2026-12-14, PicoCalc plugged into the Brick)

- **Hardware:** the Brick has two USB ports. The PicoCalc's USB-C goes in one
  (CH340 → `ch341-uart converter now attached to ttyUSB0`), and adb stays on
  the other. No hub needed.
- **The bridge runs inside sclang** (`brick/picoterm.scd` in the terminal
  repo), with no new binaries. It uses sclang's `SerialPort` (verified on the
  Brick: it reads picoterm's heartbeats). Blocks are evaluated with
  `interpretPrintCmdLine` on AppClock, so a user error can't stop the bridge.
  Output is forwarded by following sclang's own log file.
- **Stop-all stopped the bridge (fixed).** A permanent `TempoClock` isn't
  enough: `TempoClock.cmdPeriod` empties the queue of every TempoClock, and
  `permanent` only keeps the clock object alive. After the first F3 the
  calc's code stopped arriving. The bridge now restarts its routine from a
  CmdPeriod hook scheduled on SystemClock (`CmdPeriod.run` clears SystemClock
  before running hooks). Checked: the loop counter keeps running after
  `CmdPeriod.run`, and Daniel played sine, F3, sine again, then a `Pbind`
  and F3, all from the calc.
  `brick/picoterm.sh` starts it as a `start-stop-daemon` daemon from
  `/mnt/SDCARD/picoterm/`. BrickCollider's files aren't touched.
- **Uploading the calc program from the Brick works:**
  `picoterm.sh upload /mnt/SDCARD/picoterm/picoterm.bas` uploaded 392 lines,
  verified them with `LIST ALL`, ran them, and picoterm reconnected by itself.
- **Autostart (done):** BrickCollider's Tools launcher starts
  `/mnt/SDCARD/picoterm/picoterm.sh` when it exists, and stops it on quit
  (reverbrick/brickcollider PR #2, merged; CI build passed). Daniel tested it
  from Tools → BrickCollider.
- **Phase 3 done (2026-12-14).**

### After Phase 3: one-line tracks (2026-12-14)

- Typing SuperCollider on the PicoCalc is slow, so picoterm got a Tidal/Strudel-
  style grammar (`brick/mini.scd`): `d1 bd ~ sd ~`, `bass 0 3 <5 7>`,
  `tempo`, `scale`, `hush`, `stop`/`play`, `tracks`, `set`. Each line is one
  track (a `Pdef` with one-cycle quant). Any other line stays SuperCollider,
  routed by sclang's interpreter `preProcessor`, which `interpretPrintCmdLine`
  applies in 3.11.
- The mini-notation parser is the **Pmini** quark (j0py, GPL), checked to
  compile and run on the Brick's sclang 3.11.2. It isn't vendored:
  `tools/install-brick.sh` fetches a pinned, reviewed commit into
  `/mnt/SDCARD/picoterm/Extensions`, which only picoterm's sclang loads (its
  own `-l` config). Pmini is lenient: typos tend to play odd rhythms rather
  than raise errors.
- Sounds: a starter kit of synths (bd sd hh oh cp rim lt mt ht cb; bass lead
  pad pluck bell). No samples yet.
- Three tracks next to `bc_perf` at 128×3: scsynth about 25% (from 19.5%),
  0 xruns. Daniel tried it from the PicoCalc: OK.

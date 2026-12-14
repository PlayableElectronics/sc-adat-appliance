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
- Daniel already has PicoCalc firmware experience:
  [reverbrick/orca-picocalc](https://github.com/reverbrick/orca-picocalc), built
  with the Pico SDK and with USB and UART stdio enabled. Reuse its display,
  keyboard and font code.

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

### Phase 1: PicoCalc terminal firmware

- A line editor with history, and a mode for multi-line blocks. Send a block
  with one key, as SuperCollider's own editors do (for example Ctrl+Enter).
- Scrolling output pane for what `sclang` posts back, with errors highlighted.
- Keys for the common commands: stop all sound (`CmdPeriod`), boot or reboot
  the server, clear the screen.
- Transport is USB CDC serial first. Keep the protocol line-based and simple, so
  UART or WiFi can replace it later.
- Done when: typing on the PicoCalc, plugged into any Linux machine, shows up in
  a serial terminal and text sent back shows on the PicoCalc.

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
| PicoCalc terminal firmware | new repo, e.g. `reverbrick/picocalc-sclang-terminal`. Ask Daniel before creating it. |

## For Claude picking this up

1. Read this file, [status.md](../status.md) and the ecosystem document.
2. Clone BrickCollider and orca-picocalc next to this repo if they are missing.
3. Do Phase 0. Most of it needs Daniel to plug hardware in or look at the
   PicoCalc. Ask him for what you can't check yourself.
4. Update "Findings" below and `docs/status.md`, and tick the item on Daniel's
   "Project to-do" sheet if you can reach it.
5. Don't start a later phase until Daniel has seen the findings of the one
   before it.

## Findings

_None yet._

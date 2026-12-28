# AW2816 control (MIDI library, CLI, MCP server, OSC bridge)

This folder controls a Yamaha AW2816 from Debian over USB-MIDI. It is built on the measured address map,
[`../live-processor/aw2816/address-map.json`](../live-processor/aw2816/address-map.json); see
[`AUTOMATION.md`](../live-processor/aw2816/AUTOMATION.md) for how that map was measured. It uses the Python
standard library only.

The Rust crate in `live-processor/aw2816` stays as the read-only archive and backup tool. Everything here
writes to the mixer.

| File | Purpose |
|---|---|
| `awlib.py` | `RawMidi` (ALSA rawmidi), `AW` (memory read/write, keys, function calls, snapshot/restore), `Mixer` (named controls with units) |
| `awcmd.py` | one command layer for the CLI, the MCP server, `awtweak.py` and the bridge: direct when the MIDI port is free, else through the running bridge |
| `awmcp.py` | MCP server for agents, `./lab aw mcp` (stdio) |
| `awcam.py` | the AW's screen through the webcam, with everything that blinks visible |
| `awctl.py` | command line, also run as `./lab aw ...` |
| `awosc.py` | OSC bridge, `./lab aw osc` (UDP 127.0.0.1:9216 by default) |
| `fakeaw.py` | simulated AW2816 for offline tests |
| `test_awlib.py` | offline tests (`./lab aw test`) |
| `hwtest_awlib.py` | hardware test, empty test song only (`./lab aw test --hw`) |

## Setup the AW2816 needs

- MIDI cable both ways, set on the MIDI screen: Rx/Tx channel 1, PARAMETER CHANGE RX and TX on, BULK on, ECHO off.
  Program Change RX is needed for program-change scene recall; function calls don't need it.
- The device is the Midiplus MidiLink Mini, found by its card name (`awlib.find_port`: the number changes when USB gear is replugged). Override with `AW_MIDI` or `--dev`.
- Only one program can hold the MIDI port at a time. While a score's `awbridge.py` runs, the recorder commands, `extfx`,
  `overview` and `do` go through it; the older `awctl` commands need the port, so use `do` for those.

## Examples

```sh
./lab aw status                        # inputs, stereo fader, slot outs, both effects
./lab aw fader in1 -10                 # dB through the measured fader curve (0 dB = raw 101, max +6)
./lab aw fader st off
./lab aw on in2 off ; ./lab aw pan in1 -8 ; ./lab aw route in1 bus1 on
./lab aw send in1 5 -6 --on            # AUX 5 send
./lab aw fade in1 2.5 ; ./lab aw group in1 mute E
./lab aw slot 1 bus1 ; ./lab aw insrc 1 slot1 ; ./lab aw omni 3 aux3
./lab aw fx 1                          # type, decoded parameters, mix
./lab aw fx 1 load "reverb hall" ; ./lab aw fx 1 set "rev time" 2.5 ; ./lab aw fx 2 set mix 60
./lab aw types                         # all 41 effect types and their parameters
./lab aw key HOME ; ./lab aw key AUX5 F1   # press panel keys
./lab aw snapshot before.json ; ./lab aw restore before.json
```

## Recorder: transport, punch in, undo

```sh
./lab aw locate 12.5 ; ./lab aw play 30 ; ./lab aw stop      # stop also disarms
./lab aw record 9,10 12.5              # locate, arm exactly these tracks, record
./lab aw punch 12.5 16 9               # auto punch: the AW records track 9 between the two points
./lab aw punch 12.5 16 9 --mmc         # the same timed from here, with 2 s pre-roll
./lab aw punch 12.5 16 9 --rehearse    # nothing is recorded
./lab aw undotake ; ./lab aw redotake  # the last recording (./lab aw undo takes back panel moves)
```

Each command returns when the AW has confirmed it over its MIDI clock, or fails (`awlib.Transport`). Use auto punch when
the edges matter: it overwrites the song's In/Out points. The MMC punch's edges were read as up to 25 ms early.
`undotake` undoes the last recording whatever it was, so only use it right after a take that really happened.

Measured on 2026-12-23, and now used instead of fixed waits:

| Step | AW's answer | Rule |
|---|---|---|
| Locate | Song Position after ~40 ms | an arm within 30 ms of it is ignored (0.1 s is used) |
| Play, record | Start/Continue within 5 ms | `record` with no track armed does nothing, silently |
| Stop | Stop in 5 ms, then Song Position: 80 ms, 0.84 s after a take | a disarm before that position is ignored |
| Stop when stopped | none | |
| AUTO PUNCH key | jumps to the pre-roll point | REC + PLAY counts from 0.3 s later (0.4 s is used); MMC record is ignored; locate is refused while it is on; the key is ignored while the take is being written |
| Song List page | none: MMC is ignored | about 4.5 s to open from METER |
| Key press | none | 5 ms down, 5 ms up is enough (15 and 30 ms are used) |
| Memory write | none (read back) | 2 ms between messages is reliable, 0 loses bytes (5 ms is used) |

## External effects

AUX 1-4 are free for outboard effects (AUX 5 and 6 feed the internal ones):

```sh
./lab aw extfx 3 --returns 7,8         # AUX 3 -> OMNI OUT 3 -> your box -> analog jacks 7+8 -> stereo mix
./lab aw send mon3 3 -10 --on          # then open sends
```

OMNI OUT 3 and 4 carry AUX 3 and 4 by default. A return uses that input's strip, so its ADAT channel is off meanwhile.
The return's own send to the same AUX is switched off, because it would loop. The MCP tool `aw_ext_fx` with `off` puts
everything back. In a score: `awSetup({ ext: { 3: { returns: [7, 8] } } })`, then `send` and `throws` with aux 3.
Checked on the AW by readback on 2026-12-23; not yet with a real effect box connected.

## MCP server

`./lab aw mcp` gives an agent 13 tools: status, channel, effects, external effects, transport, punch, screen photo, keys
(with a photo after), save song, scene recall, snapshot/restore, panel undo and raw commands. Register it once:

```sh
claude mcp add --scope user aw2816 -- ~/projects/sc-adat-appliance/lab aw mcp
```

Each call opens the MIDI port, works and closes it, or goes through the running bridge.

The camera view keeps the darkest value of the last second, so the blinking cursor, armed buttons and scene numbers are
always visible. It uses about 60% of a CPU core, stops by itself after 5 minutes, and the MCP server stops it before a
recording.

The AW has no MIDI message for the data dial. Selecting another song in the list needs a hand on the desk.

## Levels and EQ

- Channel faders (inputs, monitors, returns) follow the camera table exactly: 0 dB = raw 101, top = +6 dB. This was
  measured with a tone through the direct out and is within 0.1 dB.
- Master faders (stereo out, AUX 1-6, bus 1-8) follow another curve: the top is 0 dB and raw 101 = -10.0 dB
  (`MASTER_DB`, measured with a tone on the stereo out, AUX 1 and bus 1). The input path itself is unity.
  Buses follow pan the way the stereo bus does: hard pan is unity and the centre is -3 dB.
- Monitor channels 1-16: faders at 41-56 (channel curve), ON at 265 (monitors 1-8) and 264 (9-16), bit per channel.
  These were found by pressing the ON keys. Paired monitors switch together.
- Dynamics: COMPANDER H/S keep their out gain in byte +7 (0 to -18 dB in 0.5 dB steps), and byte +4 is WIDTH
  (dB = raw + 1). `Mixer.dyn(..., width=, gain=)` handles both.
- `Mixer.eq(ch, band, f=Hz, q=, gain_db=, type=, filt=)` works in real units. F = 1000 * 2^((raw-72)/12) Hz,
  16 Hz-20.1 kHz. Q goes from 10 to 0.1. Gain is +-18 dB in 0.5 dB steps. The low band is PEAK/L.SHELF/HPF, the high
  band PEAK/H.SHELF/LPF. These were checked on the EQ Edit screen. Out-of-range values are refused: the AW would
  accept them and show broken knobs.
- `restore()` recalls a factory dynamics preset where a channel's dynamics type differs, because, like an
  effect's type, it can't be written directly.

## Dynamics and sidechain

`Mixer.dyn_lib(ch, preset)` recalls a dynamics library program (the type changes only this way). `Mixer.dyn(ch, ...)`
then sets key-in, stereo link and parameters in real units. All of this was checked on the Dyn. Edit screen
through the webcam.

- Key-in: `SELF POST`, `SELF PRE`, `AUX1`, `AUX2`, `LEFT POST`, `LEFT PRE`. `LEFT` means the channel to the left,
  e.g. a kick on input 1 can key a bass on input 2.
- The AW takes the AUX key **after** the AUX master, although the manual says before. With the master down,
  nothing triggers.
- Recalling a program keeps the channel's key-in. Unlinking a stereo pair resets the even channel to the
  program's values, so unlink first and then set the values.
- A recall on one input of a stereo pair loads the program into both inputs, so a pair always shares one
  dynamics type. Setting the dynamics link to OFF does not change this (checked 2026-12-21 on inputs 1-2 of the
  test song). Parameter writes stay per input. `Mixer.dyn_type(ch, 'GATE')` recalls the factory program of that
  type, and does nothing when the type is already set.
- The AUX send "POST" byte is really a PRE bit: when it's set, the send is pre-fader (measured). `send(post=...)`
  handles this for you.
- The AW's ducking can't be used for tempo-tight pumping: its release can't be timed to the beat, and it sounded
  like an off-beat tremolo. Event-timed ducking in Rustel (`duckorbit`) works better.

## OSC

Every path answers the sender with the resulting value. A message without a value is a query. Errors come
back as `/aw/error path message`.

```
/aw/ping                                 -> /aw/pong
/aw/fader   s:ch [f:dB]                   in1-8 mon1-16 rtn1-2 st aux1-6 bus1-8; dB < -80 = off
/aw/on s:ch [i]   /aw/pan s:ch [i]   /aw/route s:ch s:dest [i]   /aw/fade s:ch [f]
/aw/send s:ch i:aux [f:dB]   /aw/send/on ...   /aw/send/post ...
/aw/phase /aw/eq/on /aw/dyn/on /aw/delay/on  s:ch [i]
/aw/eq s:ch s:band s:key [v]              band low lmid hmid high; key type f q gain_db filt (Mixer.eq)
/aw/dyn s:ch s:key [v]   /aw/dyn/type s:ch [s]    key threshold ratio attack release knee gain key link range hold decay width
/aw/insrc i:n [s]   /aw/slot i:n [s]   /aw/omni i:n [s]
/aw/fx i:fx (-> JSON)   /aw/fx/load i:fx s|i:program   /aw/fx/param i:fx s:name [f|s]
/aw/scene/recall i:n   /aw/key s:KEY ...
/aw/subscribe [i:port]   panel moves -> /aw/changed i:addr i:value, faders also -> /aw/fader s:ch f:dB
```

When a burst arrives, only the newest value per control is written. Measured on the AW2816: a query takes
about 8 ms, a verified write about 40 ms, and a burst of 51 fader moves became 2 writes.

## Scores drive the mixer (`awbridge.py`)

A Rustel score can drive the AW itself. Moves are MIDI CCs sent to "Midi Through", timed with Rustel's audio: a CC
reaches the AW within about 2 ms of the sound it belongs to (measured with a click and a 10 ms send window).
The setup travels as one OSC message at the start of the score.
`awbridge.py` holds the AW's MIDI port and passes on what is safe. It knows no song. The protocol is in its
docstring:
- **Channel 1** passes through the factory CTL table: faders, masters, AUX 5 sends.
- **Channel 14** carries the sends to AUX 1-4 (external effects) and their masters, in dB.
- **Channel 15** carries the track channels.
- **Channel 16** carries AUX 6 sends, effect feedback, pan, and faders and sends in dB.
- **Everything else is refused**, including the all-notes-off Rustel sends on all 16 channels when it stops.

A new setup is applied with every write checked, and that play's moves are dropped. A setup the bridge has already
applied is skipped. The runner therefore plays the score twice: once for the setup, then the take.
The Rustel build needs the `osc` feature for the setup message (`--features device-audio,jack-backend,midi,studio,osc`).
The score helpers (`awSetup`, `fader`, `throws`, `feedback`, `pan`) live with the music, in the prelude of the scores that
use them.

### Panel move log

`awbridge.py` logs what is done on the AW's panel while it runs, named and timed, to
`~/.local/state/aw2816/moves.log` (`--moves FILE`). It also shows the moves in its own output, as `panel:` lines:

```
--- play started 2026-12-21 23:20:05
bar 37 beat 2.50 .. bar 38 beat 1.00       in3 (clap) AUX6 send           -12.0 dB -> off
bar 41 beat 1.00                           in3 (clap) ON                  off
```

- **Position:** the song position comes from Rustel's MIDI clock. Outside a play, the line shows the clock time.
  Moves that arrive while a setup is applied are marked `during setup`.
- **Part names:** they come from the setup (`names`, which `awSetup` fills in from `parts`).
- **Merging:** a fader or knob burst becomes one line, first and last value. Its first value is the first step the
  AW reported, so it can be one step past where the control was. Switches are logged once per change.
- **Only your hands:** values sent over MIDI, by a score or a setup, are not echoed by the AW, so the log holds
  only what was done at the desk.
- **With a take:** `run-aw.sh --rec FILE.wav` saves the take's moves as `FILE.moves.txt`.

Checked 2026-12-21 at the desk: input 3 fader, ON and AUX 5/6 sends were logged as made, including a move on the
wrong AUX that was then corrected.

### Undo

```sh
./lab aw undo            # the last panel move
./lab aw undo 3          # the last three
./lab aw undo play       # everything done on the panel during the last play
./lab aw undo 3 --list   # show what would be undone, change nothing
```

- **Shadow copy:** the bridge keeps a copy of the AW's edit buffer. It reads it at start and after each setup, then
  follows every move it forwards and every move the panel reports. So each logged move has its exact bytes from
  before, and the log line shows the true starting value.
- **Journal:** the moves are kept in `~/.local/state/aw2816/undo.jsonl`. Undo writes the old bytes back, checked.
- **Safety:** a move whose control has changed since (by a later move, or by the score) is skipped and reported,
  not overwritten.
- **Without a bridge:** `./lab aw undo` goes through the running bridge over OSC (`/aw/undo`, UDP 57140). When no
  bridge runs, it opens the AW itself and compares with the values it reads.

Checked 2026-12-21 at the desk: an input 3 fader pull, AUX 6 send move and ON press, undone one at a time; the desk
then matched the test-song snapshot byte for byte.

### Group bus processing

Each part of a score reaches its own AW input strip, so that strip's EQ and dynamics process the whole group. A
setup can give an input `eq` and `dyn`:

```json
"inputs": {"2": {"eq": {"low": {"type": "HPF", "f": 40, "filt": true}, "lmid": {"f": 250, "gain_db": -3, "q": 1.4}},
                 "dyn": {"type": "COMP", "threshold": -16, "ratio": 1.5, "attack": 30, "release": 300, "knee": 5, "gain": 1}}}
```

- An input with no `eq` or `dyn` has them switched off, as before.
- EQ bands the setup doesn't name are set flat, because a song can hold anything in them.
- The dynamics key-in is the strip's own signal (`SELF POST`) unless the setup names another; the test song keys
  inputs 1-2 from AUX2.
- All dynamics types are set first, before any parameter, because a recall on one input of a stereo pair loads both
  (see Dynamics). After the setup, the bridge checks every type and refuses a setup that gives the two inputs of a
  pair different types.
- In the prelude, `awSetup({ eq: { bass: awEq({ hpf: 40, lmid: [250, -3] }) }, dyn: { bass: awDyn.glue } })`. The
  `awDyn` presets (`glue`, `peaks`, `gate`) are slow and soft so nothing pumps.

### Effect returns to buses, tape prints

`route()` and `/aw/route` also take tracks (`mon1`-`mon16`, bytes 332-347) and effect returns: `rtn1`/`rtn2` to `bus1`-`bus8` (bytes 348/349,
bit = bus; mapped with the panel log and checked on the PAN/ROUTING INPUT 1-8 page by camera, 2026-12-22). The
panel's pair button ("3 4") sets both bits, and the channel's pan places the signal between the two buses; RTN pans
are L16/R16, so a return routed to a bus pair arrives as stereo. To stereo
(`st`): tracks 9-16 = 352, 1-8 = 353, returns = 355 bits 4-5 (measured on the stereo bus, 2026-12-26).

The prelude's `awSetup({ tape: {...}, tapeLevel })` prints a score to a 4-track cassette deck from OMNI OUT 1-4: each
part (or `fx1`/`fx2`) goes to a bus or a stereo pair, the buses go to OMNI OUT 1-4 and to ADAT slots 3-6. Strip pan
changes the level on a bus, so parts on a mono track should be centred.

### Live tweaks

A setup message that holds only `cmds` is a live tweak: the bridge applies it, keeps forwarding the play's moves,
and translates part names from the running score (`{"cmds": [["/aw/fader", "bus2", -9.5], ["/aw/send", "clap", 6,
-25]]}`). A lane that moves the same control wins at its next point.

Checked 2026-12-21 at the desk with the `aw-bus` score (kick on input 1, bass on input 2, a pair in the test song):
every value read back as set, and the mixed-type pair was refused with the error above.

`/aw/do` with a JSON list of `awcmd.py` commands does the same and answers: `/aw/doing` at once, then `/aw/done` with the
results or the error. Transport commands run beside the clock relay. After a write the bridge updates its copy of the
mixer instead of reading it all again (1 s before).

## Safety

- Every setter reads the value back. The AW2816 silently refuses out-of-range values, so a refused write
  raises an error instead of passing unnoticed.
- `restore` recalls the right effect type first, because an effect's type can't be written directly. It
  then rewrites only the 32-byte blocks that differ and verifies all 1430 bytes.
- `snapshot` never overwrites a file. `scene store` needs `--yes`. Setup memory is read-only here, because it
  also holds the MIDI port settings.
- Routing commands can create feedback through the appliance. An AW path that returns to RME input 1
  (e.g. `slot 1 bus1` with input 1 on BUS 1) reached 0 dBFS once. The hardware test never changes
  slot outs or input sources.

## Verified

- Offline: 74 tests (`./lab aw test`), about 15 s.
- Hardware: 4 tests against the empty test song. Each run restores the edit buffer byte for byte.
- All 41 effect types: every factory program was loaded and the decoded values compared with the AW2816
  screen through a webcam. Delays of up to 2730 ms (Mono/Mod/LCR/Dist->Delay) and Ring Mod OSC FREQ are 32-bit
  values over two slots.

Panel moves come back over OSC (`/aw/subscribe`), tested at the desk on 2026-12-21. The AW reports a move in one
of four ways, and `awlib.decode_tx` reads all of them:
- the factory CC, for anything in the CTL table (input faders and pans, masters, AUX 5 sends);
- a bit-format Parameter Change for ON switches, one byte per changed switch (value * 8 + bit), two for a pair;
- a 7-bit Parameter Change for monitor faders, one value per address (a pair sends two);
- a byte-format Parameter Change for everything else.
Subscribers get `/aw/changed addr value` or `/aw/bit addr bit value`, plus `/aw/fader`, `/aw/on` and `/aw/pan` in
real units. Paired channels report both sides. Anything not decoded arrives as `/aw/raw`.

## The AW as a control surface (REMOTE B)

The AW's REMOTE B layer turns faders 1-8 into a controller without touching its own mix: they send CC 7 on MIDI
channels 9-16, apart from the AW's own CCs on channel 1. Switch it on once at the panel: REMOTE, F2 (Remote B),
then the REMOTE B button at the right from DISABLE to ENABLE. The ON keys were programmed with LEARN (2026-12-21) to
send CC 80 on the strip's channel. LEARN stores the value byte as received (127), so every press sends the same
message and the software toggles: before the first press a key is off. The ON row is set to LATCH, so the key's
light shows the state (the AW doesn't light it from incoming MIDI). The AW keeps lights on between sessions and the
software starts with every key off: turn the lights off before starting a bridge. To program a key again: SEL N, cursor on
the ON row's LEARN, ENTER, send the message, ENTER (a key-remote ENTER stops LEARN without being learned; the
ENTER that starts it is, until the next message replaces it). `awsurface.py` passes the moves on:

- **No score playing:** `./lab aw osc --mixer 127.0.0.1:57120` drives the appliance mixer. Fader N sets
  `groupLevel{N-1}` on the AW's fader curve (the 0 dB mark = 1.0, the top = +6 dB = 2.0, the mixer's maximum); ON N
  toggles `group{N-1}Mute` (the first press mutes).
- **During a score:** `awbridge.py` publishes the ALSA port "AW Surface" (`alsaseq.py`, libasound through ctypes).
  Fader N is CC N and ON N is CC 10+N, on channel 1. A Rustel score reads them with `midin('AW Surface')`; the lab
  prelude has `awFader(n)`, `awOn(n)`, and `awSteps()`/`awNotes()` for an 8-step sequence where fader N sets step N
  and a fader at the bottom is a rest. (Rustel's own `slider()` is something else: its on-screen slider.)
- Tested at the desk on 2026-12-21: faders 1, 2 and 8 arrive about 10 times a sweep, 0-127.

Open:
- The appliance mixer and Rustel can't sound at the same time yet: the mixer's container starts its own JACK on
  the RME while Rustel uses the host's JACK.
- Byte 1376 holds 27 pairs (one per channel) of a mode (0-7) and a source code (16-33, 36-39), all [2, 16].
  Nothing changed on the PATCH or VIEW pages or in the sound for any mode, so it's left alone.

## Track channels (2026-12-22)

- Dynamics: 8 bytes a channel at 922 + 8 x the 26-channel index (mon1 at 986), the same layout as the inputs. A
  library recall (function 0x02) takes the 26-channel index as its channel.
- EQ ON: inputs 479, mon9-16 480, mon1-8 481. DYN ON: inputs 917, mon9-16 918, mon1-8 919 (camera on the EQ and
  Dynamics pages, memory diffs, and by ear: a hard compressor on track 1 took a click from -22 to -43 dBFS).
- Pan: 356 + the 26-channel index (mon1-16 at 364-379), value + 16; returns L/R at 380-383, balance 384.
- Track pairs 1-8: byte 1306, bit k = mon 2k+1/2k+2 (unpaired on the Pair page and diffed). 9-16 likely 1307,
  unconfirmed. Unpairing resets the even channel's dynamics. A setup with `tracks` refuses paired tracks.
- Setup: `tracks: {n: {eq, dyn, pan, sends, db}}`, `recin: {track: src}`; inputs take `db` and `st` (route to stereo).
  Lanes on MIDI ch 15: CC n fader mon n, 20+n AUX 5, 40+n AUX 6, 60+n pan.
- An input recorded dry (fader 0 dB, no EQ/dynamics, off the stereo bus) reaches its track through its direct out;
  the armed track channel plays it back through its own processing, so the take is heard as mixed.


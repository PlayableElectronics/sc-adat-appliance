---
name: aw2816
description: Drive the user's Yamaha AW2816 end to end on host lab - read and write its mixer over MIDI, press its panel keys, read its screen through the webcam, run the recorder over MMC with Rustel following its clock, store and recall scenes, and record or play AUTOMIX. Use for anything touching the AW2816 (the AW, the Yamaha, the desk, its recorder, scenes, automix, tracks 1-16, the test song).
---

# Yamaha AW2816

Owner of this knowledge: the sc-adat-appliance repo (`aw2816/`, `aw2816/README.md`,
`docs/decisions/2026-12-22-aw2816-recorder-sync.md`, address map `live-processor/aw2816/address-map.json`).
This skill is the working procedure; the README holds the details of every control.

**Drive the AW yourself.** The user expects Claude to press keys and read the screen, not to ask them to. Ask only
for physical things (cables, power, the camera's aim) and for musical calls: their ears decide levels and sound.

## Hard rules

- **Never write setup memory** (it holds the MIDI settings). Change setup pages with keys + camera only.
- **ECHO stays OFF** on the MIDI page, or the bridge loops its own messages.
- **No feedback routes**: the appliance sends ADAT 1-2 to the AW; an AW path back to RME input 1 hit 0 dBFS once.
  Never change slot outs or input sources casually.
- **One program holds the MIDI port** (`/dev/snd/midiC2D0`, MidiLink, `hw:2,0,0`). When `awbridge.py` runs (any
  score run), go through it (`awtweak.py`, OSC 57140) or wait; `AWError: cannot open ... busy` means it is running.
- **Test on the AW test song**, the user's scratch song. Restore `~/.local/state/aw2816/test-song-baseline.json`
  only when the user is done (it re-pairs tracks).
- **Keep tests short** (seconds at the spot that matters) and no long device tests by day. Delete take audio after
  analysis (disk ~80%). The user's audio never goes to GitHub.
- **Stop only what you started.** Stop Rustel with TERM twice and wait; SIGKILL of a JACK client hung jackd.
- Ignore the LOW BATTERY warning on screen.

## Tools

| Tool | What |
|---|---|
| `./lab aw ...` (`aw2816/awctl.py`) | status, fader, on, pan, send, eq, dyn, fx, route, slot, key, snapshot/restore, undo |
| `aw2816/awlib.py` | `AW(RawMidi())`, `Mixer(aw)`: `fader/pan/send/eq/dyn` read back and raise on refusal; `mmc_message(cmd, arg)` |
| `aw2816/awbridge.py` | holds the port during a score: CC lanes -> AW, setup JSON over OSC, clock -> ALSA "AW Surface", panel log |
| `~/audio-study/live/lab/awtweak.py` | live changes through the bridge: `mmc=play|stop|record|locate:SECS|arm:1-8|arm:none`, `bus1=-1`, ... |
| `~/aw2816/awkey.py KEY...` | press panel keys (`--list`); names: F1-F5, UP/DOWN/LEFT/RIGHT, ENTER, CANCEL, SEL1-8, MONI1-8, MON9-16, STORE, RECALL, SCENE+/SCENE-, AUTOMIX, PLAY, STOP, REC, ... |
| `~/aw2816/awshot.py NAME` | photo of the screen -> `~/aw2816/cam/NAME.jpg` (then Read it) |
| `~/aw2816/awcursor.py NAME` | films 2 s; top = screen, bottom = frame difference: what blinks (cursor, armed buttons) shows white |
| `~/aw2816/clockmon.py SECS` | logs the AW's clock and the score's CCs; prints Start/Continue/SPP, tick count, gaps > 30 ms |

Without the bridge, small Python against awlib is fine; with it, everything goes through awtweak/OSC. Quick MMC
without the bridge:
`python3 -c "import sys,time; sys.path.insert(0,'aw2816'); from awlib import *; aw=AW(RawMidi()); aw.port.send(mmc_message('locate', 270.968))"`

## Seeing and pressing

- Press, then photograph, then read the photo before the next step. Never chain a long key sequence blind.
- The cursor outline barely shows in a single photo: use `awcursor.py`. A cursor on an already highlighted button
  is invisible; infer it from the path you took.
- **The cursor keeps its column when moving between rows.** Navigate from a known corner (e.g. LEFT x5 = the left end
  of a row) instead of counting from wherever it was.
- Armed REC buttons and scene numbers blink: one frame can catch the off phase. Film it (awcursor) before concluding.
- Popups: the highlighted (thick) button is the default. `RIGHT ENTER` = OK in "ARE YOU SURE" boxes where CANCEL is
  default; the scene title box is `DOWN ENTER` = OK. Photograph to check which is highlighted.

## Memory map in one screen (edit buffer = scene layout)

Faders: in1-8 33-40, mon1-16 41-56, rtn, st 59, aux masters 60-65, bus masters 66-73. Channel curve: 0 dB = raw 101,
top +6; master curve (st/aux/bus): top = 0 dB (`MASTER_DB`). AUX sends 74 + 6*i + (aux-1) (i = 26-channel index,
in1 = 0, mon1 = 8). Pan 356 + i (value + 16), st balance 384. EQ 484 + 16*i, dynamics 922 + 8*i. ON: monitors
265 (1-8) / 264 (9-16). Effects: fx1 name 1122, params 1138+, bypass 1182 (fx2 1246). Track pairs 1306. Input pairs 1304.
Use `Mixer` methods rather than raw bytes; they know the curves and verify.

## Transport (MMC) and the clock

- The AW is the transport; Rustel follows its MIDI clock via the bridge's "AW Surface" port
  (`RUSTEL_CLOCK_ABSOLUTE=<offset>`, patch 0006; mid-song starts need patch 0007, Song Position).
- From 0 the AW sends SPP 0 + Start; mid-song it sends SPP + Continue. To start a score at AW bar N, use
  `RUSTEL_CLOCK_ABSOLUTE=1-N` and locate to bar N's time (the tempo map's, e.g. bar 141 = 270.968 s in the test
  song). Check with clockmon: the SPP value is (N-1)*16.
- The lab binary is `~/.local/lib/rustel-jack/rustel`, built from `~/src/rustel-recon` (v0.1.12 with
  `patches/rustel/` 0001-0007 applied; `scripts/build-rustel-jack` rebuilds that from a clean clone). A change to
  Rustel goes back into the repo as the next numbered patch.
- Locate has 1/30 s resolution. Wait ~1-1.5 s after locate before arm or play.
- Arm messages SET exactly the named tracks (not toggles). After Stop, wait 1.5 s and send the disarm twice: a disarm
  right after Stop is ignored, and an armed track plays its input, so a good take looks silent.
- The AW's tempo map must match the score (the user sets it; check SPP on clockmon).
- Memory writes make the AW drop clock ticks (~20 ms each): recording passes run no moves (static setup), all moves
  go in the mix pass. No memory reads while the clock runs (replies stall it ~80 ms).

## Recorder workflow (multitrack pieces)

`~/audio-study/live/lab/rick-16.sh` / `tides-16.sh PASS` are the models:
1. Setup play (AW stopped): the bridge applies the score's `awSetup`, every write checked; that play's moves dropped.
2. Locate, arm (pass 1/2), start Rustel following, `mmc=record` (or `play` for the mix pass / `NOREC=1`).
3. Finish: stop, 1.5 s, disarm twice, stop Rustel (TERM twice).
- Rustel's 8 ADAT outs -> AW inputs 1-8 -> tracks 1-8 dry; analog sources (0-Coast on input 3) go via a bus, not
  DIR. Slot outs carry only RDR1-8.
- Check a take short: kick timing at a few bars, meters on the METER page, not a full listen.

## Scenes

- Store: `STORE`, `SCENE+`/`SCENE-` to a free number (00 is read-only; the number blinks until stored), `STORE`,
  title box `DOWN ENTER` (OK). Check the header shows the number steady.
- **A scene holds the stereo master and every fader.** Read `Mixer.fader('st')` and set it to the intended level
  (the baseline has -28 dB) BEFORE storing. A scene stored at -inf mutes every automix play.
- Recall: select the number, `RECALL`.

## AUTOMIX (manual ch. 9, printed pp.133-144)

Main page = `AUTOMIX` key, then `F1`; Memory F2, Fader Edit F3, Event List F4.
Layout: ENABLE/DISABLE top-left; FADER EDIT OUT (END/RET); OVERWRITE row FADER / CH ON / PAN / EQ (toggles, any
combination; FADER covers AUX 1-6 send levels too); FADER EDIT MODE ABSOLUTE/RELATIVE; NEW MIX; UNDO/CLR BUF;
bottom row ABORT STOP PLAY REC AUTO REC. From anywhere on the page: `F1`, `DOWN` x7, `LEFT` x5 = ABORT; `RIGHT` x3 = REC.
From PLAY, `UP UP` = the OVERWRITE FADER button (`RIGHT RIGHT` = PAN).

Record a score's moves:
1. Apply the song's setup, set the stereo master, **store it as a scene**. NEW MIX writes a recall of the CURRENT
   scene at 0:00, and AUTOMIX recalls it on every play (when starting mid-song too).
2. NEW MIX -> confirm OK. Check F4 Event List, SCENE/LIB filter: `00:00:00.000 SCENE nn`.
3. ENABLE on; OVERWRITE set to exactly what this pass should write (others off, so earlier passes stay).
4. **Arm REC first, then `MONI1-8` and `SEL1`..`SEL8`.** SEL pressed before REC, or before switching AUTO REC ->
   REC, doesn't count; writes to unselected channels are refused while recording. The bridge doesn't verify writes,
   so a refused pass looks fine and records nothing.
5. Quick proof before a long pass: a 45 s run of the score's start, or a verified `Mixer.fader` write during a
   short play (refused = channel not selected).
6. Run the pass (MMC play works). Stop -> "Update Mix? ARE YOU SURE" -> `RIGHT ENTER` = OK (`ENTER` = CANCEL).
7. Verify by playback, not the Event List (the list doesn't follow an MMC locate): set the control by hand, play a few
   seconds where the score moves it, read it back with `Mixer`; compare with the value the score gives at that bar.

Play back: REC off, ENABLE on, play. Not recordable: effect parameters and dynamics edits (e.g. a delay feedback
lane). Leave AUTOMIX DISABLED when it is not wanted: an enabled automix recalls its scene and moves faders on every
play.

## Where things stand

Song state, scene numbers and what each automix holds change: read the memory note `aw2816-automation` and
`docs/status.md` before acting, and update them after.

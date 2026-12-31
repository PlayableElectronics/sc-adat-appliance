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
- **One program holds the MIDI port** (the MidiLink, found by card name: leave `AW_MIDI` unset). When `awbridge.py` runs (any
  score run), go through it (`awtweak.py`, OSC 57140) or wait; `AWError: cannot open ... busy` means it is running.
- `cannot open /dev/snd/midiC2D0: No such file` is not "busy": the MidiLink is gone from USB. Look at `/proc/asound/cards` and `lsusb`, ask the user to
  replug the hub, then run `~/projects/polyseq/typhon-usb`. Rustel Studio also takes the port: `aconnect -l`, then `aconnect -d <MidiLink>:0 <rustel-in>:0`.
- **Test on the AW test song**, the user's scratch song. Restore `~/.local/state/aw2816/test-song-baseline.json`
  only when the user is done (it re-pairs tracks).
- **Keep tests short** (seconds at the spot that matters) and no long device tests by day. Delete take audio after
  analysis (disk ~80%). The user's audio never goes to GitHub.
- **Stop only what you started.** Stop Rustel with TERM twice and wait; SIGKILL of a JACK client hung jackd.
- Ignore the LOW BATTERY warning on screen.
- **Save the song** (`aw_save_song`, or `~/aw2816/awsave.py open` + `confirm`; read the photo in between) after every take, pass and scene store, and before any
  MIDI or sync experiment. A crash loses everything since the last save: an MTC test froze the AW and the power
  cycle lost a whole unsaved song (16 + 8 tracks, automix, scene, tempo map).
- **No MTC slave.** The AW chasing time code made from Rustel's clock froze it (4th start). MTC stays MASTER.

## Before a session

`./lab ready` (add `typhon`, `nerdseq`, `roland` for gear the session needs): starts JACK if it is down, sets up the Typhon's USB,
checks AW MIDI and ADAT, feedback wiring and disk, and ends with READY or what is missing. `--check` only looks. Fix what it names before
anything else. Run it again after rewiring.

## Use the MCP tools first

The `aw2816` MCP server (`./lab aw mcp`, registered for Claude Code) covers most work: `aw_status`, `aw_channel`, `aw_fx`,
`aw_ext_fx`, `aw_transport`, `aw_punch`, `aw_screen`, `aw_keys` (presses, then returns the photo), `aw_save_song`,
`aw_scene_recall`, `aw_snapshot`, `aw_undo_panel`, `aw_command`. They work with or without a running bridge. Without the
MCP server, the same commands are `./lab aw play|stop|record|locate|arm|punch|undotake|extfx|screen|overview|do`.

- **`undo_take` undoes the last recording, whatever it was.** Only right after a take that really happened.
- **The camera costs ~60% of a CPU core**: no photos during a take, and `awcam.py stop` before one.
- **The data dial can't be sent over MIDI**: to load another song, ask the user to select it with the dial.

## Tools

| Tool | What |
|---|---|
| `./lab aw ...` (`aw2816/awctl.py`) | status, fader, on, pan, send, eq, dyn, fx, route, slot, key, snapshot/restore, undo |
| `aw2816/awlib.py` | `AW(RawMidi())`, `Mixer(aw)`: `fader/pan/send/eq/dyn` read back and raise on refusal; `mmc_message(cmd, arg)` |
| `aw2816/awbridge.py` | holds the port during a score: CC lanes -> AW, setup JSON over OSC, clock -> ALSA "AW Surface", panel log |
| `~/audio-study/live/lab/awtweak.py` | live changes through the bridge: `mmc=play|stop|record|locate:SECS|arm:1-8|arm:none`, `bus1=-1`, ... |
| `~/aw2816/awkey.py KEY...` | press panel keys (`--list`); names: F1-F5, UP/DOWN/LEFT/RIGHT, ENTER, CANCEL, SEL1-8, MONI1-8, MON9-16, STORE, RECALL, SCENE+/SCENE-, AUTOMIX, PLAY, STOP, REC, ... |
| `~/aw2816/awshot.py NAME` | photo of the screen -> `~/aw2816/cam/NAME.jpg` (then Read it); the blinking cursor always shows |
| `~/aw2816/awsave.py open`, then `confirm` | saves the current song: read `cam/save-open.jpg` (must say Will Save Current Song) before confirming; ends on METER |
| `~/aw2816/clockmon.py SECS` | logs the AW's clock and the score's CCs; prints Start/Continue/SPP, tick count, gaps > 30 ms |

The bridge also takes `/aw/key` in a setup's commands (awtweak `key=DOWN,ENTER`), so keys work while it holds the
port. Setups of more than 4 commands run as a batch: one read of the AW, writes only where values differ, then one
re-read that checks every write (`AW.begin_batch`/`end_batch`; ~2x faster than a verified write each).

Without the bridge, small Python against awlib is fine; with it, everything goes through awtweak/OSC. Quick MMC
without the bridge:
`python3 -c "import sys,time; sys.path.insert(0,'aw2816'); from awlib import *; aw=AW(RawMidi()); aw.port.send(mmc_message('locate', 270.968))"`

## Seeing and pressing

- Press, then photograph, then read the photo before the next step. Never chain a long key sequence blind.
- The cursor is the thick outline: photos keep the darkest of the last second, so blinking things always show.
- **The cursor keeps its column when moving between rows.** Navigate from a known corner (e.g. LEFT x5 = the left end
  of a row) instead of counting from wherever it was.
- **Never leave the AW on the Song List page**: it ignores MMC there (locate, arm, record). Go back to METER.
- Pages: SONG key -> F1 Song List (LOAD / SAVE / NEW SONG), F4 Tempo Map. The tempo map needs the data dial: the
  user enters it. PAN key -> F3 Pair: each release asks "ARE YOU SURE" (`RIGHT ENTER`). MIDI key -> F1 Setup 1:
  MTC MASTER/SLAVE, MMC mode.
- Popups: the highlighted (thick) button is the default. `RIGHT ENTER` = OK in "ARE YOU SURE" boxes where CANCEL is
  default; the scene title box is `DOWN ENTER` = OK. Photograph to check which is highlighted.
- A stray ENTER after a popup has closed acts on the page: on METER it toggles READY 1 (fix: MMC `arm none`).

## Memory map in one screen (edit buffer = scene layout)

Faders: in1-8 33-40, mon1-16 41-56, rtn, st 59, aux masters 60-65, bus masters 66-73. Channel curve: 0 dB = raw 101,
top +6; master curve (st/aux/bus): top = 0 dB (`MASTER_DB`). AUX sends 74 + 6*i + (aux-1) (i = 26-channel index,
in1 = 0, mon1 = 8). Pan 356 + i (value + 16), st balance 384. EQ 484 + 16*i, dynamics 922 + 8*i. ON: monitors
265 (1-8) / 264 (9-16). Effects: fx1 name 1122, params 1138+, bypass 1182 (fx2 1246). Track pairs 1306. Input pairs 1304.
Stereo output dynamics: 1114-1121 (same layout), on = 921 bit 7. Return 1 EQ on = 483 bit 4. Not in `Mixer` yet.
Use `Mixer` methods rather than raw bytes; they know the curves and verify.

## Transport (MMC) and the clock

- The AW is the transport; Rustel follows its MIDI clock via the bridge's "AW Surface" port
  (`RUSTEL_CLOCK_ABSOLUTE=<offset>`, patch 0006; mid-song starts need patch 0007, Song Position).
- From 0 the AW sends SPP 0 + Start; mid-song it sends SPP + Continue. To start a score at AW bar N, use
  `RUSTEL_CLOCK_ABSOLUTE=1-N` and locate to bar N's time (the tempo map's, e.g. bar 141 = 270.968 s in the test
  song). Check with clockmon: the SPP value is (N-1)*16.
- The lab binary is `~/.local/lib/rustel-jack/rustel`, built from `~/src/rustel-recon` (v0.1.12 with
  `patches/rustel/` 0001-0010 applied, installed 2026-12-30; `scripts/build-rustel-jack` rebuilds that from a clean clone). A change to
  Rustel goes back into the repo as the next numbered patch.
- Locate has 1/30 s resolution. The transport commands wait for the AW's own confirmation: add no sleeps.
- Arm messages SET exactly the named tracks (not toggles). A raw MMC disarm
  right after Stop is ignored (`stop` waits until it counts), and an armed track plays its input, so a good take looks silent.
- An MMC disarm also clears the METER page's INPUT buttons (INDI monitor). Press them again (`/aw/key`) if a
  track must be heard unarmed. The AW ignores MMC's track-input-monitor field.
- `record` was refused (3 tries, "no track armed?") when the arm came 1 s after disarm + locate; with 2.5 s it started first try.
- While tracks are armed the METER page can show M (mute) on them; the takes were complete.
- Record from stop: locate, arm, `record`. Punch in while playing: `aw_punch` (auto = exact edges; mmc = up to ~25 ms early). A-B REPEAT does not loop under MMC play.
- `RUSTEL_CLOCK_HOLD=<bpm>` (patch 0010, with `RUSTEL_CLOCK_SETTLE=7`): lock in the silent bars, then make no more
  corrections. Following corrections once cost a chord (all sound off on a synth's port). Used for every glass-tide take.
- `awbridge.py --no-start` when the score follows the AW: it sends no Start, and without this the bridge drops every
  move silently. Measure that a move happened before saying so.
- **The AW sends Song Position only on locate and on stop, never together with Continue.** A follower started after
  the locate never learns where it is: a random offset every start, sometimes silence. The bridge fixes it
  (`awlib.position_relay`): it caches the last SPP and resends it before each Continue (Start resets it to 0). With
  it four starts landed at +318, +318, +318, +317 ms: consistent, so a fixed shift is valid. Never MTC slave (froze
  the AW once and lost the unsaved song).
- Takes recorded before that fix sit off the grid (tides pass 1: ~330 ms early); later passes shift every follow start
  to match (`PASS1_SHIFT` in tides-16.sh, 0.158 bars). Check the new part against an old track, by ear last.
- After `mmc=record`/`play`, wait for Rustel's "Locked" line; no lock in ~5 s = the AW didn't start: stop, locate,
  re-arm, try again (tides-16.sh does this, 3 tries). Rustel logs one Lost/Locked mid-pass every take: harmless.
- The AW's tempo map must match the score (the user sets it; check SPP on clockmon).
- Memory writes make the AW drop clock ticks (~20 ms each): recording passes run no moves (static setup), all moves
  go in the mix pass. No memory reads while the clock runs (replies stall it ~80 ms).

## Synths, the Roland's return and the Octatrack (since 2026-12-28)

`~/audio-study/live/lab/play SCORE` sets this in the edit buffer (a scene recall undoes it) and saves the AW's settings first:
in1/in2 = the Roland's return, off ST, to slots 1/2 only (nothing on lab may play them back); in3/4 Typhon, in5/6 Analog Keys, as DIR 3-6;
AUX 3/4 -> OMNI OUT 1/2 (also the tape outs) -> Octatrack -> in7/8 -> buses 7/8 -> slots 7/8. in7/8 never send to an AUX.
Effect returns also feed buses 7/8, so old AUX 5/6 sends are heard there. `./lab ready` knows that DIR of analog 3-8 is a synth, not a loop.

## Recorder workflow (multitrack pieces)

`~/audio-study/live/lab/rick-16.sh` / `tides-16.sh PASS` are the models:
1. Setup play (AW stopped): the bridge applies the score's `awSetup`, every write checked; that play's moves dropped.
2. Locate, arm (pass 1/2), start Rustel following, `mmc=record` (or `play` for the mix pass / `NOREC=1`).
3. Finish: stop, disarm, stop Rustel (TERM twice).
- Rustel's 8 ADAT outs -> AW inputs 1-8 -> tracks 1-8 dry; analog sources (0-Coast on input 3) go via a bus, not
  DIR. Slot outs carry only RDR1-8: ADAT outs 7 and 8 set to RDR7/RDR8 are TRACKS 7/8, not bus 8. To capture an
  input, point a slot at DIR n for the test and set it back.
- DIR outs are post-fader: the pass-2 setup pulls unused input faders to -inf, so an input it didn't expect is silent.
- INPUT MONITOR AUTO: an armed track plays back its old audio while the AW plays, and monitors its input only when
  recording or stopped. To hear an input while playing, INDI + the track's INPUT button; set AUTO back after.
- Ensemble Oscillator on NerdSEQ MIDI ch 1 (transpose -12, it plays an octave up); 0-Coast on ch 2 (-9). Both into
  analog input 3. Check the EO's quantizer is chromatic before a take (it was set to a 7-note scale once).
- Killing a script: a TERM'd `sh` runs its trap only after its current `sleep` ends; kill the sleep child too
  (`pkill -P PID sleep`), or a stale script keeps sending stop/disarm into the next run.
- The 0-Coast is tuned so MIDI 44 plays F3: the score sends it `transpose: -9`. Its decay is short; a long tail
  fools pitch tracking.
- Rustel silently drops a `$:` line built with a ternary or a spread: check that every voice plays.
- A take over an old track leaves the old audio before and after it: record silence there and listen past the end.
- Record refuses right after a locate: METER page, locate, 2.5 s pause, then arm + record. Automix passes that need only
  short stretches: `glass-tide-automix-rec.py` (audio-study) plays just from its first to its last move.
- While RDR/DIR sits on a slot for a check, unplug that JACK capture from its playback, or it sounds on the Roland.
- Check a take over its whole length from the lab's copy of the slots (`jack_rec` during the pass), every hit against the recorded kick (RDR1 on a free slot). A good short
  test says nothing about the next start: one full take was 70-80 ms early after a perfect dry run (glitchard, 2026-12-31).
- Rustel's sound needs 32 ms from JACK to the AW's inputs over ADAT (512 frames; an older note said 8): delay the synths' MIDI by that. Live on the Roland the synths then sound late, on tape they are right.

## Scenes

- Store: `SCENE+`/`SCENE-` to a free number FIRST, then `STORE` (on 00 it only says read-only: dismiss with one
  ENTER), the number blinks until stored, `STORE` again,
  title box `DOWN ENTER` (OK). Check the header shows the number steady.
- **A scene holds the stereo master and every fader.** Read `Mixer.fader('st')` and set it to the intended level
  (the baseline has -28 dB) BEFORE storing. A scene stored at -inf mutes every automix play.
- Recall: select the number, `RECALL`.
- **Store the scene again after every new track**: the song's scene holds the new track's fader at -inf (pass-2
  setups pull it down), and AUTOMIX recalls the scene on every play. Recall, set the new fader, store, save.
- A scene recall also resets the slot outs. To capture other sources over ADAT during a play, DISABLE AUTOMIX first,
  or the 0:00 recall puts the scene's routing back and the capture records the wrong channels.

## Mixing through an analog desk (fathom, 2026-12-26)

- Tracks -> `route(monN, busM)` -> slots BUSn -> lab JACK -> desk -> AW inputs 1/2 -> tracks 9/10. Take the tracks and the
  returns off `st`, so the phones hear only the desk's return. `~/audio-study/live/lab/fathom-mix.sh setup|rec` is the model.
- Bus COMP (the glue) on mon9/10 only, off on in1/2 while recording: else it is applied twice. Say so, it sounds looser.
- **Never put the desk's return on a slot that feeds the desk** (howl at 0 dBFS): disconnect that JACK pair first.
- Playing the finished mix: AUTOMIX disabled, in1/2 off, JACK to the desk disconnected, mon9/10 at 0 dB. Keep it as its own scene.
- New takes of single parts go on virtual tracks (TRACK, F2; cursor + ENTER, check by photo), so nothing is lost.
- A setup write right after a start with AUTOMIX enabled is refused or undone by its scene recall: write while stopped.
- **Desk's return straight into the lab, nothing stored** (glass-tide, 2026-12-30; `~/audio-study/live/lab/glass-tide-tolab.py`): play from 0,
  write routing, levels and EQ after the scene recall (from about 4 s after play) and before the music, put them back at the end. Two takes match at 0.999, so parts can be spliced.
- To see which part covers another, record each alone on its bus over the same bars (`on` off for the others) and compare spectra.
- A synth's idle noise is on its track too, and COMP gain lifts it (Typhon: 107 Hz and 6838 Hz): switch the track off in its rests, `on` works during play.
- Timed writes can come late or be skipped: read the log, then compare every bar of the take with an earlier one before mastering it.
- Parts printed to tape drift: a reverb or double of the same part made in the computer beats against them. Make the
  reverb from the tape return.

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
   **One layer and one fader view per pass** (probed 2026-12-23): tracks 1-8 or 9-16, and with the normal view (`HOME`)
   faders + pans, with `AUX5`/`AUX6` lit (press it BEFORE the SELs) only that send. Everything else is refused silently:
   an earlier pass lost all sends this way. `~/audio-study/live/lab/tides-automix-rec.py` does checked passes,
   `tides-automix-check.py` compares playback with the score.
4. **Arm REC first, then `MONI1-8` and `SEL1`..`SEL8`.** SEL pressed before REC, or before switching AUTO REC ->
   REC, doesn't count; writes to unselected channels are refused while recording. The bridge doesn't verify writes,
   so a refused pass looks fine and records nothing.
5. Quick proof before a long pass: a 45 s run of the score's start, or a verified `Mixer.fader` write during a
   short play (refused = channel not selected).
6. Run the pass (MMC play works). Stop -> "Update Mix? ARE YOU SURE" -> `RIGHT ENTER` = OK (`ENTER` = CANCEL).
   After OK, REC is already off. **Photograph it before any check play**: one more ENTER re-arms REC, and the
   check's own test moves get recorded (cancel that "Update Mix" with `ENTER`).
7. Verify by playback, not the Event List (the list doesn't follow an MMC locate): set the control by hand, play a few
   seconds where the score moves it, read it back with `Mixer`; compare with the value the score gives at that bar.

**With REC armed the AW starts only after 1-2 s** (it recalls the scene): `Transport.play` gives up after 1.5 s and presses again. Send play once and wait up to 8 s (`glitchard-moves.py automix`).
A pass can be right in every write and still have moves 1 s late on tape: read the faders back just after each drop (`glitchard-moves.py check 49.12 81.12 ...`).

Play back: REC off, ENABLE on, play. Not recordable: effect parameters and dynamics edits (e.g. a delay feedback
lane). Leave AUTOMIX DISABLED when it is not wanted: an enabled automix recalls its scene and moves faders on every
play.

## Where things stand
- Song 00016 = glitchard (132 BPM, bar 1 = AW bar 9): 1 kick 2 snare 3 clap 4 Typhon 5 sub 6 growls 7 percussion 8 motif 9/10 pads 11/12 cloud 13/14 AMYboard 15/16 Roland mix. Scene 1 + AUTOMIX = the mix
  (`audio-study/live/lab/glitchard-*.sh`). Finished 2026-12-31. The AW shows LOW BATTERY (its backup battery): save after everything.
- To see where the Roland puts a channel, switch the tracks on one at a time (`mon` ON) and read the return; estimating all channels at once gave a wrong pan.

Song state, scene numbers and what each automix holds change: read the memory note `aw2816-automation` and
`docs/status.md` before acting, and update them after.

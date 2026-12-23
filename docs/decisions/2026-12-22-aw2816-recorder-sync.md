# The AW2816 recorder leads, Rustel follows its MIDI clock

Date: 2026-12-22

Status: agreed (the user: "we can also switch to midi clock")

## Context

The AW2816 mixes 8 ADAT inputs. To get more parts than that into a piece, record 8 to the AW's hard-disk recorder,
then play them back while Rustel plays the next 8 (the user's idea). That needs the second pass to line up with the
first, so the score must start where the recorder starts and stay with it.

Track-channel monitoring adds no inputs: the recorder's inputs are only DIR/BUS/insert, all of which go through the
input strips (checked 2026-12-22).

## Decision

- The AW is the transport. A score or a person starts it over MMC (`/aw/mmc`, `awtweak.py mmc=play`), and the
  AW's MIDI clock, sent with MTC on MIDI Setup 2, drives Rustel.
- `awbridge.py` owns the AW's MIDI port, so it passes the clock (realtime bytes and Song Position) on to its ALSA
  port "AW Surface" as soon as the port is read. Rustel follows it: `RUSTEL_CLOCK_ABSOLUTE=-1 rustel play SCORE
  --midi-clock-in 'AW Surface'`.
- Rustel patch 0006 (`patches/rustel/0006-midi-clock-absolute-follow.patch`) makes the follow absolute: a Start is
  the score's cycle `RUSTEL_CLOCK_ABSOLUTE`, and the first steer after it jumps onto the clock. `-1` gives a
  one-bar pre-roll, during which the tempo estimate forms (the first ~180 ms after Start are late).
- Rustel patch 0007 (`patches/rustel/0007-midi-song-position.patch`) follows a start from mid-song: there the AW
  sends Song Position, then Continue (from 0:00 it sends SPP 0 and Start). The position sets the stopped count and
  the Continue jumps the follower onto it. tides-16 starts at AW bar 141 with `RUSTEL_CLOCK_ABSOLUTE=-140`.

## Evidence (2026-12-22, test song)

A click score recorded to track 1 from 0:00, then played back while Rustel played the click again live, both passes
following the clock through the bridge: the bar-1 marks land in the same place, and every hit agrees within 1.7 ms,
settling to 0.3 ms. The clock on "AW Surface" ran at 120.0 BPM, intervals 19.8-21.9 ms, no gaps.

Mid-song (patch 0007, tides-16 pass 1 from bar 141 at 115 BPM): the AW sent SPP 2240 (bar 141) and a Continue;
13,295 clock ticks, no gap over 30 ms; the recorded kick at bars 161 and 261 lands within 0.4 ms of the beat grid.
Rustel's log showed Lost/Locked five times during that take, cause unknown, with no audible or measured slip.
Unit tests: `cargo test -p rustel-runtime --features midi --lib midi_clock` (9 pass, including the SPP + Continue
case) and `cargo test -p rustel-midi decode`.

## Lessons

- The AW stalls its clock while it sends a parameter reply (~80 ms for 120 bytes): no AW memory reads while the
  clock runs. Transport-only tweaks don't reread the state.
- The AW ignores an MMC arm sent right after a locate. Measured 2026-12-23: 30 ms after its Song Position is enough.
- The AW's song tempo must equal the score's: the clock carries the AW's tempo.
- MTC is not used; it can be switched off.
- Memory writes (moves on track channels, effect parameters) make the AW drop MIDI clock ticks, ~20 ms each, and a
  follower counting ticks falls behind for good: rick-16's first pass-1 kick drifted 20, 40, then 127 ms late. So
  recording passes run no moves (a static mix from the setup), and all moves go in the mix pass, where Rustel plays
  no audio. Measured after: 13,342 ticks, no gap, the kick within 0.3 ms of its grid over 4:29. The bridge also
  skips a memory write of a value the AW already holds.
- The AW ignores an MMC disarm sent right after Stop: tracks stay armed, and an armed track plays its input, not
  the recording, so a good take looks silent. It counts once the AW has sent its
  Song Position after Stop (0.84 s after a take, measured 2026-12-23); `awlib.Transport` waits for that. Arm messages set
  exactly the named tracks (filmed on REC TRACK SELECT; armed tracks blink while stopped); they don't toggle.
- The recorder takes no analog input's direct out (DIR of an AD source recorded silence): route the input to a bus
  and record the bus (rick-16's 0-Coast: input 3 -> bus 8, panned hard, bus master 0 dB).

## Open

- Lanes for the track channels (mon1-16) in scores.
- A score helper for the two-pass workflow (arm, record, overdub).
- The follower's tempo during the first bars: check against the AW's bar grid by ear.

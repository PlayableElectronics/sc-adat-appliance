# Rustel on the TrimUI Brick

Status: experiment, 2026-12-15. Rustel 0.1.12 runs on the Brick as a JACK
client next to BrickCollider. The PicoCalc UI for it is in
[picocalc-sclang-terminal](https://github.com/reverbrick/picocalc-sclang-terminal).

## Build and install

Apply every patch in `patches/rustel/` to a v0.1.12 checkout (see
[rustel-jack.md](rustel-jack.md)), then:

```sh
RUSTEL_SOURCE_DIR=~/src/rustel-recon scripts/build-rustel-brick
adb push ~/src/rustel-recon/target-brick/aarch64-unknown-linux-gnu/release/rustel /mnt/SDCARD/rustel/rustel
```

- The image is Debian bullseye (glibc 2.31; the Brick has 2.33), fetched from
  `archive.debian.org`. The binary needs glibc 2.30.
- `midi` is required: v0.1.12 does not compile `device-audio` without it.
- Patch 0003 adds `RUSTEL_JACK_CONNECT`, because the Brick has no `jack_connect`.
- Patch 0004 adds the `light-reverb` feature. Builds without it are unchanged.
- Patch 0005 sends an orbit to another stereo pair of the output. The live engine
  always had that routing, but only the Studio used it, and `.channels("3:4")` in a
  score doesn't reach the other JACK ports. `RUSTEL_ORBIT_OUTPUTS=1:1,2:2` sets it
  from the start (orbit:pair, pair 0 is the main one); while rustel plays,
  `{"ui_control":{"version":1,"kind":"orbit_output","orbit":1,"pair":1}}` on stdin
  changes it at the next block.
- Patch 0006 lets `--midi-clock-in` follow a recorder's position, not only its beat.
  `RUSTEL_CLOCK_ABSOLUTE=<cycles>` makes a clock's Start the score's cycle `<cycles>`; the default follow agrees
  only modulo one cycle. The first steer after each Start jumps straight onto the clock. Use `-1` with the AW2816
  (a one-bar pre-roll while the tempo estimate forms). `RUSTEL_CLOCK_SETTLE=<cycles>` (with ABSOLUTE) snaps any
  phase error during the first `<cycles>` after Start; rick-16 uses a 16-bar silent pre-roll with SETTLE=14. See
  [aw2816-recorder-sync](../decisions/2026-12-22-aw2816-recorder-sync.md).
- Patch 0007 reads MIDI Song Position (F2). A recorder playing from mid-song sends its position and then a Continue
  instead of a Start: the stopped clock count moves to the position (six ticks a sixteenth), and the Continue makes
  the follower jump onto it, as after a Start. With `RUSTEL_CLOCK_ABSOLUTE=1-BAR` the AW's bar BAR is the score's
  cycle 0 (tides-16 starts at AW bar 141: `-140`).

## Run (BrickCollider started from Tools)

```sh
export LD_LIBRARY_PATH=/mnt/SDCARD/BrickCollider/lib:/usr/lib:/lib
export JACK_NO_AUDIO_RESERVATION=1 HOME=/mnt/SDCARD/rustel/home
export RUSTEL_JACK_CONNECT=system:playback_1,system:playback_2
/mnt/SDCARD/rustel/rustel play SCORE.strudel --watch --output jack \
  --allow-local-samples /mnt/SDCARD/picoterm/samples
```

`samples("local:")` in the score uses the Dirt-Samples on the card. This route
bypasses BrickCollider's limiter and LEVEL. To go through them, use
`SuperCollider:in_1,SuperCollider:in_2` and a synth that passes the inputs on, as
picoterm does (needs a BrickCollider that starts scsynth with `-i 2`, or `-i 8`
for all four pairs, `SuperCollider:in_1` to `in_8`).

## Measurements (48 kHz, governor `performance`)

The convolution reverb computes a 2048-frame tail hop inside one callback.
That takes about 11 ms on the Cortex-A53, so `.room()` glitches below 2048
frames. The same score with drums, bass and `room(0.3)`:

| Reverb | Output | Frames | Time | xruns | Peak DSP load |
|---|---|---|---|---|---|
| convolution | ALSA | 128 | 15 s | 87 | 406% |
| convolution | ALSA | 512 | 15 s | 94 | 277% |
| convolution | ALSA | 1024 | 15 s | 100 | 105% |
| convolution | ALSA | 2048 | 15 s | 0 | 55% |
| light | ALSA | 128 | 15 s | 0 | 25% |
| light | JACK, scsynth idle | 128x3 | about 15 s | 0 | 19% |
| light | JACK, four picoterm tracks | 128x3 | about 60 s | 1 | 19% |

In the last run JACK named SuperCollider, not Rustel, as the late client.
Long sessions and a heavy BrickCollider patch are not tested.

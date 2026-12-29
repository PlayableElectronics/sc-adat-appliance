# Rustel native JACK backend on `lab`

This repository carries patches for upstream Rustel v0.1.12, applied in
order. The first two:

- `patches/rustel/0001-native-jack-backend.patch` adds an opt-in native
  `rust-jack` client backend. It does not change CPAL or make Rustel open the
  RME directly. JACK remains the owner of the ALSA device.
- `patches/rustel/0002-csound-keep-plugins-loaded.patch` fixes a segfault when
  a Csound engine is destroyed. See [Csound status](#csound-status).

Later patches are described in [status](../status.md); 0008 makes Studio read `RUSTEL_ORBIT_OUTPUTS`;
0009 adds `RUSTEL_LIVE_HORIZON_MS`, how far ahead `rustel play` fixes its notes.

## Installed result

The verified executable is installed outside temporary directories at:

```text
~/.local/lib/rustel-jack/rustel
```

SHA-256: `0d77ac8b82139511731e44cf1b65ec6a11fe44b23d267920287625122faaf5a9`.
It is Rustel `0.1.12`, built from `tzfm/rustel` tag `v0.1.12` (revision
`c45948d9b151d356287cfd0995cd8ea1723c788b`) plus both patches, with
`device-audio,studio,jack-backend` enabled. The source checkout and its build
cache are at `~/src/rustel-recon` on the SSD. Do not keep them in `/tmp`: it is
a RAM-backed tmpfs, and the build cache alone filled it.

## Build

From a clean checkout of the pinned Rustel source:

```sh
git clone --branch v0.1.12 --depth 1 https://github.com/tzfm/rustel.git /tmp/rustel
git -C /tmp/rustel apply /path/to/sc-adat-appliance/patches/rustel/0001-native-jack-backend.patch
git -C /tmp/rustel apply /path/to/sc-adat-appliance/patches/rustel/0002-csound-keep-plugins-loaded.patch
cargo build --release -p rustel --no-default-features \
  --features device-audio,studio,jack-backend,midi,osc
```

The feature is deliberately opt-in. Existing CPAL builds are unchanged.
`midi` gives `--midi-clock-out` and the CC lanes that drive the AW2816, and `osc` carries a score's `awSetup`
message to `aw2816/awbridge.py`.
`scripts/build-rustel-jack` performs these steps and applies every patch in
`patches/rustel/` in name order.

## Csound status

`lab` has Debian's `libcsound64-6.0` version `6.18.1` installed; it reports
double-precision samples as required by Rustel. The launcher passes
`--allow-csound` for trusted scores. Csound scores work with patch 0002.

Cause of the earlier segfault: Csound loads every plugin in
`/usr/lib/x86_64-linux-gnu/csound/plugins64-6.0`. One of them, `libpy.so` from
`csound-plugins` (the Python opcodes), pulls in `libpython3.13`, which
registers a thread-exit destructor. `csoundDestroy` unloads the plugins, and
libpython goes with them. When Rustel's `csound` worker thread then exited,
glibc called the destructor in unmapped memory and the process crashed with
SIGSEGV. It happened whenever an engine was dropped: at the end of an export,
on a `--watch` reload that replaced the orchestra, and on stop. Orchestra
initialization itself was not at fault.

The patch marks every library loaded in the process `RTLD_NODELETE` just
before an engine is destroyed, so unloading the plugins leaves their code
mapped. It applies on Linux only and is not specific to Python, so any other
plugin with the same pattern is covered too. The upstream crate still has the
bug as of v0.1.12.

Verified on `lab` with the patched build:

- a minimal `.csound("triangle")` score and a custom `loadCSound` orchestra
  (`vco2`, `moogladder`) export with exit status 0 and non-silent audio, using
  the default plugin directory with `libpy.so` present;
- a live JACK run, with outputs left unconnected, survived start, two
  `--watch` orchestra reloads and stop;
- Rustel's own Csound integration tests (`rustel-runtime --test csound`) pass.

Without the patch, an alternative workaround is to point `OPCODE6DIR64` at a
copy of the plugin directory without `libpy.so`.

## Runtime commands

From an SSH shell on `lab`, start a score with:

```sh
~/projects/sc-adat-appliance/scripts/rustel-jack-start /path/to/score.strudel
```

The equivalent short command is `rustel-jack-start` when `~/.local/bin` is on
`PATH`. It runs:

```text
rustel play SCORE --output jack --audio-input jack --watch
```

The launcher also passes `--allow-csound` for trusted local scores. Studio
enables the same permission at startup.

The launcher first reuses a reachable JACK server. If none is running, it
starts the verified local configuration for the RME Digi9652: 48,000 Hz, 128
frames, 2 periods, 26 inputs, and 26 outputs. It never starts a second server
when `jack_lsp` can reach the existing one. JACK startup can be overridden with
`JACK_DEVICE`, `JACK_SAMPLE_RATE`, `JACK_PERIOD_FRAMES`, `JACK_PERIODS`,
`JACK_INPUTS`, and `JACK_OUTPUTS`.

By default it also maps `rustel:out_l/out_r` and `rustel:out_3`–`out_8` to
`system:playback_1`–`system:playback_8`, and maps `system:capture_1/2` to
`rustel:in_0/1`. Each destination is checked first; an existing connection is
left unchanged. Set `RUSTEL_JACK_AUTOCONNECT=0` to disable these mappings.

Stop Rustel from another SSH shell with:

```sh
~/projects/sc-adat-appliance/scripts/rustel-jack-stop
```

The stop command leaves JACK and the existing mixer/SuperCollider routing
alone. Rustel's log is `~/.local/state/rustel-jack/rustel.log`; a JACK server
started by the launcher logs to `~/.local/state/rustel-jack/jack.log`.

To open Rustel Studio without supplying a score, use the interactive command:

```sh
~/projects/sc-adat-appliance/scripts/rustel-jack-studio
```

It opens the last Studio set, or a new set if none exists, with JACK output and
input selected and applies the same safe default JACK mappings. Studio must run
in a foreground SSH terminal; use `Ctrl-C` to close it. The launcher keeps
Studio attached to the terminal while applying the JACK mappings in parallel.
A file or set folder
can optionally be supplied:

```sh
~/projects/sc-adat-appliance/scripts/rustel-jack-studio /path/to/set-or-score.strudel
```

## Actual JACK ports and connections

The running application reports these ports:

```text
rustel:out_l
rustel:out_r
rustel:out_3
rustel:out_4
rustel:out_5
rustel:out_6
rustel:out_7
rustel:out_8
rustel:in_0 ... rustel:in_15
```

For the stereo return and the first two input channels:

```sh
jack_connect rustel:out_l system:playback_1
jack_connect rustel:out_r system:playback_2
jack_connect system:capture_1 rustel:in_0
jack_connect system:capture_2 rustel:in_1
```

Inspect the live names and connections rather than relying on this example:

```sh
jack_lsp
jack_lsp -c
```

The input lane mapping remains Rustel's existing `in`, `in:1`, … semantics;
the current engine's documented 16-channel input limit is retained.

The first implementation keeps the existing stereo renderer and output
callback. It uses a preallocated JACK process state, the existing lock-free
input ring, and the existing orbit/ducking renderer. The JACK callback does not
allocate, perform I/O, or take a mutex. JACK must already be running; Rustel
uses `NO_START_SERVER` and will fail clearly if it is not. The launcher handles
the no-server case before invoking Rustel.

## Verification completed on `lab`

The installed binary was run against JACK2 1.9.22 and the RME Digi9652. JACK
reported 48,000 Hz and 128 frames and exposed all 26 physical capture and
playback ports. Rustel reported:

```text
Audio out jack · jack · 48000 Hz · 128 frames · 2.7 ms
Audio in jack - 16 channels; s("in") plays the first, in:1 the next
```

The actual Rustel ports are `rustel:out_l`, `rustel:out_r`, and
`rustel:out_3` through `rustel:out_8`. Rustel's main stereo mix is on
`out_l/out_r`; its existing orbit-pair routing uses pairs 1 through 3 on
`out_3/out_4`, `out_5/out_6`, and `out_7/out_8`. The process stayed active
during the timed test.
No physical listening test has been claimed: connect the return to the desired
mixer/SuperCollider destinations and listen to the RME outputs as the final
test. The earlier JACK log contains historical xrun lines from a prior
container run; the Rustel verification run itself did not report a backend
error.

## Output scope

The JACK adapter now requests eight output channels from Rustel's existing
live callback. This exposes the existing orbit-pair routing without changing
Rustel's DSP or score semantics. Pair 0 remains the main stereo mix; pairs 1,
2, and 3 are available as the three additional stereo JACK pairs. When all
orbits remain on pair 0, only `out_l/out_r` carry audio; the other six ports
stay silent until an orbit is assigned to pair 1, 2, or 3.

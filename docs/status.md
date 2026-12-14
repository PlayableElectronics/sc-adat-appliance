# Status

Last reviewed: 2026-12-10, against commit `6244735`.

This page is the short, current answer to "where are we?". Update it in the
same commit as the work that changes it. Details live in the linked documents.
[project-context.md](overview/project-context.md) was last updated
2026-09-24 and does not yet describe the October–December work below.

## Proven

| What | Evidence | Where |
|---|---|---|
| Buildroot PREEMPT_RT candidate boots on the Dell: Digi9652, JACK 48 kHz/128 frames, `scsynth` ready, zero startup xruns | Physical boot | [project-context.md](overview/project-context.md#proven-native-appliance-baseline) |
| Payload fallback (current, previous, factory, missing data) | QEMU tests | [project-context.md](overview/project-context.md#proven-native-appliance-baseline), [payload-workflow.md](platform/payload-workflow.md) |
| 16-route mixer topology in each direction; 30 s silent run with zero xruns | Physical topology test, commit `90107bf` | [project-context.md](overview/project-context.md#current-mixer-milestone), [mixer.md](audio/mixer.md) |
| RME clock: master mode, ADAT2 Lock Sync | Physical observation, 2026-09-24 | [project-context.md](overview/project-context.md#current-clock-and-signal-flow-investigation) |
| Rustel with native JACK backend and 8 outputs runs against the RME | Timed run on `lab`, no physical listening yet | [rustel-jack.md](audio/rustel-jack.md) |

## Open

- **Real sample flow through all 16 inputs and outputs** is not yet proven.
  Topology alone was tested.
- **ADAT1 input showed No Lock** (2026-09-24). Treat inputs 1–8 as unverified
  until resolved.
- **Stereo recording and group processing** are software-complete. Every
  physical acceptance item is still open. See
  [stereo-performance-recording.md](audio/stereo-performance-recording.md#physical-acceptance-tests-still-required).
- **Rustel**: needs a physical listening test on the RME outputs.
- **Native Rust live processor and AW2816 MIDI** are offline foundations, not
  yet integrated into a live path. See
  [live-processor](../live-processor/README.md).
- **Dyaxis**: the U17 application candidate failed with `Checksum Failed`
  twice. No further candidate is authorized. The next step is the powered-off
  continuity table, then a passive logic-analyzer capture. See
  [dyaxis/README.md](../dyaxis/README.md).
- **Slot promotion and rollback** are reserved interfaces only, with no
  implementation.

## Next

The agreed order is in
[project-context.md § Development order](overview/project-context.md#development-order-from-here).
The near-term items are:

1. Prove sample flow, terminal meters and safe per-output tone.
2. Deterministic RME clock status/set and boot-time verification.
3. The real 16-in/16-out physical test.

## Ready to pick up

- **PicoCalc sclang terminal for BrickCollider.** Phases 0–3 done: the
  PicoCalc plugs into the Brick, picoterm starts from BrickCollider's Tools
  launcher, and one-line Tidal-style tracks (`d1 bd ~ sd ~`) make live coding
  practical. The terminal is an MMBasic program on the stock PicoMite firmware,
  linked over the PicoCalc's mainboard USB-C (CH340), which the Brick's kernel
  supports. A persistent sclang fits next to the running BrickCollider with 0
  xruns. The bridge runs on `lab` and drives the Brick's own sclang over adb.
  The code is in `~/projects/picocalc-sclang-terminal` (local only for
  now). See
  [picocalc-sclang-terminal.md](roadmap/picocalc-sclang-terminal.md#findings).

## Recent work

| Date | Work |
|---|---|
| 2026-12-14 | Portable performance ecosystem direction; PicoCalc sclang terminal plan |
| 2026-12-10 | Knowledge base restructure; studio hardware inventory |
| 2026-12-01 | Rustel native JACK backend, eight outputs, Csound segfault fix |
| 2026-11-01 | Native Rust ADAT live summing processor; offline AW2816 MIDI foundation |
| 2026-10-02 | Stereo recording, group processing, kick ducking; recorder acceptance checks |
| 2026-09-27 | Authoritative mono/stereo source mapping; norns controller generated from mixer schema |
| 2026-09-26 | Production runtime boundary; performance realization engine; mixer control contract |

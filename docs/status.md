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
- **Rustel** is the center of operations (decision
  [2026-12-21](decisions/2026-12-21-rustel-center-of-operations.md)): scores
  are the live authority and drive the AW2816, which mixes. It runs on Debian
  against the host JACK and is played through the AW at the desk. The SC group
  mixer stays unwired. Scores set group bus processing (EQ and dynamics on
  each part's AW strip, `awSetup` `eq`/`dyn`, checked at the desk); quad output
  is planned on Rustel + AW. Long sessions record with `./lab rec`
  ([session-recorder.md](audio/session-recorder.md), tested on the host JACK).
  Whether the Buildroot image carries Rustel is open.
- **Native Rust live processor** is an offline foundation, not yet integrated
  into a live path. See [live-processor](../live-processor/README.md).
- **AW2816 control** (`./lab aw`, OSC bridge on 9216) works against the real
  mixer, tested on an empty test song. A Rustel score drives it through
  `aw2816/awbridge.py`, tested on the AW. Panel moves come back over OSC, tested
  at the desk. Its REMOTE B faders drive the appliance mixer's groups over OSC
  (tested against `mixerctl --no-node` only; the SC mixer is not on the live
  path) or a running score (tested at the desk). See
  [aw2816/README.md](../aw2816/README.md). AUTOMIX records and replays a score's mix pass
  (tested on the AW); the working procedure for agents is the
  [`aw2816` skill](../.claude/skills/aw2816/SKILL.md).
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

- **PicoCalc sclang terminal for BrickCollider.** Phases 0–3 done. The
  PicoCalc runs an MMBasic terminal on its stock PicoMite firmware and plugs
  into the Brick's second USB port (CH340). The bridge runs inside the Brick's
  sclang, BrickCollider's Tools launcher starts it, and one-line Tidal-style
  tracks (`d1 bd ~ sd ~`) make live coding practical. 0 xruns next to the
  running BrickCollider. Code:
  [reverbrick/picocalc-sclang-terminal](https://github.com/reverbrick/picocalc-sclang-terminal).
  Plan and findings:
  [picocalc-sclang-terminal.md](roadmap/picocalc-sclang-terminal.md#findings).

## Recent work

| Date | Work |
|---|---|
| 2026-12-30 | Rustel with patches 0001-0010 installed on `lab` (`~/.local/lib/rustel-jack/rustel`, the one before = `rustel.pre-clockhold`); its source compared with the patches, no difference. Sync test with the AW: one lock in the silent start, held 15 s until the AW stopped. No full take with the installed build yet. AW skill: mixdown into the lab, MidiLink missing from USB. |
| 2026-12-29 | AW bridge `--no-start`: forwards a score's moves when Rustel follows the AW (it sends no Start; before, every move was dropped silently). 75 unit tests pass; kick/sub entry measured on `lab`. Rustel patch 0010: `RUSTEL_CLOCK_HOLD=<bpm>` holds the tempo after the first lock, without corrections; 10 clock tests pass, used for all glass-tide takes from a local build. NOT installed to `~/.local/lib/rustel-jack` yet. AW skill: lessons from the glass-tide takes. |
| 2026-12-29 | Rustel patch 0008: Studio reads `RUSTEL_ORBIT_OUTPUTS` like `rustel play`, so a score keeps its ADAT channels in Studio. Used by audio-study's `live/lab/play --studio` and `screen.sh` (Studio on a 400x1280 touch screen, started with `lab`). Installed on `lab`; service start tested from JACK stopped, not yet with a reboot |
| 2026-12-29 | Rustel patch 0009: `RUSTEL_LIVE_HORIZON_MS` (20-2000) sets how far ahead `rustel play` fixes its notes (default 500). On the Brick 80 ms with 512 frames brings a knob to the sound in ~0.13 s instead of ~0.6 s. Used by audio-study's `conductor/brick-stage.sh`; installed on `lab` too, where its `live/lab/stage` sets 80 ms (measured 0.49 s -> 0.09 s). While a changed score is swapped in, the default is used until it sounds; without that the change was refused and came seconds late. |
| 2026-12-28 | `./lab ready`: one look at the whole studio before playing (`studio/ready.py`). Starts JACK (512 frames), sets up the Typhon's USB, checks AW MIDI and ADAT, feedback wiring, other gear and disk, ends with READY or what is missing. Tested on `lab`, JACK stopped and the AW port in use included; not yet with the AW off or after a cold start. The AW's MIDI port is now found by card name |
| 2026-12-28 | `./lab ready` no longer calls synths on the AW's analog inputs 3-8 feedback when they are wired to the Roland; the Roland's own return (analog 1/2) and unknown sources still fail. Seen on the real setup with the Typhon and Analog Keys; tests in `studio/test_ready.py`. |
| 2026-12-26 | AW2816 `route()` also takes tracks to buses (332-347) and stereo (352/353) and effect returns to stereo (355); used for a full mix through an analog desk (tracks -> buses -> ADAT -> desk -> tracks 9/10) with automix and tape-printed pads. Procedure in the `aw2816` skill |
| 2026-12-23 | AW2816 connection: measured waits instead of fixed ones (locate + arm + record 0.5 s), confirmed transport, punch in (auto and MMC), take undo/redo, external effects on AUX 1-4, an MCP server (`./lab aw mcp`), and a camera view that always shows the blinking cursor. Not yet tried: a real effect box, and a full score pass with the shorter waits |
| 2026-12-23 | tides mixed on the AW: EQ, dynamics, automix with sends (scene 11, four checked passes); `aw_save_song` presses ENTER only on the Song List page |
| 2026-12-21 | AW2816 measured address map (camera + MIDI); control library, `./lab aw` CLI and OSC bridge |
| 2026-12-21 | AW2816 driven from a Rustel score: `awbridge.py` (CC moves within ~2 ms of the audio, checked setup over OSC) |
| 2026-12-21 | AW2816 map finished (bus masters, monitor ON, compander, effect details by camera); panel moves come back over OSC (CC, bit and byte formats decoded) |
| 2026-12-21 | Panel move log and undo: awbridge.py logs every AW panel move, named and timed by bar; `./lab aw undo [N\|play]` takes moves back |
| 2026-12-22 | AW effect returns routed to buses (348/349), live tweaks through the bridge; tape prints to a 4-track from OMNI OUT 1-4 |
| 2026-12-22 | Rustel follows the AW2816 recorder: the AW's MIDI clock passes through `awbridge.py` to "AW Surface", Rustel patch 0006 follows its position from Start; MMC transport and recorder inputs as live tweaks. Record pass and overdub pass line up within 1.7 ms |
| 2026-12-22 | AW2816 track channels from a score: dynamics (922 + 8 x index), EQ/DYN ON (479/917 + 1 for mon9-16, + 2 for mon1-8), pans (356 + index), track pairs (1306); setups with `tracks` and `recin`, dry recording inputs, lanes on MIDI ch 15. First 16-track piece (rick-16) |
| 2026-12-22 | Rustel patch 0007: MIDI Song Position, so Rustel follows the AW recorder started mid-song (SPP + Continue); tides-16 recorded at AW bar 141, kick within 0.4 ms of the grid |
| 2026-12-22 | AW2816 AUTOMIX driven end to end by key remote + camera: a score's mix pass recorded as automix (faders/sends, then pans), verified by playback; procedure in the `aw2816` skill (`.claude/skills/aw2816/SKILL.md`) |
| 2026-12-22 | AW2816 bridge setups as a batch (one read, changed writes only, one checking re-read: ~2x faster) and panel keys through the bridge (`/aw/key`). An MTC-slave test froze the AW and lost the unsaved song; tides rebuilt and the song is saved after every step (`~/aw2816/awsave.py`). MTC slave dropped |
| 2026-12-23 | Rustel stays in sync with recorded tracks: the AW sends Song Position only on locate/stop, never with Continue, so the bridge resends the last position before each Continue (`position_relay`; four starts within 1 ms of each other). tides 0-Coast and Ensemble Oscillator overdubs on tracks 9-12, drone shaped by automix |
| 2026-12-22 | `rustel-jack-start`/`-studio` start JACK realtime (`-R -P70`, was `-r`): a full 4-minute print went from 1-4 xruns to none |
| 2026-12-21 | Group bus processing from the score: EQ and dynamics per AW strip through `awSetup` (stereo pairs share a dynamics type) |
| 2026-12-21 | `./lab rec`: segmented session recorder on the host JACK (Rustel + AW) |
| 2026-12-21 | Decision: Rustel is the center of operations; the SC group mixer stays unwired |
| 2026-12-21 | AW2816 REMOTE B as a control surface: faders/ON keys drive the appliance mixer groups or a Rustel score (`awsurface.py`, ALSA port "AW Surface") |
| 2026-12-14 | Portable performance ecosystem direction; PicoCalc sclang terminal plan |
| 2026-12-10 | Knowledge base restructure; studio hardware inventory |
| 2026-12-01 | Rustel native JACK backend, eight outputs, Csound segfault fix |
| 2026-11-01 | Native Rust ADAT live summing processor; offline AW2816 MIDI foundation |
| 2026-10-02 | Stereo recording, group processing, kick ducking; recorder acceptance checks |
| 2026-09-27 | Authoritative mono/stereo source mapping; norns controller generated from mixer schema |
| 2026-09-26 | Production runtime boundary; performance realization engine; mixer control contract |

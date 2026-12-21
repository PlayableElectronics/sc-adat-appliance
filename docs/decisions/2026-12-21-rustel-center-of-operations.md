# Rustel is the center of operations

Date: 2026-12-21

Status: agreed

## Context

The 2026-09-16 control decision made headless `sclang` the authoritative mixer-control and automation engine on top
of `scsynth`, and the 2026-09-26 runtime boundary made SuperCollider the sole live authority. Neither was built
past the group mixer harness (`mixer/`, `./lab mixer`), which runs `scsynth` in Docker with its own JACK.

Since then the live work has run on Rustel (`scripts/rustel-jack-*`, host JACK on the RME) and the Yamaha AW2816
over ADAT1 and USB-MIDI (`aw2816/`):

- Rustel scores make the music and hold the arrangement.
- A score sets the AW up (`awSetup` through `awbridge.py`) and drives its faders, sends, pans and effect throws as
  timed CCs, within about 2 ms of the audio. Scenes live in the score, not in mixer or AW scene memory.
- The AW mixes (faders, EQ, dynamics, effects) and reports panel moves back.
- The AW's REMOTE B faders and ON keys reach a running score (`midin('AW Surface')`): live control, an 8-step
  sequencer. Tested at the desk.
- Rustel ducks without pumping (`duckorbit`); takes and stems are recorded from JACK.

The user is very satisfied with Rustel and expects it to become the center of operations for the appliance.

## Decision

- Rustel scores are the live authority: music, arrangement, mix automation and AW setup. The AW2816 is the mixer
  and control surface.
- Rustel and the AW tools run on Debian against the host JACK.
- The SuperCollider group mixer is not wired to the AW or to Rustel. Making it share Rustel's JACK was started and
  dropped on 2026-12-21 (it would also have needed loop-free ADAT1 routing, since ADAT1 carries Rustel into the AW
  and the AW's slot outputs back).
- Whether the Buildroot release image should carry Rustel is open, to be decided later.

This supersedes the 2026-09-16 control decision and the 2026-09-26 runtime boundary for the live path.

## Consequences

- `mixer/`, `./lab mixer`, `./lab mixer-quad` and the `--mixer` target of `awosc.py` stay as they are, unused by
  the live path; nothing is removed.
- What the SC mixer was to add moves to Rustel + AW:
  - Group bus processing: each orbit reaches its own AW input strip over ADAT, with the AW's dynamics, EQ, delay
    and effects; Rustel adds per-orbit ducking, fader and DJ filter. Scores set the strips' EQ and dynamics through
    `awSetup` (built 2026-12-21, aw2816/README.md "Group bus processing").
    Rustel's VST3 bus plugins would need the `vst` build feature and installed plugins (neither is there now).
  - Quad output: the AW's buses 1-4 on OMNI OUT 1-4, positions set from the score (a prelude helper with the
    equal-power law of the SC quad mixer, an `awSetup` option for the routing). Needs speakers on OMNI 1-4.
  - Managed recorder: built 2026-12-21 as `./lab rec` ([session-recorder.md](../audio/session-recorder.md)),
    `jack_rec` segments with the disk rule of `mixer/recorder_policy.py`.
- The Buildroot appliance (scsynth in slots A/B) is no longer the live instrument until the image question is
  decided. Slot, GRUB and release rules in AGENTS.md are unchanged.
- New live features go into Rustel scores, the lab prelude and `aw2816/`, not into `sclang`.

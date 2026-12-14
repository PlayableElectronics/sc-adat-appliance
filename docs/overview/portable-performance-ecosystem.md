# Portable performance ecosystem: appliance, Brick, and norns

Date: 2026-12-14

Status: exploratory architecture / direction to preserve. This document records
ideas for coordinated future work; it does not authorize implementation or
override existing production contracts.

## Purpose

The SC-ADAT appliance, TrimUI Brick running BrickCollider, and monome norns
should develop as one musical ecosystem rather than as unrelated instruments.
A performance should be able to originate on a small portable instrument, grow
into a full studio composition, and be reduced or adapted for another portable
target without losing its musical identity.

The central idea is:

**One musical performance, with multiple realizations for different machines
and hardware configurations.**

The appliance remains the sample laboratory, full SuperCollider workstation,
storage and development host. Brick is the portable performance instrument and
sketchpad. norns is a second, independent portable SuperCollider instrument,
not merely a tape accessory.

This direction complements (but does not replace) the existing contracts in
`performance-realization-engine.md`, `architecture.md`, and the sample/payload
workflow documents.

## Roles of the three systems

### SC-ADAT appliance — workshop, full realization, and library

The appliance is the place for work that benefits from its storage, CPU,
multichannel I/O and full SuperCollider environment:

- sample preparation, editing, analysis, recording, resampling and library
  construction;
- multisample banks, including dry, tape, IR, hardware and synth captures;
- metadata: names, root notes, velocity layers, loop points, cue points and
  provenance;
- offline beat/onset analysis and other expensive processing;
- full SuperCollider performances, custom SynthDefs, patterns, effects and
  multichannel routing;
- full recording, rehearsal, rendering and virtual soundcheck;
- building, validating and packaging target-specific performances;
- hosting virtual development/test environments for Brick and norns;
- providing Claude or another coding agent with controlled MCP access to
  inspect, test, transform and package projects.

Audio files and generated sample libraries should remain on the appliance or
server-side storage. Do not make the Mac the audio-file workspace; its disk
space is constrained. Portable devices receive only the resources required by
their performance packages.

### TrimUI Brick + BrickCollider — portable instrument and sketchpad

Brick is the portable performance target and a place where musical ideas can
originate.

User-confirmed current state:

- BrickCollider has successfully run SuperCollider's audio engine on Brick.
- It is a successful live-performance/audio-engine project and is intended to
  coordinate modular gear, MIDI devices and SP-404MK2.
- BrickCollider currently lacks `sclang`. Do not conflate `scsynth` (the audio
  server) with `sclang` (the SuperCollider language interpreter).
  *Note (2026-12-14):* BrickCollider does bundle a headless `sclang` 3.11.2,
  but only to compile `.scd` patches on demand. What it lacks is an
  interactive `sclang`. See
  [picocalc-sclang-terminal.md](../roadmap/picocalc-sclang-terminal.md).
- Do not assume arbitrary SuperCollider source can currently be evaluated on
  Brick.
- Do not make porting Rustel to Brick the default plan; BrickCollider is the
  current portable centre.

Brick's musical role:

- live patterns, sequencing, sample playback and lightweight synthesis;
- MIDI clock, notes and CC; OSC communication where useful;
- NerdSEQ and modular coordination;
- SP-404MK2 integration and resampling workflows;
- tracker-based sketching and arranging, including ChooChooTracker and
  potentially Grampus;
- performance controls and immediate interaction on the handheld.

A future livecoding interface for Brick remains an open design problem. Options
include adding a viable `sclang` runtime, a compact portable pattern language,
or a compiled/interpreted portable performance representation. Investigate
feasibility before choosing. A small compatible runtime may be more practical
than trying to make every part of full SuperCollider available.

### monome norns — independent portable SuperCollider instrument

norns should be treated as a small but capable computer in its own right. It is
Raspberry Pi 4-based and has a SuperCollider language/audio environment
(`sclang` + `scsynth`), Lua scripting and a physical interface.

Potential roles:

- run native SuperCollider synth engines and patterns;
- serve as a tactile standalone instrument with its own keys and encoders;
- run Softcut-based tape, looping, resampling, overdubbing and playback
  instruments;
- record and transform performances;
- exchange MIDI, clock and OSC with Brick, modular gear and the appliance;
- run target-specific interpretations of shared performance material.

Do not reduce norns to a remote controller or tape deck. Its local SuperCollider
runtime and physical interface make it a distinct execution target. Shared
SuperCollider engines or musical logic may be reused, with different Lua/UI
control layers and hardware mappings.

## Performance as a portable musical document

A performance should be more than a collection of audio files or a device
snapshot. It should describe musical intent and its dependencies:

- parts, patterns, notes, rhythms, probabilities and variations;
- arrangement, sections, transitions and cues;
- tempo/clock assumptions and optional timing maps;
- instrument roles and sound-generation methods;
- sample references and playback instructions;
- MIDI/OSC destinations and external instrument references;
- modular/CV mappings and hardware requirements;
- target-specific substitutions and resource budgets;
- provenance, versions and links to source projects.

The authored source may contain SuperCollider code, including patterns,
SynthDefs, sample references and descriptions of external instruments. Keep
that source human-readable and versioned.

A portable intermediate representation (provisional name: **Performance IR**)
could describe the subset of musical intent that can be translated reliably.
It is not intended to replace SuperCollider or to represent every possible
arbitrary sclang program.

A practical package might contain:

```text
PerformanceName/
  performance.scd          # authored SuperCollider source
  manifest.json             # parts, dependencies, targets, versions
  performance-ir/           # portable structured representation
  patterns/
  synthdefs/
  mappings/
    appliance/
    brick/
    norns/
  resources/
    samples/                # packaged subset or stable library references
    beatmaps/
  source-projects/
    choochoo/               # original tracker project, if applicable
    grampus/
  builds/
    appliance/
    brick/
    norns/
```

This is illustrative, not a finalized schema. Keep original source projects and
the authored composition. Generated target builds must not overwrite them.

### One composition, different realizations

The same musical part may be realized differently on each target:

| Musical intent | Appliance | Brick | norns |
| --- | --- | --- | --- |
| Bass | Full SC synth or external hardware | MIDI to modular / lightweight synth | norns SC engine |
| Drums | Multichannel samples and processing | Selected samples / SP-404 / MIDI | Local samples / Softcut |
| Texture | Granular and multichannel SC | Lightweight player or synth | Softcut or SC engine |
| Effects | Full SC and hardware inserts | Lightweight FX / external pedals | Local SC / Softcut |
| Modular part | Hardware routing and control | NerdSEQ / MIDI / CV path | MIDI / crow / OSC where available |
| Tape material | Preparation, analysis and archival | Selected clips | Softcut playback and manipulation |

Target builds need not sound identical. They should preserve the composition's
musical identity: pattern relationships, notes, rhythmic intent, sections,
transitions and meaningful controls.

### Portable API and compilation boundary

Arbitrary SuperCollider code is not generally translatable into another
runtime. It can contain arbitrary language constructs, custom classes,
side-effects, dynamic state and target-specific DSP.

A portable subset/API should therefore identify explicit concepts such as:

- `Part`, `Pattern`, `Instrument`, `Sample`, `Section`, `Cue`;
- musical timing and event streams;
- named parameters and bounded modulation;
- external MIDI/OSC/CV destinations;
- target capabilities and substitutions.

The appliance can initially compile or export these declared portable parts
into a BrickCollider-compatible format. Later, BrickCollider may gain a small
runtime for that representation so patterns can be modified on-device without
requiring full `sclang`.

Keep appliance-only or target-specific code as explicit extensions. Report
unsupported parts during export; never silently drop them or pretend arbitrary
SuperCollider can be converted.

## Virtual Brick and virtual norns on the appliance

The appliance's writable Debian/workshop environment could host virtual
development and test instances of the portable targets. This would give Claude
a reproducible place to inspect applications, operate interfaces, run tests,
capture output and prepare deployment packages.

### Virtual Brick

The goal is to reproduce the Brick software experience and interfaces, not
necessarily to emulate every detail of the A133P hardware from day one.

Investigate in this order:

1. Native Linux builds of BrickCollider and tracker applications on the
   appliance, with a virtual screen, controls, audio and MIDI endpoints.
2. A shared virtual filesystem for projects, sample resources and performance
   packages.
3. Automated screen capture and scripted button/keyboard/control input.
4. ARM user-mode emulation (for example QEMU with a compatible ARM root
   filesystem) to test actual Brick-target binaries where useful.
5. More complete system emulation only if a concrete test requires it.

A native host build is a development analogue, not proof of identical behaviour
on physical Brick hardware. QEMU user-mode execution is not a full hardware
emulator. Physical deployment tests remain necessary for audio, timing, USB,
MIDI and device-specific behaviour.

### Virtual norns

Investigate whether the norns software stack and scripts can run in a desktop
Linux environment on the appliance. Prefer a native desktop/test build over
emulating an entire Raspberry Pi when it gives equivalent coverage.

Test the actual norns SuperCollider engine, Lua scripts, OSC/MIDI interfaces,
Softcut behaviour and UI assumptions. A virtual norns is a development target,
not proof of physical audio/timing behaviour on the Pi 4.

### Claude / MCP access

Expose narrow, auditable operations rather than unrestricted agent access to
the virtual machines. Candidate operations:

- list and inspect projects and package manifests;
- launch/stop a named application;
- capture screen and logs;
- send bounded virtual button/keyboard events;
- connect/disconnect virtual MIDI and OSC endpoints;
- run a named performance or test;
- capture virtual audio for comparison;
- inspect tracker patterns and sample dependencies;
- build and validate a target package;
- deploy a selected package to a connected physical Brick or norns.

Require explicit target selection and show what will be overwritten before
deployment. Keep physical-device writes separate from virtual testing. Record
source revision, build identity and test result with every package.

## Tracker sketches expanded into performances

Portable tracker applications should be composition entry points, not dead-end
formats.

A possible workflow:

1. Start a sketch on physical Brick in ChooChooTracker or another tracker.
2. Preserve and transfer the original project to appliance storage.
3. Import the native project into a structured musical representation.
4. Retain original patterns, instruments, sample references, tempo and
   arrangement as source material.
5. Expand it with SuperCollider: additional layers, generative patterns,
   transitions, synthesis, effects, external instruments and modular control.
6. Run the full performance on the appliance.
7. Produce a portable Brick version and, where useful, a norns version.
8. Test in virtual targets, then deploy to physical hardware.
9. Allow later Brick edits to return to the project as a new revision, without
   silently overwriting the expanded composition.

ChooChooTracker and Grampus need separate importers. Prefer parsing their native
project formats when possible; MIDI/WAV exports can be useful interchange or
fallback formats but may lose tracker-specific structure, instrument mappings,
effects, pattern semantics or tempo detail.

The importer should report what it understood, what it could not preserve and
what needs a user decision. Never claim lossless conversion without tests.

## Tape, beat maps and expressive timing

A recording may contain intentional tempo variation, human timing, tape drift
or dub-style push/pull. The musical system should be able to preserve that feel
instead of always forcing every recording onto a rigid fixed BPM.

Offline analysis on the appliance could produce a sidecar beat map containing:

- beat timestamps and estimated bar positions;
- onset/transient positions;
- local tempo estimates;
- confidence and ambiguous regions;
- cue points and suggested loop regions;
- optional manual corrections and provenance.

Keep original audio and raw event/clock recordings unchanged. A derived beat map
is an additional interpretation, not a replacement for the source.

Possible modes:

- **Audio/tape-led:** play a reference recording at its original speed and
  derive timing events for Brick, norns, modular sequencers or MIDI followers.
- **Performance-led:** Brick or modular system is the selected clock master.
- **Free/independent:** devices run independently or synchronize only at
  explicit points.

A custom beat-map follower may need to schedule clock pulses from beat
timestamps rather than simply set a constant BPM. MIDI Clock is 24 pulses per
quarter note; actual external devices may smooth, quantize or otherwise respond
differently to changing pulse intervals. Test NerdSEQ, SP-404MK2 and other
followers separately.

**Important boundary:** this tape-led clock idea is exploratory. The existing
appliance production contract in `performance-realization-engine.md` declares
the modular system as the initial live clock master and the appliance as
follower/recorder; it forbids silent clock repair or automatic master failover.
Do not change that established contract implicitly. A tape-led master must be a
separately selected, explicitly designed and rehearsed mode with its own
validation and safety behaviour.

norns is a particularly interesting tape instrument because it is a Raspberry
Pi 4 SuperCollider platform with Softcut and physical controls. It can host
independent tape/looping instruments and may either follow an external clock or
participate in a separately designed tape-led mode. BrickCollider can also
become a playback/clock-following target as its capabilities develop.

## Development approach and order

Treat this as a direction and a set of testable hypotheses, not a demand to
build every component immediately.

Suggested order:

1. Preserve this architecture and keep existing appliance production and
   storage contracts intact.
2. Document BrickCollider's actual current interfaces and test its existing
   pattern/MIDI/OSC capabilities. Do not assume `sclang` is present.
3. Define a tiny Performance IR example for a few parts, patterns, sample
   references and external MIDI instruments.
4. Import one real ChooChooTracker project and compare the import against the
   original project and playback.
5. Build a minimal native virtual Brick environment on Debian; add MCP
   operations for screen, controls, launch, inspect and test.
6. Export the example performance to BrickCollider's currently supported
   interfaces and test on the physical Brick.
7. Run a small shared SuperCollider engine or performance component on norns;
   add a target mapping and test on the physical norns.
8. Investigate native virtual norns testing.
9. Add a Grampus importer after its format and semantics have been inspected.
10. Add offline beat-map analysis and test a tape-led clock prototype without
    changing the existing default clock policy.
11. Expand the portable API only when a real composition exposes a need.

At every stage, preserve a known-working portable performance and the original
source project. Prefer small end-to-end proofs over broad abstractions.

## Explicit non-goals and cautions

- Do not make Brick depend on the appliance for ordinary portable performance.
- Do not make norns a mere controller or assume it must be subordinate to Brick.
- Do not duplicate the full appliance sample library on portable devices.
- Do not move audio-file workflows onto the Mac.
- Do not assume BrickCollider has `sclang`; it currently does not.
- Do not assume a full Brick hardware emulator is immediately practical or
  necessary.
- Do not promise arbitrary SuperCollider-to-Brick/norns conversion.
- Do not discard native tracker projects after importing them.
- Do not silently change clock authority or alter the existing appliance
  production clock contract.
- Do not treat exploratory ideas in this document as implemented features.

## Relationship to existing documents

- `docs/performance-realization-engine.md` — established appliance live
  performance, clock, recording and song-program contract.
- `docs/project-context.md` — canonical appliance and hardware handoff.
- `docs/instrument-ideas.md` — experimental distributed instrument, feedback,
  looping and norns ideas.
- `docs/payload-workflow.md` — existing compiled payload and storage workflow.
- `docs/architecture.md` — appliance production runtime and safety boundary.

This document adds the cross-device composition, virtual-target and portable
performance direction. It does not supersede those focused contracts.

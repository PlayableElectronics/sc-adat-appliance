# Knowledge map

This is the entry point for everything known about the SC-ADAT appliance.
Humans and coding agents start here. Each document lives in exactly one topic
folder. When documents disagree, see [Which document wins](#which-document-wins).

## Start here

| Read | For |
|---|---|
| [status.md](status.md) | What works, what is open, and what is next. Short and kept current. |
| [overview/project-context.md](overview/project-context.md) | The long handoff: purpose, hardware, OS model, storage, development order. |
| [overview/architecture.md](overview/architecture.md) | The production runtime boundary and the Debian/container/Buildroot split. |
| [overview/performance-realization-engine.md](overview/performance-realization-engine.md) | Product direction: role-based, deterministic song programs. |
| [related-repos.md](related-repos.md) | Other repositories that belong to this system. |
| [inventory/studio-hardware-inventory.md](inventory/studio-hardware-inventory.md) | The gear on hand. Check it before suggesting anything new to buy. |
| [../AGENTS.md](../AGENTS.md) | Safety rules and the boundaries every agent must respect. |

## Topics

### `overview/`: what the system is
- [project-context.md](overview/project-context.md): canonical high-level handoff
- [architecture.md](overview/architecture.md): production runtime boundary, machine identities, build/boot flow
- [performance-realization-engine.md](overview/performance-realization-engine.md): four-layer product model
- [portable-performance-ecosystem.md](overview/portable-performance-ecosystem.md): the appliance, the Brick running BrickCollider, and norns as one ecosystem (exploratory, 2026-12-14)

### `decisions/`: agreed decisions
- [README.md](decisions/README.md): index of every decision, including those recorded inside other docs
- [2026-12-21-rustel-center-of-operations.md](decisions/2026-12-21-rustel-center-of-operations.md): Rustel scores are the live authority, the AW2816 mixes
- [sc-adat-control-architecture-decision.md](decisions/sc-adat-control-architecture-decision.md): native SuperCollider control and automation (superseded)

### `platform/`: OS, builds, deployment, real-time
- [container-build.md](platform/container-build.md): containerized build laboratory
- [native-candidate-deployment.md](platform/native-candidate-deployment.md): candidate staging and the one-shot GRUB gate
- [candidate-1-postmortem.md](platform/candidate-1-postmortem.md): why the first candidate booted black, and the fixes
- [release-manifest.md](platform/release-manifest.md): what every release must carry
- [payload-workflow.md](platform/payload-workflow.md): compiled SuperCollider payloads on the shared data partition
- [realtime.md](platform/realtime.md): real-time strategy and measurement rules

### `hardware/`: the Dell, the RME and physical tests
- [hardware-baseline.md](hardware/hardware-baseline.md): verified reusable hardware facts
- [adat-output-testing.md](hardware/adat-output-testing.md): real ADAT output testing
- [test-plan.md](hardware/test-plan.md): initial hardware test plan

### `audio/`: live audio engines
- [mixer.md](audio/mixer.md): authoritative sources and stereo/quad group mixers
- [stereo-performance-recording.md](audio/stereo-performance-recording.md): stereo performance, recording and open acceptance tests
- [rustel-jack.md](audio/rustel-jack.md): Rustel native JACK backend and Csound fix
- [session-recorder.md](audio/session-recorder.md): `./lab rec`, long segmented recordings on the host JACK
- [../live-processor/README.md](../live-processor/README.md): native Rust 8-in/2-out live processor
- [../live-processor/aw2816/README.md](../live-processor/aw2816/README.md): Yamaha AW2816 MIDI foundation
- [../aw2816/README.md](../aw2816/README.md): AW2816 control library, `./lab aw` CLI and OSC bridge (tested on hardware)
- [../.claude/skills/aw2816/SKILL.md](../.claude/skills/aw2816/SKILL.md): agent skill: driving the AW2816 end to end (keys, camera, MMC, recorder passes, scenes, AUTOMIX)
- [../live-processor/aw2816/AUTOMATION.md](../live-processor/aw2816/AUTOMATION.md): AW2816 architecture, ADAT link, every MIDI control layer, gaps and the plan to automate it fully (research, untested)

### `control/`: control surfaces and OSC
- [chataigne-integration.md](control/chataigne-integration.md): Chataigne as an optional external controller
- [../control/chataigne/README.md](../control/chataigne/README.md): the Chataigne project itself
- [../control/norns/README.md](../control/norns/README.md): norns OSC controller
- The mixer control contract is [`control/mixer-control-contract.json`](../control/mixer-control-contract.json).

### `inventory/`: what is owned
- [studio-hardware-inventory.md](inventory/studio-hardware-inventory.md): music gear, mixers, interfaces, outboard and studio notes. A working list from ChatGPT conversations, not yet verified.
- An electronics inventory (MCUs, dev boards, FPGAs, Daisies, modules) is planned and goes here too.

### `roadmap/`: future milestones and ideas
- [milestone-live-console-and-offline-mix-analysis.md](roadmap/milestone-live-console-and-offline-mix-analysis.md)
- [milestone-virtual-dyaxis-control-surface.md](roadmap/milestone-virtual-dyaxis-control-surface.md)
- [instrument-ideas.md](roadmap/instrument-ideas.md): experimental directions, not requirements
- [picocalc-sclang-terminal.md](roadmap/picocalc-sclang-terminal.md): PicoCalc as an sclang terminal for BrickCollider. **Ready to pick up.**

### Outside `docs/`
These areas keep their own documentation next to their code:

| Area | Entry point |
|---|---|
| Studer Dyaxis reverse engineering | [../dyaxis/README.md](../dyaxis/README.md) |
| Build containers | [../containers/README.md](../containers/README.md) |
| SuperCollider tests | [../supercollider/tests/README.md](../supercollider/tests/README.md) |
| Agent tools evaluated for development | [../agent-tools/README.md](../agent-tools/README.md) |

## Which document wins

1. Verified hardware evidence on the target machine.
2. The most recent focused decision record (see [decisions/](decisions/README.md)).
3. The focused topic document for that area.
4. [status.md](status.md), then [project-context.md](overview/project-context.md).

When you notice a conflict, fix the older document or mark it superseded. Don't
leave both versions standing.

## Adding knowledge

- **New topic document**: put it in the matching folder, add one line to this
  map, and link it from related documents. Use lowercase-hyphenated file names.
- **New decision**: create `decisions/YYYY-MM-DD-short-name.md` with Date,
  Status (`proposed`, `agreed`, `superseded by …`), Context, Decision and
  Consequences, then add it to the [decisions index](decisions/README.md).
- **Status change**: update [status.md](status.md) in the same commit as the
  work that changed it.
- **Related repository**: add a row to [related-repos.md](related-repos.md).
- **Evidence**: record dates, commits, checksums and whether something was
  physically verified or only software-tested. Never claim a physical result
  that has not been observed.
- **New topic folder**: only when at least two documents need it. Add it to this
  map.
- Keep machine identifiers, private keys, recordings and generated reports out
  of Git (see [../AGENTS.md](../AGENTS.md)).

Two scripts check document content by path:
`scripts/test-tone-test` reads `hardware/adat-output-testing.md`, and
`scripts/test-data-partition` reads `platform/payload-workflow.md`. Update them
if you move those files.

# Decisions

Each agreed decision is listed once here, newest first. New decisions go in
this folder as `YYYY-MM-DD-short-name.md` with Date, Status, Context, Decision
and Consequences. Older decisions recorded inside topic documents are linked
where they live.

| Date | Decision | Status | Record |
|---|---|---|---|
| 2026-12-21 | Rustel is the center of operations: scores are the live authority, the AW2816 mixes and is the surface. The SC group mixer stays unwired; its bus processing, quad and recorder move to Rustel + AW; Rustel in the Buildroot image is open. | agreed | [2026-12-21-rustel-center-of-operations.md](2026-12-21-rustel-center-of-operations.md) |
| 2026-09-26 | Production runtime boundary: SuperCollider is the sole live authority. Normal stereo needs no Python, Chataigne, Mac, web UI or network. | superseded for the live path by 2026-12-21 | [architecture.md](../overview/architecture.md#production-runtime-boundary--architectural-decision) |
| 2026-09-26 | Role-based performance realization engine, not a console clone | agreed | [performance-realization-engine.md](../overview/performance-realization-engine.md) |
| 2026-09-16 | Native SuperCollider control and automation; no separate OSC sequencer | superseded by 2026-12-21 | [sc-adat-control-architecture-decision.md](sc-adat-control-architecture-decision.md) |
| 2026-09-16 | Debian workshop + pinned Buildroot release + immutable A/B slots booted by GRUB | agreed | [../../AGENTS.md](../../AGENTS.md), [architecture.md](../overview/architecture.md) |
| 2026-09-16 | Candidate boots use a one-shot GRUB entry; Debian stays the saved default | agreed | [native-candidate-deployment.md](../platform/native-candidate-deployment.md) |

# CLAUDE.md

The shared rules for every coding agent live in AGENTS.md and are imported
here, so Claude Code and Codex follow the same instructions:

@AGENTS.md

## For Claude Code

- Begin with `docs/README.md` (the knowledge map) and `docs/status.md`.
- Use `./lab` for repository workflows. Use `./lab doctor --json` and
  `./lab status --json` for machine-readable state.
- The Buildroot appliance has no toolchain or agent. Claude runs on the writable
  Debian host and manages the appliance from there.
- Never run disk, GRUB, partition or slot operations unless the user has
  explicitly approved the exact command after seeing the resolved devices.
  This applies even when a permission mode would allow it.

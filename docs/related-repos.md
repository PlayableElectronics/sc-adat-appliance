# Related repositories

This repository is the central knowledge base for the SC-ADAT system. Other
repositories that are part of the system are registered here, so a human or
agent can find them from one place.

When you add a repository, give it a row, say how it relates, and link the
documents here that depend on it. Keep design knowledge that spans
repositories in this repository's `docs/`. Keep knowledge specific to one
repository in that repository.

## Owned repositories

| Repository | Role in the system | Interface to this repo | Docs here |
|---|---|---|---|
| [PlayableElectronics/sc-adat-appliance](https://github.com/PlayableElectronics/sc-adat-appliance) | This repo: central knowledge base, appliance OS, mixer, payloads | — | [README.md](README.md) |
| [reverbrick/brickcollider](https://github.com/reverbrick/brickcollider) | **Primary sibling.** A pocket SuperCollider instrument on the TrimUI Brick. It runs native `scsynth` 3.11.2 over JACK at 48 kHz/128 frames, uses a Rust front end with 16-parameter pages, and compiles `.scd` patches on the device. | Same SuperCollider patch and JACK model at handheld scale. Also uses the 16-knob OpenDeck MIDI controller. | — |
| [reverbrick/picocalc-sclang-terminal](https://github.com/reverbrick/picocalc-sclang-terminal) (private) | picoterm: a sclang live-coding terminal for the ClockworkPi PicoCalc (MMBasic program), plugged into the Brick, with one-line Tidal-style tracks | Its bridge runs inside BrickCollider's bundled sclang and logs in to its scsynth as client 1. BrickCollider's Tools launcher starts it. | [picocalc-sclang-terminal.md](roadmap/picocalc-sclang-terminal.md) |
| [reverbrick/bricklive](https://github.com/reverbrick/bricklive) | glicol livecoding on the TrimUI Brick, edited from a dictionary with the d-pad. Shares BrickCollider's screen, button and build code. | Vendors a patched glicol engine. | — |
| [reverbrick/glicol](https://github.com/reverbrick/glicol) | Fork of [chaosprint/glicol](https://github.com/chaosprint/glicol), the Rust graph-oriented livecoding engine that BrickLive runs | BrickLive vendors its patched copy in `vendor/`. The fork's `main` currently tracks upstream. | — |
| [PlayableElectronics/usbmidi-over-espnow](https://github.com/PlayableElectronics/usbmidi-over-espnow) | Wireless USB-MIDI bridge on two M5Stack AtomS3 Lite boards | Class-compliant USB-MIDI | [project-context.md](overview/project-context.md#verified-computer-and-audio-hardware) |

## Upstream projects this repo builds on or patches

| Project | Use | Pin or patch |
|---|---|---|
| [tzfm/rustel](https://github.com/tzfm/rustel) | Live-coding engine run against JACK | v0.1.12 plus `patches/rustel/` |
| [supercollider/supercollider](https://github.com/supercollider/supercollider) | `scsynth`, `sclang`, `supernova` | 3.13.0, in `package/supercollider-headless/` |
| [buildroot/buildroot](https://github.com/buildroot/buildroot) | Appliance OS factory | 2025.02.9, in `containers/buildroot/Dockerfile` |
| [monome/norns](https://github.com/monome/norns) | External OSC controller | [control/norns](../control/norns/README.md) |
| [OlekMazur/disasm51](https://github.com/OlekMazur/disasm51) | Dyaxis 8051 firmware analysis | [dyaxis/analysis](../dyaxis/analysis/README.md) |

# Studio hardware inventory

Compiled 10 December 2026 from equipment discussed in ChatGPT conversations.
Corrected the same day against Daniel's repositories: two maker names fixed, and items those repositories show to be in use added or confirmed.

> Working inventory, not a physically verified asset register. Items marked **considered**, **planned**, or **ownership unconfirmed** must not be treated as confirmed purchases. Exact models and current configurations should be checked.

## Synths, instruments and sound sources

- **Elektron Analog Keys** — Synthesizer; part of the main hardware setup.
- **Elektron Octatrack** — Sampler/sequencer; intended for clocked playback of prepared stereo recordings. We discussed reading BPM from filenames.
- **Roland SP-404MKII** — Sampler/effects instrument.
- **Roland SP-404A** — Earlier-generation SP-404 in the setup.
- **Mutable Instruments Shruthi** — DIY digital/analogue hybrid synthesizer.
- **Dreadbox Typhon** — Synthesizer.
- **norns Shield** — Programmable sound instrument / experimental music computer.
- **Make Noise 0-Coast** — Semi-modular synthesizer.

## Eurorack and modular

- **NerdSEQ** — Tracker/sequencer; central MIDI/CV and clock conversion point in the current workflow.
- **1010music Bitbox Micro** — Eurorack sampler; target for prepared sample-bank exports.
- **Oneiroi** — Eurorack sound module.
- **4ms Ensemble Oscillator** — Eurorack oscillator.
- **Queen of Pentacles** — Eurorack drum voice.
- **Brains** — Eurorack module.
- **Syntaxis VCO** — Eurorack oscillator.
- **Ornament & Crime** — Multi-function Eurorack utility.
- **Temps Utile** — Trigger/sequencing utility; also discussed as a possible basis for USB/CV bridging in BrickCollider-related work.
- **Turing Machine** — Random/generative sequencer.
- **Befaco Percall** — Percussion/dynamics utility.
- **Perfect Pitch** — Eurorack module; exact role/model details not recorded.
- **Daisy boards** — Several boards are available; exact board-by-board inventory not recorded.
- **Blümchen boards** — Considered for line-level/Eurorack audio use; ownership unconfirmed.
- **Bela Trill** and **MPR121 boards** — Considered for tactile control surfaces; ownership unconfirmed.

## Mixers, recorders and routing

- **Yamaha AW2816** — Digital workstation/mixer with ADAT card; used in the routing plan, including its eight audio buses.
- **Mackie 1202VLZ Pro** — Analogue mixer.
- **DDA Forum** — Monitor/recording mixer, reportedly reduced to 24 channels. Notes mention direct outs, multiple mono aux/groups, matrix mixes, and a modified master section (removed). Verify current configuration.
- **Fostex DMT-8VL** — Digital multitrack recorder.
- **Tascam Porta Two** — Four-track cassette recorder; valued for tape coloration, with dbx not preferred in the desired workflow.
- **Tascam Porta 02** — Four-track cassette recorder.
- **BVL five-channel stereo DJ mixer** — Older stereo DJ mixer with EQ; exact manufacturer/model not recorded.
- **McLoone five-stereo mini-buses** — Small stereo bus mixers; reported to work with Audient amplifiers.
- **Roland PA-250 Powermixer** — Planned/considered; acquisition not confirmed.
- **Dyaxis system/controller** — Discussed with two RS-422 connections and network connectivity; exact configuration should be verified.

## Audio interfaces, converters and digital I/O

- **MOTU 2408mk2** — Interface/converter with ADAT I/O; tested with eight-channel mixer routing. Occasional crackling reported; word-clock configuration was identified as an area to investigate.
- **Audient iD44** — Audio interface; used for main stereo output and modular/aux input routing tests.
- **MCHStreamer** — USB-to-ADAT interface; part of appliance/routing experiments.
- **Alesis ADAT Blackface** — Eight-channel ADAT converter; eight outputs available, while eight inputs were reported problematic.
- **RME Digi9652** — Installed in the SC-ADAT appliance host; 26-in/26-out JACK operation tested.
- **Ferrofish Pulse8 AE**, **A16-MKII**, **Pulse16** — Considered as converter options; acquisition not confirmed.
- **AudioFuse iN 96k SMUX** — Considered but regarded as expensive; acquisition not confirmed.
- **Behringer S16** — Discussed as a possible networked stagebox/investment; standalone use and ADAT/USB routing were questioned; ownership unconfirmed.
- **Behringer CU1A** — Eurorack USB interface discussed for audio/CV capability; ownership unconfirmed.

## Outboard effects and processing

- **WEM Copicat** — Tape echo.
- **Polish Sochor tape delays** — Tape-delay units; exact models not recorded.
- **Altair CN-220** — Discussed as having sidechain capability; exact configuration should be verified.
- **PDD501** — Effects unit; exact manufacturer/function not recorded.
- **Behringer LoFi Reverb** — Reverb/effects unit.
- **Dynacord EQ200** — Equalizer.
- **Korg Kaoss Pad 3** — Effects/touch-pad processor.
- **Red Sound SoundBite Pro** — Audio loop/tempo-oriented device.
- **Electro-Harmonix 720** — Stereo looper.

## Amplification and monitoring

- **Audient amplifiers** — Used with McLoone stereo mini-buses; exact model(s) not recorded.
- **Studio monitoring** — DDA Forum is part of the monitor-mixer setup; loudspeaker models are not recorded.

## Computing, DIY and control hardware

- **Dell OptiPlex 7010** — Host computer for the SC-ADAT appliance; notes specify Intel Core i7-3770S, 16 GB RAM and RME Digi9652.
- **Arduino Nano (×2)** — One bridges the Dyaxis ADB keyboard/trackball to USB serial. The second is a passive Dyaxis RS-422 capture (`dyaxis/host/NANO_RS422_CAPTURE.md`).
- **OpenDeck "pico_pe" controller** (Shantea Controls) — 16 knobs with 14-bit CC (CC 0–15 plus LSBs on CC 32–47) and 4 buttons. Plays BrickCollider; also intended for the appliance. Configured with Daniel's OpenDeck/OpenDeckUI forks.
- **Dyaxis controller** — Two RS-422 ports plus network connection, as discussed.
- **STM32G071CBT6** and **ST-Link** — Heater-controller development target and programmer/debugger; not studio audio equipment.
- **TrimUI Brick** — Owned. A handheld Linux instrument (Allwinner A133) running NextUI. It runs BrickCollider (native `scsynth` over JACK) and BrickLive (glicol). Directions still open: physical encoders, a landscape display and external USB audio.
- **M5Stack AtomS3 Lite (×2)** — Wireless USB-MIDI bridge over ESP-NOW (PlayableElectronics/usbmidi-over-espnow), flashed and verified 2026-09-24.
- **Daisy Seed Rev 5 in a GuitarPedal1590b** — Guitar pedal running the Owlsy firmware (reverbrick/owlsy) with OWL patches loaded over USB MIDI.
- **Raspberry Pi "lab Pi"** (`daisies.local`) — Builds and flashes the Daisy for the bass-tracker work and reads its USB serial output; model not recorded.

## Electronics evidenced by repositories (move to the electronics inventory)

The planned electronics inventory will hold these. They are listed here so they are not forgotten.

- **Milk-V Duo** (64 MB) — Music Lab Controller and RtPdRiscV.
- **iCEBreaker** (iCE40UP5K FPGA) — iCEBreaker DSP oscillator bank.
- **ClockworkPi PicoCalc** — Orca-PicoCalc.
- **Raspberry Pi 3B+** — BarePD.
- **PCM5102A I2S DAC boards** — Used with the iCEBreaker and BarePD.

## Software and systems in the studio workflow

- **Rustel** — Live-coded music environment used to drive NerdSEQ via MIDI and route multiple channels into SuperCollider.
- **SuperCollider** — DSP/routing engine for the SC-ADAT appliance.
- **SC-ADAT appliance** — Project intended to host multichannel synthesis, effects, loopers, recording, IR capture, multisample processing and storage locally, without moving audio files to the Mac.
- **Airwindows Consolidated VST3** and **TapeDelay2** — Software effects installed/tested in the Rustel workflow; TapeDelay2 parameters observed included time, regen, freq, reso, flutter and dry/wet.
- **KabelSalat**, **Strudel**, **Glicol**, **Faust/FaustWave/FaustMod**, **VCV Rack/Cardinal** — Software environments explored for live coding, DSP and modular workflows.
- **TouchOSC** — Proposed as an initial virtual control surface for the appliance.
- **Hydra** — Optional visual/projection system discussed for a later stage.
- **Noteahead** — Tracker reference suggested for pattern-based workflows.
- **Daisy Boot v25.1 / Owlsy fork** — Software/firmware environment used in a Daisy guitar-effects-board experiment.

## Studio and workflow notes

- **Room dimensions:** approximately 4.0 m × 2.1 m.
- **DDA Forum footprint:** previously estimated at approximately 0.8 m × 0.63 m.
- **Dyaxis top/surface:** previously estimated at approximately 1.3 m × 0.4 m.
- **Main routing concept:** MOTU/ADAT channels into mixer channels; Audient main outputs to a mixer bus; Audient inputs 1/2 used for modular audio, with inputs 3/4 considered for aux returns or sends.
- **Rustel → NerdSEQ:** Rustel sends MIDI; NerdSEQ follows clock and provides MIDI/CV conversion so modular modulation can remain synchronised.
- **Rustel multichannel mapping:** eight channels mapped to orbit(0) through orbit(7), with panning. An orbit(8) workaround was reported to break routing; do not recommend it as a fix.
- **Recording approach:** preserve clean digital recordings where appropriate; use four-track cassette selectively for coloration; keep separate stems/returns when useful.
- **Stereo recording library:** hundreds of recordings; goal is clocked playback on Octatrack or Bitbox Micro while retaining original sound and timing feel.
- **Sample-bank requirement:** multisample banks (dry, tape, IR, hardware and synth sources) should be immediately usable in Rustel and exportable for Bitbox Micro with names, root notes, velocity layers and loop metadata.
- **Tape multisampling idea:** record a tapepack with bank/gap structure, sync track and manifest, then cut recordings back into samples.
- **Appliance storage requirement:** generation, recording, editing, IR capture, convolution, multisample processing and storage should happen on the appliance/server rather than filling the Mac's disk.

## Details to verify / gaps

- Confirm which considered converters and stageboxes were eventually purchased: Ferrofish models, AudioFuse iN, Behringer S16 and Behringer CU1A.
- Confirm exact models for Audient amplifiers, BVL DJ mixer, Sochor tape delays, PDD501, Altair CN-220 and Perfect Pitch.
- Confirm current DDA Forum channel count and master-section/matrix configuration.
- Confirm makers/models for Brains, Queen of Pentacles, Syntaxis VCO and Perfect Pitch.
- Add monitor speakers, microphones, DI boxes, pedals, cables, patchbays and other equipment not captured in the conversations summarized here.
- Keep planned/considered items separate from confirmed owned equipment; this is not yet an audited asset register.

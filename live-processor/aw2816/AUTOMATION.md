# Automating the AW2816 over MIDI, with audio over ADAT

Research notes, 2026-12-21. Goal: the appliance (Dell + RME DIGI9652) drives the
Yamaha AW2816 completely: transport, scenes, mix, routing, and reads its state
back, while eight channels of audio go each way over ADAT (MY8-AT card ↔ RME).

Facts come from Yamaha's *AW2816 Owner's Manual* (English E1; page numbers are
the printed ones) and the *Version 1.1* addendum (AW2816E3). Nothing here has
been tested on the hardware yet. The parser and backup tool in this folder
([README.md](README.md)) already cover the message envelopes. This file adds
what each kind of message can do, what is missing, and a plan.

## 1. What the AW2816 is, as far as automation cares

- **Mixer:** input channels 1–8 (mono), monitor channels 1–16 (the 16
  recorder tracks), return channels 1–2 (stereo, normally the two effect
  returns), and the stereo output channel. Each channel has ATT, phase,
  4-band EQ, dynamics (not on the returns), delay, pan, ON, a fader, and sends to
  buses 1–8, the stereo bus and AUX 1–6. AUX 5 and AUX 6 feed effects 1 and 2
  (pp. 27–31).
- **Recorder:** 16 tracks × 8 virtual tracks, plus a stereo track. A song is
  44.1 or 48 kHz and 16 or 24 bit, chosen per song. At 16 bit it records
  8 tracks while playing 16; at 24 bit it records and plays 16 (p. 399).
- **Scenes:** 96 scenes (0 = initial data) hold all mix and effect settings,
  routing, the Patch In and Patch Out pages, inserts, remote fader states and
  fade times (p. 127).
- **Automix:** one per song. It records faders, sends, ON, pan, EQ, scene and
  library recalls, and the remote faders, against the song's time (p. 133).
- **MIDI ports:** MIDI IN, MIDI OUT/THRU (a setting chooses OUT or THRU), a
  separate **MTC OUT** that always sends time code, and TO HOST (serial). Only
  one of MIDI or TO HOST is active at a time; from v1.1 an OPTION setting can
  also be chosen, but it needs a card that carries MIDI (mLAN), not the MY8-AT.

## 2. The ADAT link (MY8-AT ↔ RME)

- **Into the AW2816:** the 8 card inputs (`OPTION IN`, "SLOT IN") can be
  patched to input channels 1–8, or in pairs to return channels 1–2 (Input
  patch, p. 27). To record an ADAT input on a track, it goes through an input
  channel: the recorder takes only buses 1–8 or input direct outs 1–8 (p. 29).
- **Out of the AW2816:** each of the 8 card outputs takes one of these: BUS 1–8,
  AUX 1–6, input direct out DIR 1–8, track direct out RDR 1–16, or the stereo
  pair (Patch Out page, p. 284). So the RME can receive, for example, 8 tracks
  straight from the recorder, or 8 buses as stems.
- **Clock** (SETUP → D.in Setup, p. 256). There are two workable plans:
  - **RME master, AW2816 slave:** set WORD CLOCK SOURCE to `SLOT 1/2` (any pair
    of the card's inputs). The RME already runs as master (`docs/status.md`).
  - **AW2816 master, RME slave:** the AW2816 on INT, the RME locked to that
    ADAT input.

  The page shows LOCK/UNLOCK and the measured Fs. The song's rate must match
  the link: use **48 kHz songs**, the appliance's rate, or pitch changes when
  the clock is switched back to INT.
- **The card's own settings** (v1.1 addendum): the PATCH → Plug-in page, and a
  memory bank saved with scenes and songs. The MY8-AT has little to set, so
  this probably doesn't matter.
- **Open on the RME side:** ADAT1 shows *No Lock* and ADAT3 isn't available
  (status.md). ADAT2 already locks to the rack. Decide which RME bank the
  AW2816 gets before cabling. RME forum threads about ADAT lock at 48 kHz blame
  cables, TOSLINK sockets and the choice of clock master; try both clock plans
  if lock is unstable.

## 3. The MIDI link

- **Cabling:** the USB-MIDI interface's OUT goes to AW2816 MIDI IN, and its IN
  to AW2816 MIDI OUT/THRU. Optionally use a second interface input for MTC OUT,
  which gives jitter-free time code generated in hardware (p. 402).
- **AW2816 settings** (MIDI → Setup 1 and Setup 2):
  - MIDI/HOST = MIDI and OUT/THRU = OUT. On THRU the AW2816 sends none of its
    own messages.
  - Choose Tx CH and Rx CH (normally the same).
  - For program changes, control changes and parameter changes, choose TX, RX,
    OMNI and ECHO. **Keep ECHO off** and the computer's MIDI thru off, or
    messages loop back.
  - Turn BULK on (it also allows bulk requests).
  - Set the MMC device ID and MMC MASTER/SLAVE, the MTC SYNC master or slave
    and its offset, and MIDI CLK and MTC on the MIDI OUT.
- **Bandwidth:** 31.25 kbit/s is about 3,100 bytes/s. A byte-format parameter
  change is about 12 bytes, so roughly 250 per second at most, and fewer with
  MTC running on the same cable (another reason to use MTC OUT). A full scene
  dump (2,837 bytes) takes about 0.9 s.
- **Appliance gap:** the Buildroot kernel has no `CONFIG_SND_USB_AUDIO`
  (the USB-MIDI class driver), and the image has no `amidi`. Debian can run
  everything first. The release image needs the driver, plus rawmidi or the
  sequencer, before the appliance itself can talk MIDI.

## 4. What each kind of message controls

| Layer | Messages | Covers | Notes |
|---|---|---|---|
| Transport | MMC (SysEx `F0 7F dev 06 …`) | stop, play, deferred play, FF, REW, record strobe (punch in), record exit, locate to a time code, **track record-ready bitmap** (arming 1–16) | Received only as MMC SLAVE with a matching device ID or 7F. The AW2816 cannot be MTC slave and MMC slave at the same time. MMC Reset is `0F` in table 3.4.1.1 but `0D` in §4.13.1.8 (the parser keeps both) |
| Sync | MTC quarter frames, MIDI clock with SPP/Start/Continue/Stop | AW2816 as MTC master (or slave with an offset); clock follows the song's tempo map | The appliance can follow the AW2816's time code, or drive it as MTC slave |
| Scenes | Program Change (via the 128-entry PGM table; by default PC 1–96 = scene 1–96, PC 100 = scene 0); function call `02` | recall 0–96 and **store 1–96** by function call; recall and store of EQ, dynamics, effect, channel and patch libraries per channel | Function-call channels: 0–7 input, 8–23 monitor, 24–25 return/effect, 26 stereo |
| Mix (simple) | Control Change via the CTL table: CC 0–95 and 102–119 (114 slots; 96–101 are reserved for NRPN/RPN) | faders, master levels, AUX sends, ON, phase, pre/post, delay, all EQ bands and ATT, dynamics (threshold, attack, gain, release/hold, ratio…), effect params 1–15 and mix balance, pan and balance | Wide parameters use two CCs (H/L). The manual gives the value scaling (p. 404). The EQ shelf/filter type can't be switched by CC. The default table covers input faders, bus and AUX masters, input ON and pan, and AUX 5 sends |
| Mix (everything) | Parameter Change `F0 43 1n 3E 07 tt …` | **Edit buffer addresses 0x0000–0x0595:** byte (`00`), 7-bit (`10`) and bit (`40`) formats. **Setup memory 0x00–0xFF:** `01`, `41` | **No address map is published.** The AW2816 sends one whenever a parameter outside the CC table is edited (with Parameter Change TX on), which is how to map them |
| Read back | Parameter Value Request `F0 43 3n 3E 07 tt aH aL count F7` | replies with current values, any address and count | Lets a whole range be read without a bulk dump |
| Panel keys | Parameter Change type `43` (key remote) | presses or releases **any panel key**: 14 bytes × 8 bits cover the screens, F1–F5, SEL, ON, REC 1–16, transport, SCENE ±/STORE/RECALL, UNDO, cursor and ENTER… | Always send Reset after Set. This reaches anything without a MIDI message (menus, popups). The table has typos: SEL8 appears twice (one is probably SEL3), and "MAEK>" |
| Backup / restore | Bulk Dump and Request (`LM  8C36` + name) | scenes (incl. **edit buffer = 127**), setup, remote, EQ, dynamics, effect, patch and channel libraries, automix, PGM table, CTL table | Has a checksum. Data is split into 4-bit units after the first 33 bytes |
| Surface | MIDI Remote A–D | the AW2816's faders 1–8 and ON keys send any user MIDI (up to 16 bytes, with a fader or switch value byte), with LEARN | Turns the AW2816 into a controller for the appliance |
| Effects | Note On/Off | velocity drives Dynamic Flange/Phase/Filter when their SOURCE = MIDI | — |

The manual differs from itself in one place: table 3.4.3 marks parameter types
`01`, `41` and `43` as receive-only, while §4.13.3.1 says rx/tx. Hardware will
tell. There are also typos in the manual, e.g. "echoed if [Control Change
ECHO]" under Program Change.

## 5. How to automate everything

1. **Commission** (the checklist in [README.md](README.md)): note every MIDI
   setting, monitor passively with nothing sent, then make a full bulk backup
   with `aw2816ctl backup` and check the checksums.
2. **Map the edit buffer.** The address map is the missing piece.
   - Read 0x0000–0x0595 with Parameter Value Requests, or dump scene 127.
   - Change one control on the AW2816 and record the Parameter Change it sends.
   - Read again and diff. This gives the address, the format and the range, as
     evidence.
   - Step through a control's whole range to learn its scaling.
   - Key remote can drive the screens during this. A person still has to turn
     the knobs, or the tool writes a value and reads it back. Writes come only
     after a verified backup, and only to the edit buffer, never a scene store.
   - Result: `address-map.json`, one entry per parameter with its evidence.
     The edit-buffer layout likely matches the scene dump (1,361 data bytes),
     so the same map would decode stored scenes too.
3. **Write tools** behind the current read-only `aw2816ctl`:
   - `transport` (MMC), `recall`/`store` (function call),
     `set NAME VALUE` (Parameter Change from the map, read back to confirm),
     `key` (key remote), `restore` (bulk).
   - Rate-limit to fit the MIDI bandwidth and keep every write in the archive
     format. None of it runs in the audio callback.
4. **Join it to the appliance:**
   - OSC → AW2816 messages, using the existing control contract.
   - The appliance follows the AW2816's MTC to record and play in sync with
     its tracks.
   - A scene per song or set of the performance engine.
   - AW2816 Remote faders as a surface back to the appliance.
5. **Build USB-MIDI into the release image** (kernel and tools), and test it
   in the candidate boot.

## 6. First hardware results (2026-12-21)

Setup: a Midiplus MidiLink Mini (USB, `hw:2,0,0`) on `lab`, both ways to
MIDI IN and MIDI OUT/THRU. The AW2816 has an empty 44.1 kHz test song; its
MIDI channel is 1, with PARAMETER CHANGE RX and BULK on.

**Links**
- ADAT: the RME shows `ADAT1: Sync` at 44,100 Hz in autosync. The RME follows
  the AW2816's clock, and the ADAT1 "No Lock" from September is gone with the
  AW2816 attached.
- MIDI works both ways, including system-exclusive messages.
- Send requests **one at a time**. A burst of 15 requests lost bytes at the
  start of the first reply.

**Replies**
- A Parameter Value Request is answered as `F0 43 10 3E 07 00 aH aL` followed
  by the 4-bit data pairs. The count byte is not echoed.
- Bulk requests return correct checksums: scene 127 (the edit buffer, 2,837
  bytes), the CTL table (352 bytes), setup (522 bytes) and the PGM table.
- PGM table on this unit: PC 1–99 recall scenes 1–99, PC 100 recalls scene 0,
  PC 101–128 aren't assigned.

**The edit buffer is the scene layout.** Edit-buffer address N = byte N of a
scene dump. All 1,397 bytes after the header match, and 0–32 are the 7-bit
header: scene title (16), protect (1), a second 16-character name. So the
address map also decodes stored scenes.

**Writes**
- A byte-format Parameter Change `F0 43 10 3E 07 00 aH aL dH dL F7` sets any
  address.
- 48 changed bytes were restored this way and read back equal.

**Address map so far** (from the factory CC table, `~/aw2816/awccmap.py`):

| Address | Parameter | Values |
|---|---|---|
| 0–15 | scene title | ASCII |
| 33–40 | input 1–8 fader | 0–127 (CC value = byte) |
| 41–56 | monitor 1–16 faders | 0–127, channel curve (camera, 2026-12-21) |
| 57, 58 | return 1, 2 fader | 0–127 |
| 59 | ST OUT fader | 0–127 |
| 60–65 | AUX 1–6 master | 0–127 |
| 66–73 | BUS 1–8 master | 0–127 |
| 74 + 6·(n−1) + (k−1) | input n send to AUX k (AUX 5 measured: 78, 84 … 120) | 0–127 |
| 263 bit n−1 | input n ON | a CC cleared each bit (CC value 100); polarity to confirm |
| 267 bits 4, 5, 6 | return 1 ON, return 2 ON, ST OUT ON | the CC set bits 4 and 5 and cleared bit 6: polarity to confirm |
| 356–363 | input 1–8 pan | 0–32, 16 = centre; pairs stored 0/32 |
| 380–383 | return 1 L/R, return 2 L/R pan | 0–32 |
| 384 | ST OUT balance | 0–32 |

**Guided session (same day):** the full map so far is in [`address-map.json`](address-map.json): mixer, EQ, dynamics, delay, routing, AUX switches, patching (input source 24 = SLOT 1, slot outputs from 1366) and effect 1. With TX on, the AW2816 sends bit, 7-bit and byte parameter changes and function calls by itself. Bytes get lost when it sends while it's answering requests.

**Next**
- For EQ, dynamics, delay, routing, patching and effects:
  - turn on PARAMETER CHANGE TX and run `awwatch.py` while one control at a
    time is moved;
  - or load mapping CTL tables by bulk dump and restore the saved table
    afterwards.

## Sources

- AW2816 Owner's Manual E1:
  https://usa.yamaha.com/files/download/other_assets/6/318576/AW2816E1.pdf
  - Signal flow, pp. 27–32.
  - I/O cards, p. 10.
  - MIDI chapter, pp. 187–214.
  - MIDI, PATCH and SETUP screens, pp. 256–287.
  - Scenes, p. 127.
  - Automix, p. 133.
  - MIDI data format, pp. 402–413.
- AW2816 Version 1.1 addendum:
  https://no.yamaha.com/files/download/other_assets/7/320457/AW2816E3.pdf
- MY8-AT datasheet:
  https://kr.yamaha.com/files/download/other_assets/5/1098695/MY8-AT_datasheet.pdf
- RME forum threads on ADAT lock (cables, TOSLINK sockets, clock master):
  https://forum.rme-audio.de/viewtopic.php?id=25022 and
  https://forum.rme-audio.de/viewtopic.php?id=18334
- No published AW2816 parameter address map or third-party editor turned up
  in searches.

### Effect parameter tables (camera sweep, 2026-12-21)

A USB webcam aimed at the AW2816 display closes the loop: values are written over MIDI and read back off the screen.
Every raw value of each table parameter was swept on the Symphonic and Reverb Hall pages. The resulting tables are in
`address-map.json` under `effect_tables`: the shared 116-step frequency table, EQ Q, REV TIME, and gate HOLD/DECAY at
48 kHz. The scaling rules, with each parameter's offset into the frequency table, are under `effect_value_scaling`.
Two-byte effect parameters must be written in one Parameter Change message, and out-of-range writes are refused.

### Effect 2, patching, groups, fade times, setup memory (2026-12-21)

- **Effect 2** is laid out like effect 1, shifted by 64 bytes: name 1186, parameters 1202, MIX BAL 1242, type 1243. Recall it with function call `03 prog 19`. HQ.Pitch (type 18) loads only into effect 2.
- **Output codes:** one shared table (`output_codes` in the map) for slot outs, OMNI OUT 1–4 (1362), recorder track inputs (1346) and effect inputs (1344). Mapped by sweeping slot out 2 with the camera.
- **Groups and fades:** fader groups (1250) and mute groups (1277) are one byte per channel, one-hot. Scene fade times sit at 1307–1333, in 0.1 s units.
- **Setup memory** ('S' bulk, 256 bytes) holds the preferences and the oscillator. It is mapped by toggling buttons through the key remote and diffing dumps. I don't write it directly, because the same memory holds the MIDI settings. Number fields such as pre/post-roll, rollback and grid need the data wheel, which has no key-remote code.
- **Song data:** virtual-track selection lives in neither memory, but cursor + ENTER through the key remote changes it reliably.

### Control layer (2026-12-21)

The map is now used by [`aw2816/`](../../aw2816/README.md), a standard-library Python package with these
parts: the library, `./lab aw` (CLI), an OSC bridge, offline tests against a simulated AW2816, and a hardware
test that restores the edit buffer byte for byte. Effect layouts for all 41 types were checked on screen with
a webcam. The check showed that delays of up to 2730 ms (and Ring Mod OSC FREQ) are 32-bit values over two
slots. Those have to be written in a single 4-byte message.

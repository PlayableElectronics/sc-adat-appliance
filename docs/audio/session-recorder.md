# Session recorder (Rustel + AW2816, host JACK)

`./lab rec` records long sessions from the host JACK that Rustel and the AW2816 tools use
(`recorder/sessionrec.py`). It replaces the SC mixer's recorder for the live path; see the decision
[Rustel is the center of operations](../decisions/2026-12-21-rustel-center-of-operations.md).

```sh
./lab rec start --name late-set            # background; prints the session folder
./lab rec status
./lab rec stop                             # ends the files, repairs their headers, writes session.json
./lab rec start --name try --fg            # foreground, Ctrl-C stops
```

- **Ports**: `--ports all` (default) records Rustel's 8 outputs and the AW mix on capture 1-2 (10 channels, as
  `run-aw.sh --rec`); `aw` only the AW mix; `stems` only Rustel; or a list `client:port,...`. All channels go in one
  24-bit 48 kHz WAV per segment. `session.json` names the channels (`rustel_l rustel_r out_3 ... aw_l aw_r`).
- **Segments**: 15 minutes (`--segment SECONDS`), `seg-001.wav`, `seg-002.wav`, ... The next one starts 2 seconds
  before the current one ends, so nothing is lost between them; `session.json` has each segment's start in seconds
  from the start of the session and in UTC.
- **Disk**: a segment starts only with room for all of it plus a 5 GB reserve (the rule of
  `mixer/recorder_policy.py`); otherwise the current one is the last. Below the reserve the session stops
  (`STOPPED_FULL`). Free space is checked every second. 10 channels take 5.2 GB an hour.
- **Rustel restarting**: lost connections are made again within a second, so one session can span many score
  plays. A port that doesn't exist yet records silence until it appears (jack_rec refuses missing ports; it gets
  the silent `system:capture_24` as a stand-in, disconnected at once).
- **Folder**: `~/recordings/YYYYMMDD-HHMMSS-NAME/` (`--dir`, or `$SESSIONREC_DIR`). Recordings stay out of git.

## Tested

2026-12-21, on the host JACK (RME, 48 kHz, 128 frames): 20-second segments, recorder started before Rustel, Rustel
started, stopped and started again, recorder stopped by `./lab rec stop`. Three valid files (20.0 s, 20.0 s and
17.5 s, the last repaired), 1.8 s overlap, the Rustel channel silent before the first start and between the plays
and at -33 dBFS during them. Offline tests: `./lab rec test`.

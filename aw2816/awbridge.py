#!/usr/bin/env python3
"""awbridge.py: let a score drive the AW2816. Rustel sends MIDI CCs (to "Midi Through") for moves, timed with its
audio, and one OSC message at the start with the setup. This program holds the AW's MIDI port and passes on what is
safe. It knows no song: the setup comes from the score.

    awbridge.py [--osc-port 57140] [--bars N] [--forever]

Moves, MIDI CCs on "Midi Through":
  channel 1   the AW's factory CTL table, passed through (value = the AW's byte):
              CC 1-8 input faders, 21-22 return faders, 23 stereo, 24-29 AUX 1-6 masters, 102-109 input sends to AUX 5
  channel 16  parameters the factory table lacks, each written as one parameter change:
              CC 1-8    input 1-8 send to AUX 6 (AW byte)
              CC 20/21  effect 1 / 2 delay feedback, value / 1.27 = %, capped at FB_MAX
              CC 31-38  input 1-8 pan, value 0 = L16, 64 = centre, 127 = R16
              CC 41-48  input 1-8 fader in dB; CC 51-58 send to AUX 5 in dB; CC 61-68 send to AUX 6 in dB
                        (value 0 = off, else dB = value / 2 - 57)
  channel 15  track channels 1-16: CC n fader, 20+n AUX 5, 40+n AUX 6 (dB), 60+n pan
  channel 14  AUX 1-4, the sends to external effects, in dB: CC (a-1)*16+n track n to AUX a; CC 64+(a-1)*8+n input n to
              AUX a; CC 96+a AUX a master
  Anything else is refused, including the all-notes-off Rustel sends on every channel when it stops.

Commands, OSC /aw/do with a JSON list of awcmd.py commands (./lab aw, awtweak.py, the MCP server): answered at once with
/aw/doing and, when done, /aw/done {"ok": [results]} or {"error": text}. Transport commands wait for the AW's confirmation.

Setup, an OSC /dirt/play message with an `awsetup` key holding JSON (the prelude's awSetup() makes it):
  {"bars": 53,                                   song length: the bridge stops forwarding after it (unless --forever)
   "inputs": {"1": {"src": "SLOT1", "pan": 0, "sends": {"5": {"post": true}, "6": {"post": true}}}, ...},
                                                 listed inputs: EQ, dynamics and delay off, ON, routed to the stereo
                                                 bus only, fader off; listed sends on with level off (or "db"),
                                                 the other sends off
   "masters": {"aux5": 0, "aux6": 0},            master faders in dB
   "fx": {"1": {"load": "Stereo Delay", "params": {"delay l": 391.3}, "mix": 100}},   effects, bypass always off
   "returns": {"rtn1": 6, "rtn2": 6},            return faders in dB; returns ON, their sends into AUX 5/6 off
   "slots": {"1": "ST L", "2": "ST R"},          slot (ADAT) outputs
   "cmds": [["/aw/route", "in1", "bus1", 1]]}    anything else, as awosc.py commands, run last
A new setup is applied (every write checked) and that play's moves are dropped; play again. A setup the bridge
already applied is skipped, and the moves go through from the first bar. run-aw.sh plays the score twice for this.
"""
import hashlib, json, os, re, socket, subprocess, sys, threading, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import awcmd, awlib, awosc, awpanel
from awlib import AW, AWError, Mixer, RawMidi, db_to_fader, position_relay

FACTORY = set(range(1, 9)) | set(range(21, 30)) | set(range(102, 110))
FB_MAX = 60
CC_RE = re.compile(r'Control change\s+(\d+), controller (\d+), value (\d+)')


def pc(aw, addr, values):
    msg = aw._pc_head(0x10) + [0x00, addr >> 7, addr & 0x7F]
    for v in values: msg += [v >> 4 & 15, v & 15]
    return bytes(msg + [0xF7])


def extra(aw, cc, v):
    """A channel-16 CC as (bytes for the AW, description), or (None, None) when refused."""
    if 1 <= cc <= 8: return pc(aw, 74 + 6 * (cc - 1) + 5, [v]), 'aux6 in%d %d' % (cc, v)
    if cc in (20, 21):
        pct = min(round(v / 1.27), FB_MAX)
        if cc == 20: return pc(aw, 1140, [0, pct + 99]) + pc(aw, 1144, [0, pct + 99]), 'fb1 %d%%' % pct
        return pc(aw, 1208, [0, pct + 99]), 'fb2 %d%%' % pct
    if 31 <= cc <= 38:
        p = round(v / 127 * 32) - 16
        return pc(aw, 356 + cc - 31, [p + 16]), 'pan in%d %+d' % (cc - 30, p)
    if 41 <= cc <= 68 and 1 <= cc % 10 <= 8 and cc // 10 in (4, 5, 6):
        n, kind = cc % 10, cc // 10
        db = None if v == 0 else v / 2 - 57
        raw = 0 if db is None else db_to_fader(db)
        label = 'off' if db is None else '%+.1f dB' % db
        if kind == 4: return bytes([0xB0 | aw.ch, n, raw]), 'fader in%d %s' % (n, label)
        return pc(aw, 74 + 6 * (n - 1) + kind - 1, [raw]), 'aux%d in%d %s' % (kind, n, label)
    return None, None


def extra_mon(aw, cc, v):
    """A channel-15 CC for the monitor (track) channels mon1-16, as (bytes for the AW, description), or (None, None).
    CC n fader, 20+n AUX 5 send, 40+n AUX 6 send (dB scale as on channel 16), 60+n pan (0..127 = L16..R16)."""
    n, kind = (cc - 1) % 20 + 1, (cc - 1) // 20
    if not 1 <= n <= 16 or kind > 3: return None, None
    i = 7 + n                                            # the 26-channel index (mon1 = 8)
    if kind == 3:
        p = round(v / 127 * 32) - 16
        return pc(aw, 356 + i, [p + 16]), 'pan mon%d %+d' % (n, p)
    db = None if v == 0 else v / 2 - 57
    raw = 0 if db is None else db_to_fader(db)
    label = 'off' if db is None else '%+.1f dB' % db
    if kind == 0: return pc(aw, 41 + n - 1, [raw]), 'fader mon%d %s' % (n, label)
    return pc(aw, 74 + 6 * i + 3 + kind, [raw]), 'aux%d mon%d %s' % (4 + kind, n, label)


def extra_aux(aw, cc, v):
    """A channel-14 CC: a send to AUX 1-4 (external effects) or its master, as (bytes, description) or (None, None)."""
    db = None if v == 0 else v / 2 - 57
    label = 'off' if db is None else '%+.1f dB' % db
    if 97 <= cc <= 100: return pc(aw, 60 + cc - 97, [awlib.db_to_master(db)]), 'aux%d master %s' % (cc - 96, label)
    if 1 <= cc <= 64: aux, n, i, c = (cc - 1) // 16 + 1, (cc - 1) % 16 + 1, 8 + (cc - 1) % 16, 'mon'
    elif 65 <= cc <= 96: aux, n, i, c = (cc - 65) // 8 + 1, (cc - 65) % 8 + 1, (cc - 65) % 8, 'in'
    else: return None, None
    return pc(aw, 74 + 6 * i + aux - 1, [0 if db is None else db_to_fader(db)]), 'aux%d %s%d %s' % (aux, c, n, label)


EQ_KEYS = ('type', 'f', 'q', 'gain_db', 'filt')        # in the order they are written (type first: it decides the rest)
DYN_KEYS = ('key', 'link', 'threshold', 'attack', 'release', 'ratio', 'knee', 'width', 'gain', 'range', 'hold', 'decay')


FLAT = {'low': {'type': 'PEAK', 'gain_db': 0}, 'lmid': {'gain_db': 0}, 'hmid': {'gain_db': 0}, 'high': {'type': 'PEAK', 'gain_db': 0}}


def strip_commands(c, eq=None, dyn=None):
    """The channel EQ and dynamics parameters of input c, switched off unless given. eq = {band: {type, f, q, gain_db,
    filt}} (bands low, lmid, hmid, high; bands not given are made flat); dyn = {type, threshold, ratio, attack, release,
    knee, gain, ...} (awlib Mixer.dyn). The dynamics type is set apart, by dyn_type_commands, before any of these."""
    cmds = []
    for band in (eq or {}):
        if band not in FLAT: raise AWError('EQ bands are low, lmid, hmid, high')
        bad = set(eq[band]) - set(EQ_KEYS)
        if bad: raise AWError('EQ %s: unknown %s' % (band, ', '.join(sorted(bad))))
    if eq:
        for band in FLAT:
            d = eq.get(band, FLAT[band])
            cmds += [['/aw/eq', c, band, k, d[k]] for k in EQ_KEYS if k in d]
    cmds.append(['/aw/eq/on', c, int(bool(eq))])
    if dyn:
        bad = set(dyn) - set(DYN_KEYS) - {'type'}
        if bad: raise AWError('dynamics: unknown %s' % ', '.join(sorted(bad)))
        dyn = {'key': 'SELF POST', **dyn}     # the strip's own signal unless the score names a key (a song may hold AUX2)
        cmds += [['/aw/dyn', c, k, dyn[k]] for k in DYN_KEYS if k in dyn]
    cmds.append(['/aw/dyn/on', c, int(bool(dyn))])
    return cmds


def dyn_types(spec):
    """{'in1': 'GATE', 'mon9': 'COMP', ...}: the dynamics type each input and track channel asks for."""
    out = {}
    for key, kind in (('inputs', 'in'), ('tracks', 'mon')):
        out.update({'%s%d' % (kind, int(n)): str(d['dyn'].get('type', 'COMP')).upper()
                    for n, d in spec.get(key, {}).items() if d.get('dyn')})
    return out


def send_commands(c, sends, off):
    cmds, sends = [], {int(a): s for a, s in (sends or {}).items()}
    for a in range(1, 7):
        s = sends.get(a)
        cmds += [['/aw/send', c, a, off if s is None or s.get('db') is None else float(s['db'])],
                 ['/aw/send/on', c, a, int(s is not None)]]
        if s is not None: cmds.append(['/aw/send/post', c, a, int(s.get('post', True))])
    return cmds


def setup_commands(spec):
    """Expand a setup description into awosc.py commands, in a safe order (faders down first)."""
    OFF = -99
    ins = {int(n): d for n, d in spec.get('inputs', {}).items()}
    trs = {int(n): d for n, d in spec.get('tracks', {}).items()}
    for n in ins:
        if not 1 <= n <= 8: raise AWError('inputs are 1-8')
    for n in trs:
        if not 1 <= n <= 16: raise AWError('tracks are 1-16')
    cmds = [['/aw/fader', 'in%d' % n, OFF] for n in sorted(ins)] + [['/aw/fader', 'mon%d' % n, OFF] for n in sorted(trs)]
    # dynamics types first: a library recall on one input of a stereo pair loads both, so it would wipe the
    # partner's parameters if they were already written (apply_setup checks the types at the end)
    cmds += [['/aw/dyn/type', c, k] for c, k in sorted(dyn_types(spec).items())]
    for n, d in sorted(ins.items()):
        c = 'in%d' % n
        if 'src' in d: cmds.append(['/aw/insrc', n, d['src']])
        cmds += strip_commands(c, d.get('eq'), d.get('dyn'))
        cmds += [['/aw/delay/on', c, 0],
                 ['/aw/pan', c, int(d.get('pan', 0))], ['/aw/route', c, 'st', int(d.get('st', True))], ['/aw/on', c, 1]]
        cmds += [['/aw/route', c, 'bus%d' % b, 0] for b in range(1, 9)]
        cmds += send_commands(c, d.get('sends'), OFF)
        if d.get('db') is not None: cmds.append(['/aw/fader', c, float(d['db'])])      # else a lane sets it
    for n, d in sorted(trs.items()):                     # track channels: the recorder's tracks (or, armed, its inputs)
        c = 'mon%d' % n
        cmds += strip_commands(c, d.get('eq'), d.get('dyn'))
        cmds += [['/aw/pan', c, int(d.get('pan', 0))], ['/aw/on', c, 1]]
        cmds += send_commands(c, d.get('sends'), OFF)
        if d.get('db') is not None: cmds.append(['/aw/fader', c, float(d['db'])])
    for tr, src in sorted((int(k), v) for k, v in spec.get('recin', {}).items()):
        if not 1 <= tr <= 16: raise AWError('recorder tracks are 1-16')
        cmds.append(['/aw/recin', tr, src])
    for name, db in spec.get('masters', {}).items(): cmds.append(['/aw/fader', name, float(db)])
    for fx, d in sorted(spec.get('fx', {}).items()):
        fx = int(fx)
        if 'load' in d: cmds.append(['/aw/fx/load', fx, d['load']])
        cmds += [['/aw/fx/param', fx, p, v] for p, v in d.get('params', {}).items()]
        if 'mix' in d: cmds.append(['/aw/fx/param', fx, 'mix', d['mix']])
        cmds.append(['/aw/fx/bypass', fx, 0])
    for r, db in spec.get('returns', {}).items():
        cmds += [['/aw/send/on', r, 5, 0], ['/aw/send/on', r, 6, 0], ['/aw/fader', r, float(db)], ['/aw/on', r, 1]]
    for n, src in spec.get('slots', {}).items(): cmds.append(['/aw/slot', int(n), src])
    cmds += [list(c) for c in spec.get('cmds', [])]
    for c in cmds:
        if not awcmd.known(c[0]): raise AWError('unknown command %s' % c[0])
    return cmds


def apply_setup(mixer, spec, log=print, transport=None):
    """Run a setup; every write is read back by the library. Raises AWError on the first failure."""
    cmds = setup_commands(spec)
    trs = sorted(int(n) for n in spec.get('tracks', {}))
    if trs:                  # a pair shares one channel's processing: a setup that gives each track its own refuses pairs
        pairs = mixer.aw.read(awlib.TRACK_PAIRS, 2)
        paired = [k for k in range(8) if pairs[k // 4] >> (k % 4) & 1 and (2 * k + 1 in trs or 2 * k + 2 in trs)]
        if paired:
            raise AWError('track channels %s are paired on the AW: unpair them (Pair page, REC MONI)' %
                          ', '.join('%d-%d' % (2 * k + 1, 2 * k + 2) for k in paired))
    # one batch: the edit buffer is read once, only values that differ are written, and all of them are checked in
    # one read at the end (a 631-command setup took ~40 s writing and reading back every value, 2026-12-22)
    batch = len(cmds) > 4 and hasattr(mixer.aw, 'begin_batch')
    if batch: mixer.aw.begin_batch()
    try:
        for c in cmds:
            if c[0] in awcmd.TRANSPORT:  # recorder and panel keys, in order (e.g. a meter-page button after a disarm)
                awcmd.run(mixer, transport or awlib.Transport(mixer.aw), c)
                if batch and c[0] in ('/aw/key', '/aw/chord'): mixer.aw._refresh()
                continue
            if c[0] in awcmd.MEMORY: awcmd.run(mixer, None, c); continue
            nkeys, fn = awosc.HANDLERS[c[0]]
            keys, rest = c[1:1 + nkeys], c[1 + nkeys:]
            try:
                fn(mixer, keys, rest[0] if rest else None)
            except (AWError, ValueError, KeyError, IndexError) as e:
                raise AWError('%s %s: %s' % (c[0], ' '.join(map(str, c[1:])), e))
        for c, want in sorted(dyn_types(spec).items()):      # in a batch: from the copy read after the recalls
            got = mixer.dyn(c)['type']
            if got != want:
                raise AWError('%s dynamics are %s, not %s: %s is one of a stereo pair on the AW, and a pair shares its '
                              'dynamics type (give both the same type, or unpair them on the AW)' % (c, got, want, c))
        if batch: mixer.aw.end_batch()
    finally:
        if batch: mixer.aw._cache = None
    return len(cmds)


class Bridge:
    def __init__(self, aw, bars=None, forever=False, verbose=True, log=print, surface=None, moves=None, journal=None):
        self.aw, self.m, self.log, self.verbose = aw, Mixer(aw), log, verbose
        self.surface = surface       # awsurface.Surface: REMOTE B moves go to the score's "AW Surface" port
        self.transport = awlib.Transport(aw, pump=False)     # fed with the clock by whoever reads the port
        relay = None
        if surface and surface.seq:   # the AW's MIDI clock, Start/Stop, song position go on to the same port, as
            relay = position_relay(surface.seq.send)                 # as read (rustel --midi-clock-in 'AW Surface');
                                                                      # the position goes again before each Continue
        def clock(m):
            if relay: relay(m)                               # first: the follower's timing
            self.transport.feed(m)
        aw.port.on_realtime = clock
        aw.on_write = self.wrote
        self.moves = moves           # a file: every panel move, named and timed (awpanel.py)
        self.applying = False
        self.skipped = 0             # memory writes skipped because the AW already held the value
        def panel_line(s):
            self.log('panel: ' + s)
            if self.moves: self.moves.write(s + '\n'); self.moves.flush()
        self.journal = journal       # awpanel.Journal: the panel moves that /aw/undo can take back
        self.state = None            # the AW's edit buffer as we know it: read at start and after a setup, then
                                     # followed through the moves we forward and the panel moves the AW reports
        self.panel = awpanel.PanelLog(panel_line, journal=journal)
        self.port_lock = threading.Lock()    # held by the setup (its reads) and by the remote reader (each poll)
        self.bars, self.forever = bars, forever
        self.lock = threading.Lock(); raw = aw.port.send
        def send(data):
            with self.lock: raw(data)
        aw.port.send = send
        self.applied = None          # hash of the setup on the AW
        self.mode, self.since = 'waiting', time.monotonic()      # waiting | forward | drop
        self.buffer, self.tick, self.started = [], 0, False
        self.forwarded = self.refused = 0
        self.setup_at = -9.0

    # --- setup (OSC thread)
    def on_setup(self, text):
        h = hashlib.sha1(text.encode()).hexdigest()
        self.setup_at = time.monotonic()
        try:
            spec = json.loads(text)
        except ValueError as e:
            self.mode = 'drop'; self.log('setup failed: not JSON (%s)' % e); return
        if set(spec) == {'cmds'}:                # a live tweak (awtweak.py): apply it, keep forwarding the play's moves
            try: self.do(spec['cmds'])
            except AWError as e: self.log('tweak failed: %s' % e); return
            self.log('tweak applied: %s' % spec['cmds']); return
        if spec.get('bars'): self.bars = int(spec['bars'])
        self.panel.names = {str(k): str(v) for k, v in spec.get('names', {}).items()}
        if h == self.applied:
            self.log('setup unchanged'); self.go_forward(); return
        self.mode = 'drop'; self.buffer = []
        self.log('setup: applying (moves of this play are dropped; play again)')
        try:
            with self.port_lock:
                self.applying = self.transport.pump = True   # the reader waits for port_lock: read here
                try:
                    self.aw.after_batch = None
                    n = apply_setup(self.m, spec, self.log, self.transport)  # moves are dropped meanwhile: only the setup uses the port
                finally:
                    done, self.aw.after_batch = getattr(self.aw, 'after_batch', None), None
                    if done and self.state is not None: self.state[:] = done     # the setup's own final read
                    else: self.load_state()
                    self.drain()                 # what the AW sent meanwhile is logged as 'during setup'
                    self.applying = self.transport.pump = False
        except AWError as e:
            self.log('setup failed: %s' % e); return
        self.applied = h
        self.log('setup applied (%d commands, all checked)' % n)

    def wrote(self, addr, values):
        """The library wrote these bytes (checked): follow them, no reread needed."""
        if self.state is not None: self.state[addr:addr + len(values)] = values

    def do(self, cmds):
        """Run awcmd commands while a play goes on; returns their results. Transport and keys run beside the reader
        thread (the clock keeps flowing); memory commands hold the port, one at a time."""
        part = {v: k for k, v in self.panel.names.items()}      # part names of the playing score -> in<n>
        cmds = [[c[0], part.get(str(c[1]), c[1])] + list(c[2:]) if len(c) > 1 else list(c) for c in cmds]
        for c in cmds:
            if not awcmd.known(c[0]): raise AWError('unknown command %s' % c[0])
        if self.transport.pump is False and self.reader is None:       # no reader thread (tests): read as we wait
            self.transport.pump = True
        out = []
        for c in cmds:
            if c[0] in awcmd.TRANSPORT: out.append(awcmd.run(self.m, self.transport, c)); keys = c[0] in ('/aw/key', '/aw/chord')
            elif c[0] in ('/aw/status', '/aw/snapshot') and self.state is not None:   # from our copy: no read, so no
                m = Mixer(AW(self.aw.port, channel=self.aw.ch + 1)); m.aw._cache = list(self.state)     # clock stall
                out.append(awcmd.run(m, None, c)); keys = False
            else:
                keys = False
                with self.port_lock:
                    self.aw.recalled = False
                    out.append(awcmd.run(self.m, None, c))
                    if self.aw.recalled and self.state is not None: self.load_state()
            if keys and self.state is not None and not self.transport.running:       # a key can change anything
                with self.port_lock: self.load_state()
        return out

    def on_do(self, text, reply):
        reply('/aw/doing')
        try: r = {'ok': self.do(json.loads(text))}
        except (AWError, ValueError, TypeError, IndexError) as e: r = {'error': str(e)}; self.log('command failed: %s' % e)
        reply('/aw/done', json.dumps(r))

    reader = None

    def osc_loop(self, port):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(('127.0.0.1', port))
        while True:
            data, _ = s.recvfrom(65536)          # _ = the sender (undo replies go back to it)
            try:
                msgs = awosc.osc_decode(data)
            except (ValueError, IndexError):
                continue
            for path, args in msgs:
                if path == '/aw/undo':
                    lines = self.undo(str(args[0]) if args else '1')
                    for l in lines: self.log('undo: ' + l)
                    s.sendto(awosc.osc_encode('/aw/undone', '\n'.join(lines)), _); continue
                if path == '/aw/do':             # own thread: a punch takes seconds, and a stop must get through
                    threading.Thread(target=self.on_do, daemon=True, args=(
                        str(args[0]), lambda p, *a, to=_: s.sendto(awosc.osc_encode(p, *a), to))).start(); continue
                if path != '/dirt/play': continue
                kv = dict(zip(args[0::2], args[1::2]))
                if 'awsetup' in kv: self.on_setup(str(kv['awsetup']))

    # --- what the AW reports (reader thread): REMOTE B to the surface, panel moves to the log
    def position(self):
        if self.applying: return 'during setup ' + time.strftime('%H:%M:%S')
        if not self.started: return time.strftime('%H:%M:%S')
        return 'bar %d beat %.2f' % (self.tick // 96 + 1, self.tick % 96 / 24 + 1)

    def load_state(self):
        """Read the whole edit buffer (call with port_lock held)."""
        new = self.aw.snapshot()
        if self.state is None: self.state = new; self.panel.state = new
        else: self.state[:] = new

    def unchanged(self, data):
        """A memory write (parameter change) of values the AW already holds. Each such write makes the AW hold its MIDI
        clock back for a moment (measured 2026-12-22: ~20 ms a write, 129 ms for a burst of 31), so they are skipped."""
        if self.state is None or data[:5] != bytes(self.aw._pc_head(0x10)) or data[5] != 0: return False
        a, body = data[6] << 7 | data[7], data[8:-1]
        vals = [body[2 * i] << 4 | body[2 * i + 1] for i in range(len(body) // 2)]
        return list(self.state[a:a + len(vals)]) == vals

    def track(self, data):
        """Follow a message we sent to the AW in self.state."""
        if self.state is None: return
        for c in awlib.decode_tx(bytes(data), self.aw.ch) or []:
            if c[0] in ('byte', 'bit'): awpanel.apply(self.state, c)

    def undo(self, what='1'):
        """Take back panel moves: '3' = the last three, 'play' = all of this play. Moves changed since are skipped."""
        if self.journal is None or self.state is None: return ['no undo journal']
        with self.port_lock:
            self.drain(0.02); self.panel.flush(force=True)
            def write(a, vals):
                self.aw.write(a, vals, verify=True)
                self.state[a:a + len(vals)] = vals
            try:
                return self.journal.undo(what, lambda a: self.state[a], write)
            except (AWError, ValueError) as e:
                return ['undo failed: %s' % e]

    def drain(self, wait=0.05):
        """Read what the AW sent and pass it on (call with port_lock held)."""
        msgs = list(self.aw.events) + self.aw.port.recv(wait); self.aw.events.clear()
        for msg in msgs:
            changes = awlib.decode_tx(msg, self.aw.ch)
            if changes is None:
                self.panel.write('%-42s unknown message %s' % (self.position(), bytes(msg).hex(' '))); continue
            if self.surface: changes = self.surface.feed(changes)
            self.panel.feed([c for c in changes or [] if c[0] != 'remote'], self.position())

    def remote_loop(self):
        while True:
            with self.port_lock: self.drain(0.01)        # returns as soon as the AW sends (its clock, mostly)
            self.panel.flush()
            time.sleep(0.0005)

    # --- moves (main thread)
    def go_forward(self):
        self.mode = 'forward'
        for data in self.buffer: self.aw.port.send(data); self.track(data); self.forwarded += 1
        self.buffer = []

    def on_cc(self, ch, cc, v):
        if ch == 0 and cc in FACTORY: data, what = bytes([0xB0 | self.aw.ch, cc, v]), 'cc %d=%d' % (cc, v)
        elif ch == 15: data, what = extra(self.aw, cc, v)
        elif ch == 14: data, what = extra_mon(self.aw, cc, v)
        elif ch == 13: data, what = extra_aux(self.aw, cc, v)
        else: data, what = None, None
        if data is None: self.refused += 1; return
        if self.unchanged(data): self.skipped += 1; return
        if self.mode == 'drop': return
        if self.mode == 'waiting': self.buffer.append(data); return
        self.aw.port.send(data); self.track(data); self.forwarded += 1
        if self.verbose: self.log('%-18s bar %d beat %.2f' % (what, self.tick // 96 + 1, self.tick % 96 / 24 + 1))

    def on_start(self):
        self.tick, self.started = 0, True
        self.panel.flush(force=True)
        if self.journal is not None: self.journal.play()
        if self.moves: self.moves.write('--- play started %s\n' % time.strftime('%Y-%m-%d %H:%M:%S')); self.moves.flush()
        if time.monotonic() - self.setup_at > 1.0:       # no setup came with this start (yet)
            self.mode, self.since, self.buffer = 'waiting', time.monotonic(), []
        self.log('start')

    def run(self, osc_port=None):
        if self.journal is not None:
            with self.port_lock: self.load_state()
        self.reader = threading.Thread(target=self.remote_loop, daemon=True); self.reader.start()
        if osc_port: threading.Thread(target=self.osc_loop, args=(osc_port,), daemon=True).start()
        p = subprocess.Popen(['aseqdump', '-p', 'Midi Through'], stdout=subprocess.PIPE, text=True)
        self.log('ready')
        for line in p.stdout:
            if 'Control change' in line and self.started:
                mm = CC_RE.search(line)
                if mm: self.on_cc(*map(int, mm.groups()))
            elif 'Start' in line: self.on_start()
            elif 'Clock' in line and self.started:
                if self.mode == 'waiting' and time.monotonic() - self.since > 0.5: self.go_forward()   # no setup
                if self.tick % 96 == 0: self.log('bar %d' % (self.tick // 96 + 1))
                self.tick += 1
                if self.mode == 'forward' and self.bars and not self.forever and self.tick > self.bars * 96: break
        p.terminate()
        time.sleep(self.panel.rest); self.panel.flush(force=True)
        self.log('done, %d moves forwarded, %d refused' % (self.forwarded, self.refused))


def bridge(aw, end_bars, verbose=False):
    """For conductors that set the AW up themselves: forward moves for end_bars bars."""
    b = Bridge(aw, bars=end_bars, verbose=verbose)
    b.run()
    return b.forwarded, b.refused


def main(argv=None):
    import argparse
    a = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    a.add_argument('--osc-port', type=int, default=57140)
    a.add_argument('--bars', type=int, help='stop after this many bars (the setup can set it)')
    a.add_argument('--no-start', action='store_true', help='forward moves from the first one on: for a score that follows the AW (it sends no Start of its own)')
    a.add_argument('--forever', action='store_true', help='keep bridging across plays (live use)')
    a.add_argument('--quiet', action='store_true')
    a.add_argument('--no-surface', action='store_true', help='don\'t pass REMOTE B moves to the "AW Surface" port')
    a.add_argument('--moves', default=os.path.join(os.environ.get('XDG_STATE_HOME', os.path.expanduser('~/.local/state')),
                                                   'aw2816', 'moves.log'),
                   help='append every panel move here, named and timed (default ~/.local/state/aw2816/moves.log)')
    o = a.parse_args(argv)
    lk = threading.Lock()
    def log(s):
        with lk: print(s, flush=True)       # two threads log: keep lines whole
    surface = None
    if not o.no_surface:
        try:
            import alsaseq, awsurface
            surface = awsurface.Surface(seq=alsaseq.SeqPort('AW Surface'))
            log('REMOTE B faders/ON keys -> ALSA port "AW Surface" (midin(\'AW Surface\') in the score)')
        except OSError as e:
            log('no surface port: %s' % e)
    os.makedirs(os.path.dirname(os.path.abspath(o.moves)), exist_ok=True)
    with open(o.moves, 'a') as moves:
        log('panel moves -> %s, undo: ./lab aw undo' % o.moves)
        b = Bridge(AW(RawMidi()), bars=o.bars, forever=o.forever, verbose=not o.quiet, log=log, surface=surface,
               moves=moves, journal=awpanel.Journal(awpanel.JOURNAL))
        if o.no_start: b.started, b.mode = True, 'forward'
        b.run(o.osc_port)


if __name__ == '__main__':
    main()

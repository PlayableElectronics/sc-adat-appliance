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
  Anything else is refused, including the all-notes-off Rustel sends on every channel when it stops.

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
import awlib, awosc
from awlib import AW, AWError, Mixer, RawMidi, db_to_fader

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
    """{'in1': 'GATE', ...}: the dynamics type each input asks for."""
    return {'in%d' % int(n): str(d['dyn'].get('type', 'COMP')).upper()
            for n, d in spec.get('inputs', {}).items() if d.get('dyn')}


def setup_commands(spec):
    """Expand a setup description into awosc.py commands, in a safe order (faders down first)."""
    OFF = -99
    ins = {int(n): d for n, d in spec.get('inputs', {}).items()}
    for n in ins:
        if not 1 <= n <= 8: raise AWError('inputs are 1-8')
    cmds = [['/aw/fader', 'in%d' % n, OFF] for n in sorted(ins)]
    # dynamics types first: a library recall on one input of a stereo pair loads both, so it would wipe the
    # partner's parameters if they were already written (apply_setup checks the types at the end)
    cmds += [['/aw/dyn/type', c, k] for c, k in sorted(dyn_types(spec).items())]
    for n, d in sorted(ins.items()):
        c = 'in%d' % n
        if 'src' in d: cmds.append(['/aw/insrc', n, d['src']])
        cmds += strip_commands(c, d.get('eq'), d.get('dyn'))
        cmds += [['/aw/delay/on', c, 0],
                 ['/aw/pan', c, int(d.get('pan', 0))], ['/aw/route', c, 'st', 1], ['/aw/on', c, 1]]
        cmds += [['/aw/route', c, 'bus%d' % b, 0] for b in range(1, 9)]
        sends = {int(a): s for a, s in d.get('sends', {}).items()}
        for a in range(1, 7):
            s = sends.get(a)
            cmds += [['/aw/send', c, a, OFF if s is None or s.get('db') is None else float(s['db'])],
                     ['/aw/send/on', c, a, int(s is not None)]]
            if s is not None: cmds.append(['/aw/send/post', c, a, int(s.get('post', True))])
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
        if c[0] not in awosc.HANDLERS: raise AWError('unknown command %s' % c[0])
    return cmds


def apply_setup(mixer, spec, log=print):
    """Run a setup; every write is read back by the library. Raises AWError on the first failure."""
    cmds = setup_commands(spec)
    for c in cmds:
        nkeys, fn = awosc.HANDLERS[c[0]]
        keys, rest = c[1:1 + nkeys], c[1 + nkeys:]
        try:
            fn(mixer, keys, rest[0] if rest else None)
        except (AWError, ValueError, KeyError, IndexError) as e:
            raise AWError('%s %s: %s' % (c[0], ' '.join(map(str, c[1:])), e))
    for c, want in sorted(dyn_types(spec).items()):
        got = mixer.dyn(c)['type']
        if got != want:
            raise AWError('%s dynamics are %s, not %s: %s is one of a stereo pair on the AW, and a pair shares its '
                          'dynamics type (give both the same type, or unpair them on the AW)' % (c, got, want, c))
    return len(cmds)


class Bridge:
    def __init__(self, aw, bars=None, forever=False, verbose=True, log=print, surface=None):
        self.aw, self.m, self.log, self.verbose = aw, Mixer(aw), log, verbose
        self.surface = surface       # awsurface.Surface: REMOTE B moves go to the score's "AW Surface" port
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
        if spec.get('bars'): self.bars = int(spec['bars'])
        if h == self.applied:
            self.log('setup unchanged'); self.go_forward(); return
        self.mode = 'drop'; self.buffer = []
        self.log('setup: applying (moves of this play are dropped; play again)')
        try:
            with self.port_lock:
                n = apply_setup(self.m, spec, self.log)  # moves are dropped meanwhile: only the setup uses the port
        except AWError as e:
            self.log('setup failed: %s' % e); return
        self.applied = h
        self.log('setup applied (%d commands, all checked)' % n)

    def osc_loop(self, port):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(('127.0.0.1', port))
        while True:
            data, _ = s.recvfrom(65536)
            try:
                msgs = awosc.osc_decode(data)
            except (ValueError, IndexError):
                continue
            for path, args in msgs:
                if path != '/dirt/play': continue
                kv = dict(zip(args[0::2], args[1::2]))
                if 'awsetup' in kv: self.on_setup(str(kv['awsetup']))

    # --- REMOTE B surface (reader thread)
    def remote_loop(self):
        while True:
            with self.port_lock:
                msgs = list(self.aw.events) + self.aw.port.recv(0.02); self.aw.events.clear()
            for msg in msgs: self.surface.feed(awlib.decode_tx(msg, self.aw.ch))
            time.sleep(0.005)

    # --- moves (main thread)
    def go_forward(self):
        self.mode = 'forward'
        for data in self.buffer: self.aw.port.send(data); self.forwarded += 1
        self.buffer = []

    def on_cc(self, ch, cc, v):
        if ch == 0 and cc in FACTORY: data, what = bytes([0xB0 | self.aw.ch, cc, v]), 'cc %d=%d' % (cc, v)
        elif ch == 15: data, what = extra(self.aw, cc, v)
        else: data, what = None, None
        if data is None: self.refused += 1; return
        if self.mode == 'drop': return
        if self.mode == 'waiting': self.buffer.append(data); return
        self.aw.port.send(data); self.forwarded += 1
        if self.verbose: self.log('%-18s bar %d beat %.2f' % (what, self.tick // 96 + 1, self.tick % 96 / 24 + 1))

    def on_start(self):
        self.tick, self.started = 0, True
        if time.monotonic() - self.setup_at > 1.0:       # no setup came with this start (yet)
            self.mode, self.since, self.buffer = 'waiting', time.monotonic(), []
        self.log('start')

    def run(self, osc_port=None):
        if osc_port: threading.Thread(target=self.osc_loop, args=(osc_port,), daemon=True).start()
        if self.surface: threading.Thread(target=self.remote_loop, daemon=True).start()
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
    a.add_argument('--forever', action='store_true', help='keep bridging across plays (live use)')
    a.add_argument('--quiet', action='store_true')
    a.add_argument('--no-surface', action='store_true', help='don\'t pass REMOTE B moves to the "AW Surface" port')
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
    Bridge(AW(RawMidi()), bars=o.bars, forever=o.forever, verbose=not o.quiet, log=log, surface=surface).run(o.osc_port)


if __name__ == '__main__':
    main()

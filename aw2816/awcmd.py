"""One command layer for everything that drives the AW2816: the MCP server, ./lab aw, awtweak and the score bridge.

A command is a list, as in awosc.py: ["/aw/fader", "in1", -10], ["/aw/locate", 12.5], ["/aw/key", "PAN", "F3"].
Session().do([...]) runs a list of them: straight on the AW's MIDI port when it is free, else through the running
awbridge.py (OSC /aw/do on UDP 57140), so callers never care who holds the port."""
import errno, json, os, socket, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import awlib, awosc
from awlib import AW, AWError, Mixer, RawMidi, Transport

BRIDGE_PORT = 57140


def _mmc(t, a):
    c, arg = str(a[0]).lower(), a[1] if len(a) > 1 else None
    f = {'stop': t.stop, 'play': t.play, 'punchin': t.punch_in, 'punchout': t.punch_out}.get(c)
    if f: return f()
    if c in ('record', 'rec'): return t.punch_in() if t.is_running() else t.record()
    if c == 'locate': return t.locate(arg or 0)
    if c == 'arm': return t.arm(arg or 'none')
    with t.lock: t._send(c, arg); t.sleep(0.05)               # ff, rew, pause
    return c


def _keys(t, a):
    for k in a:
        if str(k).upper() not in awlib.KEYS: raise AWError('unknown key %s' % k)
    for k in a: t.aw.key(str(k))
    return 'pressed ' + ' '.join(map(str, a))


# transport and keys: they send and listen to the clock, never read memory, so they run while the bridge keeps reading
TRANSPORT = {
    '/aw/mmc': _mmc, '/aw/play': lambda t, a: t.play(), '/aw/stop': lambda t, a: t.stop(),
    '/aw/record': lambda t, a: t.record(), '/aw/locate': lambda t, a: t.locate(a[0]), '/aw/arm': lambda t, a: t.arm(a[0]),
    '/aw/punch/in': lambda t, a: t.punch_in(), '/aw/punch/out': lambda t, a: t.punch_out(),
    '/aw/punch': lambda t, a: t.punch(a[0], a[1], a[2], **(a[3] if len(a) > 3 else {})),
    '/aw/autopunch': lambda t, a: t.auto_punch(a[0], a[1], a[2], **(a[3] if len(a) > 3 else {})),
    '/aw/take/undo': lambda t, a: t.undo_take(), '/aw/take/redo': lambda t, a: t.redo_take(),
    '/aw/mark': lambda t, a: t.mark(), '/aw/key': _keys, '/aw/chord': lambda t, a: t.aw.chord(str(a[0]), str(a[1])),
    '/aw/position': lambda t, a: position(t),
}


def position(t):
    run = t.is_running()
    beats = None if t.spp is None else round(t.spp / 4 + (t.ticks / 24 if run else 0), 2)
    return {'running': run, 'beats': beats}                       # quarter notes from the song's start, once it was heard


def status(m):
    """The whole mix in one read (1 s), or free from the bridge's copy."""
    aw = m.aw; own = aw._cache is None
    if own: aw._cache = aw.snapshot()
    try:
        ch = lambda c, **k: {'db': m.fader(c)['db'], 'on': m.on(c), **k}
        sends = lambda c: {'aux%d' % a: s['db'] for a in range(1, 7) for s in [m.send(c, a)] if s['on'] and s['db'] is not None}
        strip = lambda c: ch(c, pan=m.pan(c), eq=m.eq_on(c), dyn=m.dyn(c)['type'] if m.dyn_on(c) else False, sends=sends(c))
        return {'title': m.title(),
                'inputs': {'in%d' % i: {'source': m.input_source(i), **strip('in%d' % i),
                                        'to': [d for d in ['st'] + ['bus%d' % b for b in range(1, 9)] if m.route('in%d' % i, d)]}
                           for i in range(1, 9)},
                'tracks': {'mon%d' % i: {'records': m.rec_input(i), **strip('mon%d' % i)} for i in range(1, 17)},
                'returns': {'rtn%d' % i: ch('rtn%d' % i) for i in (1, 2)},
                'masters': {c: m.fader(c)['db'] for c in ['st'] + ['aux%d' % i for i in range(1, 7)] + ['bus%d' % i for i in range(1, 9)]},
                'fx': [{'type': i['type_name'], 'mix': i['mix'], 'params': i['params'], 'bypass': m.fx_bypass(n),
                        'input': m.effect_input(n)} for n in (1, 2) for i in [m.fx_info(n)]],
                'omni_out': [m.omni_out(i) for i in range(1, 5)], 'slot_out': [m.slot_out(i) for i in range(1, 9)]}
    finally:
        if own: aw._cache = None


def _scene(m, a): m.scene_recall(int(a[0])); return 'recalled scene %d' % int(a[0])


MEMORY = {
    '/aw/status': lambda m, a: status(m),
    '/aw/scene/recall': _scene,
    '/aw/extfx': lambda m, a: m.ext_fx(a[0], **(a[1] if len(a) > 1 else {})),
    '/aw/extfx/off': lambda m, a: m.ext_fx_off(a[0]),
    '/aw/channel': lambda m, a: channel(m, str(a[0]), a[1]),
    '/aw/snapshot': lambda m, a: list(m.aw._cache or m.aw.snapshot()),
    '/aw/restore': lambda m, a: '%d bytes rewritten, verified' % m.aw.restore(a[0]),
}


def channel(m, c, d):
    """Several settings of one channel at once: {db, on, pan, eq_on, dyn_on, sends: {aux: dB | null}, route: {dest: bool},
    eq: {band: {...}}, dyn: {type, ...}}. Returns what it set, as read back."""
    bad = set(d) - {'db', 'on', 'pan', 'eq_on', 'dyn_on', 'sends', 'route', 'eq', 'dyn'}
    if bad: raise AWError('channel: unknown %s' % ', '.join(sorted(bad)))
    out = {}
    if 'on' in d: out['on'] = m.on(c, bool(d['on']))
    if 'pan' in d: out['pan'] = m.pan(c, d['pan'])
    for dest, on in d.get('route', {}).items(): out.setdefault('route', {})[dest] = m.route(c, dest, bool(on))
    for band, e in d.get('eq', {}).items(): out.setdefault('eq', {})[band] = m.eq(c, band, **e)
    if d.get('eq') and 'eq_on' not in d: m.eq_on(c, True)
    if d.get('dyn'):
        e = dict(d['dyn'])
        if 'type' in e: m.dyn_type(c, e.pop('type'))
        out['dyn'] = m.dyn(c, **e)
        if 'dyn_on' not in d: m.dyn_on(c, True)
    if 'eq_on' in d: out['eq_on'] = m.eq_on(c, bool(d['eq_on']))
    if 'dyn_on' in d: out['dyn_on'] = m.dyn_on(c, bool(d['dyn_on']))
    for aux, db in d.get('sends', {}).items():
        a = int(str(aux).lower().replace('aux', ''))
        s = m.send(c, a, **({'on': False} if db is None else {'db': float(db), 'on': True}))
        out.setdefault('sends', {})['aux%d' % a] = s['db'] if s['on'] else None
    if 'db' in d: out['db'] = m.fader(c, **({'raw': 0} if d['db'] is None else {'db': float(d['db'])}))['db']
    return out


def known(path): return path in TRANSPORT or path in MEMORY or path in awosc.HANDLERS


def run(mixer, transport, c):
    """Run one command and return its result."""
    path, a = c[0], list(c[1:])
    try:
        if path in TRANSPORT: return TRANSPORT[path](transport, a)
        if path in MEMORY: return MEMORY[path](mixer, a)
        if path not in awosc.HANDLERS: raise AWError('unknown command')
        n, fn = awosc.HANDLERS[path]
        if len(a) < n: raise AWError('needs %d argument(s) before the value' % n)
        got = fn(mixer, a[:n], a[n] if len(a) > n else None)
        got = [None if isinstance(x, float) and x == float('-inf') else x for x in got]
        return got[0] if len(got) == 1 else got
    except (AWError, ValueError, KeyError, IndexError, TypeError) as e:
        raise AWError('%s %s: %s' % (path, ' '.join(str(x)[:60] for x in a), e if isinstance(e, AWError) else repr(e)))


class Session:
    """do(commands) -> results. Direct when the MIDI port is free, else through the bridge. Close it (or use `with`) so
    the port is free for others."""

    def __init__(self, dev=None, bridge_port=BRIDGE_PORT):
        self.sock = self.port = None
        try:
            self.port = RawMidi(dev)
            self.mixer = Mixer(AW(self.port)); self.transport = Transport(self.mixer.aw)
            self.via = 'direct'
        except AWError as e:
            if e.__cause__ is None or e.__cause__.errno not in (errno.EBUSY, errno.EAGAIN): raise
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); self.sock.connect(('127.0.0.1', bridge_port))
            self.via = 'bridge'

    def do(self, cmds, timeout=60):
        bad = [c[0] for c in cmds if not known(c[0])]
        if bad: raise AWError('unknown command %s' % ', '.join(map(str, bad)))
        if self.port: return [run(self.mixer, self.transport, c) for c in cmds]
        try:
            self.sock.settimeout(3); self.sock.send(awosc.osc_encode('/aw/do', json.dumps(cmds)))
            path, args = awosc.osc_decode(self.sock.recv(65536))[0]            # "got it" at once, the results later
            if path != '/aw/doing': raise AWError('unexpected answer from the bridge: %s' % path)
            self.sock.settimeout(timeout)
            r = json.loads(awosc.osc_decode(self.sock.recv(65536))[0][1][0])
        except (socket.timeout, ConnectionRefusedError):
            raise AWError('the MIDI port is busy and no (new) awbridge.py answers on UDP %d' % self.sock.getpeername()[1])
        if 'error' in r: raise AWError(r['error'])
        return r['ok']

    def close(self):
        for x in (self.port, self.sock):
            if x: x.close()

    def __enter__(self): return self
    def __exit__(self, *_): self.close()

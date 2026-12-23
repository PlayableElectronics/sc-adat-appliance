#!/usr/bin/env python3
"""awosc: OSC <-> AW2816 bridge (UDP).

Every message without a value is a query; every message with a value sets and is answered with
the resulting value, on the same path, to the sender. Errors come back as /aw/error path message.

  /aw/ping                                  -> /aw/pong
  /aw/fader   s:ch [f:dB]                    ch = in1-8 mon1-16 rtn1-2 st aux1-6 bus1-8 (dB < -80 = off)
  /aw/on      s:ch [i:0/1]                   /aw/pan  s:ch [i:-16..16]
  /aw/send    s:ch i:aux [f:dB]              /aw/send/on s:ch i:aux [i]   /aw/send/post s:ch i:aux [i]
  /aw/route   s:ch s:bus1-8|st [i]           /aw/fade s:ch [f:seconds]
  /aw/phase /aw/eq/on /aw/dyn/on /aw/delay/on  s:ch [i]
  /aw/insrc   i:n [s:AD1-8|SLOT1-8]          /aw/slot i:n [s:src]   /aw/omni i:n [s:src]
  /aw/fx      i:fx                           -> /aw/fx i:fx s:json
  /aw/fx/load i:fx s|i:program               /aw/fx/param i:fx s:name [f|s:value]
  /aw/fx/bypass i:fx [i:0/1]
  /aw/scene/recall i:n                       /aw/key s:KEY ...
  /aw/play /aw/stop /aw/record  /aw/locate f:secs  /aw/arm s:tracks  /aw/punch/in /aw/punch/out  /aw/punch f f s:tracks
  /aw/autopunch f f s:tracks  /aw/take/undo /aw/take/redo  /aw/mark  /aw/status  /aw/extfx i:aux s:json   (awcmd.py)
  /aw/subscribe [i:port]                     panel changes -> /aw/changed i:addr i:value, /aw/bit i:addr i:bit i:0/1
                                             readable too: /aw/fader s:ch f:dB, /aw/on s:ch i:0/1, /aw/pan s:in i:-16..16
                                             anything not decoded -> /aw/raw s:hex
                                             REMOTE B moves -> /aw/remote i:strip s:fader|on i:value
--mixer HOST:PORT sends REMOTE B faders/ON keys to the appliance mixer (awsurface.py).
Bursts are coalesced: only the newest value per control is written.
"""
import argparse, json, os, select, socket, struct, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import awlib
from awlib import AW, AWError, Mixer, RawMidi


# ---------------------------------------------------------------- OSC codec
def _pad(b):
    return b + b'\0' * ((4 - len(b) % 4) % 4)


def osc_encode(path, *args):
    tags, data = ',', b''
    for v in args:
        if isinstance(v, bool): v = int(v)
        if isinstance(v, int): tags += 'i'; data += struct.pack('>i', v)
        elif isinstance(v, float): tags += 'f'; data += struct.pack('>f', v)
        elif v is None: tags += 'N'
        else: tags += 's'; data += _pad(str(v).encode() + b'\0')
    return _pad(path.encode() + b'\0') + _pad(tags.encode() + b'\0') + data


def _str(data, pos):
    end = data.index(b'\0', pos)
    return data[pos:end].decode(), (end + 4) & ~3


def osc_decode(data):
    """Returns a list of (path, args); bundles are flattened."""
    if data.startswith(b'#bundle\0'):
        out, pos = [], 16
        while pos + 4 <= len(data):
            n = struct.unpack('>i', data[pos:pos + 4])[0]; pos += 4
            out += osc_decode(data[pos:pos + n]); pos += n
        return out
    path, pos = _str(data, 0)
    if pos >= len(data): return [(path, [])]
    tags, pos = _str(data, pos)
    args = []
    for t in tags[1:]:
        if t == 'i': args.append(struct.unpack('>i', data[pos:pos + 4])[0]); pos += 4
        elif t == 'f': args.append(round(struct.unpack('>f', data[pos:pos + 4])[0], 4)); pos += 4
        elif t == 's': s, pos = _str(data, pos); args.append(s)
        elif t == 'T': args.append(1)
        elif t == 'F': args.append(0)
        elif t == 'N': args.append(None)
        else: raise ValueError('unsupported OSC type %r' % t)
    return [(path, args)]


# ---------------------------------------------------------------- dispatch
def _db(r):
    return float('-inf') if r['db'] is None else float(r['db'])


def _lvl(v):
    return {'raw': 0} if float(v) < -80 else {'db': float(v)}


# path -> (number of key args, handler(mixer, keys, value) -> reply args after keys)
def _osc(v):
    """A value OSC can carry: bools as 0/1, numbers as they are, the rest as text."""
    if isinstance(v, bool): return int(v)
    return v if isinstance(v, (int, float)) else str(v)


HANDLERS = {
    '/aw/fader': (1, lambda m, k, v: [_db(m.fader(k[0], **({} if v is None else _lvl(v))))]),
    '/aw/on': (1, lambda m, k, v: [int(m.on(k[0], None if v is None else bool(v)))]),
    '/aw/pan': (1, lambda m, k, v: [m.pan(k[0], v)]),
    '/aw/send': (2, lambda m, k, v: [_db(m.send(k[0], int(k[1]), **({} if v is None else _lvl(v))))]),
    '/aw/send/on': (2, lambda m, k, v: [int(m.send(k[0], int(k[1]), on=None if v is None else bool(v))['on'])]),
    '/aw/send/post': (2, lambda m, k, v: [int(m.send(k[0], int(k[1]), post=None if v is None else bool(v))['post'])]),
    '/aw/route': (2, lambda m, k, v: [int(m.route(k[0], k[1], None if v is None else bool(v)))]),
    '/aw/fade': (1, lambda m, k, v: [float(m.fade(k[0], v))]),
    '/aw/phase': (1, lambda m, k, v: [int(m.phase(k[0], None if v is None else bool(v)))]),
    '/aw/eq/on': (1, lambda m, k, v: [int(m.eq_on(k[0], None if v is None else bool(v)))]),
    '/aw/dyn/on': (1, lambda m, k, v: [int(m.dyn_on(k[0], None if v is None else bool(v)))]),
    '/aw/eq': (3, lambda m, k, v: [_osc(m.eq(k[0], k[1], **({} if v is None else {k[2]: v}))
                                       .get('on' if k[2] == 'filt' else k[2]))]),
    '/aw/dyn': (2, lambda m, k, v: [_osc(m.dyn(k[0], **({} if v is None else {k[1]: v})).get(k[1]))]),
    '/aw/dyn/type': (1, lambda m, k, v: [str(m.dyn(k[0])['type'] if v is None else m.dyn_type(k[0], v))]),
    '/aw/delay/on': (1, lambda m, k, v: [int(m.delay_on(k[0], None if v is None else bool(v)))]),
    '/aw/insrc': (1, lambda m, k, v: [str(m.input_source(int(k[0]), v))]),
    '/aw/slot': (1, lambda m, k, v: [str(m.slot_out(int(k[0]), v))]),
    '/aw/omni': (1, lambda m, k, v: [str(m.omni_out(int(k[0]), v))]),
    '/aw/recin': (1, lambda m, k, v: [str(m.rec_input(int(k[0]), v))]),
    '/aw/mmc': (1, lambda m, k, v: [m.mmc(k[0], v)]),
    '/aw/fx': (1, lambda m, k, v: [json.dumps(m.fx_info(int(k[0])))]),
    '/aw/fx/load': (1, lambda m, k, v: [m.fx_load(int(k[0]), v)['type_name']]),
    '/aw/fx/bypass': (1, lambda m, k, v: [int(m.fx_bypass(int(k[0]), None if v is None else bool(v)))]),
    '/aw/fx/param': (2, lambda m, k, v: [_osc_val(m.fx_param(int(k[0]), k[1], v))]),
}
FADER_ADDRS = {}
for _i in range(8): FADER_ADDRS[33 + _i] = 'in%d' % (_i + 1)
for _i in range(16): FADER_ADDRS[41 + _i] = 'mon%d' % (_i + 1)
FADER_ADDRS.update({57: 'rtn1', 58: 'rtn2', 59: 'st'})
for _i in range(6): FADER_ADDRS[60 + _i] = 'aux%d' % (_i + 1)
for _i in range(8): FADER_ADDRS[66 + _i] = 'bus%d' % (_i + 1)


def _osc_val(v):
    return v if isinstance(v, (int, float, str)) else str(v)


class Bridge:
    transport = None

    def __init__(self, mixer, sock, log=None, surface=None):
        self.m, self.sock, self.log = mixer, sock, log or (lambda *a: None)
        self.subscribers = set()
        self.surface = surface          # awsurface.Surface: REMOTE B faders/ON keys go there

    def reply(self, addr, path, *args):
        try:
            self.sock.sendto(osc_encode(path, *args), addr)
        except OSError as e:
            self.log('reply to %s failed: %s' % (addr, e))

    def handle(self, path, args, addr):
        """Run one message. Returns True when handled."""
        try:
            if path == '/aw/ping': self.reply(addr, '/aw/pong'); return True
            if path == '/aw/subscribe':
                target = (addr[0], int(args[0])) if args else addr
                self.subscribers.add(target); self.reply(addr, '/aw/subscribed', target[1]); return True
            if path == '/aw/unsubscribe':
                self.subscribers.discard((addr[0], int(args[0])) if args else addr); return True
            if path == '/aw/scene/recall':
                self.m.scene_recall(int(args[0])); self.reply(addr, path, int(args[0])); return True
            if path == '/aw/key':
                for k in args:
                    if str(k).upper() not in awlib.KEYS: raise AWError('unknown key %s' % k)
                for k in args: self.m.aw.key(str(k))
                self.reply(addr, path, *args); return True
            import awcmd                                     # recorder, external effects, status (JSON answers)
            if path in awcmd.TRANSPORT or path in awcmd.MEMORY:
                if self.transport is None: self.transport = awlib.Transport(self.m.aw)
                r = awcmd.run(self.m, self.transport, [path] + [json.loads(a) if str(a)[:1] in '{[' else a for a in args])
                self.reply(addr, path, r if isinstance(r, (str, int, float)) else json.dumps(r)); return True
            if path not in HANDLERS: raise AWError('unknown path')
            nkeys, fn = HANDLERS[path]
            if len(args) < nkeys: raise AWError('needs %d argument(s) before the value' % nkeys)
            keys, rest = args[:nkeys], args[nkeys:]
            value = rest[0] if rest else None
            self.reply(addr, path, *keys, *fn(self.m, keys, value))
        except (AWError, ValueError, KeyError, IndexError) as e:
            self.reply(addr, '/aw/error', path, str(e))
        return True

    @staticmethod
    def coalesce(batch):
        """Keep the newest message per (path, keys); queries and other paths are kept in order."""
        last = {}
        for i, (path, args, addr) in enumerate(batch):
            if path in HANDLERS and len(args) > HANDLERS[path][0]:
                last[(path, tuple(args[:HANDLERS[path][0]]))] = i
        keep = []
        for i, (path, args, addr) in enumerate(batch):
            if path in HANDLERS and len(args) > HANDLERS[path][0]:
                if last[(path, tuple(args[:HANDLERS[path][0]]))] != i: continue
            keep.append((path, args, addr))
        return keep

    def feedback(self, msgs):
        """Forward the AW's own reports of panel moves (Parameter Changes and CCs) to subscribers,
        and REMOTE B moves to the surface (and to subscribers as /aw/remote i:strip s:fader|on i:value)."""
        if not self.subscribers and not self.surface: return
        out = []
        for msg in msgs:
            changes = awlib.decode_tx(msg, self.m.aw.ch)
            if changes:
                for c in changes:
                    if c[0] == 'remote': out.append(('/aw/remote',) + tuple(c[1:]))
                if self.surface: changes = self.surface.feed(changes)
                else: changes = [c for c in changes if c[0] != 'remote']
            if changes is None:
                out.append(('/aw/raw', msg.hex(' '))); continue
            for c in changes:
                if c[0] == 'bit':
                    _, a, b, v = c
                    out.append(('/aw/bit', a, b, v))
                    if (a, b) in awlib.ON_BITS: out.append(('/aw/on', awlib.ON_BITS[(a, b)], v))
                    continue
                _, a, v = c
                out.append(('/aw/changed', a, v))
                if a in FADER_ADDRS:
                    db = awlib.master_to_db(v) if a >= 59 else awlib.fader_to_db(v)
                    out.append(('/aw/fader', FADER_ADDRS[a], float('-inf') if db is None else float(db)))
                if 356 <= a < 364: out.append(('/aw/pan', 'in%d' % (a - 355), v - 16))
        for s in list(self.subscribers):
            for m in out: self.reply(s, *m)
        return out

    def serve(self, stop=lambda: False):
        while not stop():
            fds = [self.sock] + ([self.m.aw.port] if self.m.aw.port.fileno() >= 0 else [])
            r, _, _ = select.select(fds, [], [], 0.2)
            if self.sock in r:
                batch = []
                while True:
                    try:
                        data, addr = self.sock.recvfrom(65536)
                    except BlockingIOError:
                        break
                    try:
                        batch += [(p, a, addr) for p, a in osc_decode(data)]
                    except (ValueError, IndexError, struct.error) as e:
                        self.log('bad OSC from %s: %s' % (addr, e))
                for path, args, addr in self.coalesce(batch):
                    self.handle(path, args, addr)
            if self.m.aw.events or any(x is not self.sock for x in r):
                self.m.aw.poll(0)
                msgs = list(self.m.aw.events); self.m.aw.events.clear()
                self.feedback(msgs)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--host', default='127.0.0.1', help='listen address (default 127.0.0.1)')
    p.add_argument('--port', type=int, default=9216)
    p.add_argument('--dev', default=None)
    p.add_argument('--channel', type=int, default=1)
    p.add_argument('--mixer', metavar='HOST:PORT', help='REMOTE B faders/ON keys drive the appliance mixer groups '
                   '(mixerctl, usually 127.0.0.1:57120)')
    p.add_argument('--surface-port', action='store_true', help='also send REMOTE B moves to the ALSA port "AW Surface"')
    a = p.parse_args(argv)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((a.host, a.port)); sock.setblocking(False)
    mixer = Mixer(AW(RawMidi(a.dev), channel=a.channel))
    log = lambda s: print(time.strftime('%H:%M:%S'), s, file=sys.stderr, flush=True)
    log('awosc listening on %s:%d, AW2816 on %s channel %d' % (a.host, a.port, mixer.aw.port.dev, a.channel))
    surface = None
    if a.mixer or a.surface_port:
        import awsurface
        seq = None
        if a.surface_port:
            import alsaseq
            seq = alsaseq.SeqPort('AW Surface')
        surface = awsurface.Surface(awsurface.parse_hostport(a.mixer) if a.mixer else None, seq, log)
        log('REMOTE B surface -> %s' % ', '.join(x for x in ((a.mixer and 'mixer ' + a.mixer),
                                                             (a.surface_port and 'ALSA port "AW Surface"')) if x))
    try:
        Bridge(mixer, sock, log, surface).serve()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == '__main__':
    sys.exit(main())

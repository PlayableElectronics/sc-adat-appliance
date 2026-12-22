"""awpanel.py: a readable, timed log of what is done on the AW2816's panel.

The AW reports panel moves (Parameter Change TX, CTL TX); awlib.decode_tx turns them into ('byte', addr, value)
and ('bit', addr, bit, 0/1). Here they get names in real units:

    bar 37 beat 2.50 .. bar 38 beat 1.00   in3 (clap) AUX6 send  -12.0 -> -20.0 dB

A burst (a fader sweep sends one message per step) becomes one line: the first value, the last, and where it
started and ended. Values written over MIDI (a score's moves, a setup) are not echoed by the AW, so the log
holds only what hands did.
"""
import json, os, time

import awlib

STATE = os.path.join(os.environ.get('XDG_STATE_HOME', os.path.expanduser('~/.local/state')), 'aw2816')
JOURNAL = os.path.join(STATE, 'undo.jsonl')

ORDER = ['in%d' % i for i in range(1, 9)] + ['mon%d' % i for i in range(1, 17)] + ['rtn1', 'rtn2', 'st']
FADERS = {33 + i: 'in%d' % (i + 1) for i in range(8)}
FADERS.update({41 + i: 'mon%d' % (i + 1) for i in range(16)})
FADERS.update({57: 'rtn1', 58: 'rtn2', 59: 'st'})
FADERS.update({60 + i: 'aux%d' % (i + 1) for i in range(6)})
FADERS.update({66 + i: 'bus%d' % (i + 1) for i in range(8)})
DYN_BYTES = ['key/link', 'type', 'threshold', 'attack', 'gain/range/width', 'release/hold', 'ratio/decay', 'knee/gain']


def signed(v): return v - 256 if v > 127 else v


def db_text(db): return 'off' if db is None else '%+.1f dB' % db if db else '0.0 dB'


def describe(change, names=None):
    """('byte', addr, v) or ('bit', addr, bit, v) -> (control, value text, number or None). names: {'in3': 'clap'}."""
    names = names or {}
    ch = lambda c: '%s (%s)' % (c, names[c]) if c in names else c
    if change[0] == 'bit':
        _, a, b, v = change
        if (a, b) in awlib.ON_BITS: return ch(awlib.ON_BITS[(a, b)]) + ' ON', 'on' if v else 'off', v
        if a == 479 and b < 8: return ch('in%d' % (b + 1)) + ' EQ', 'on' if v else 'off', v
        if a == 917 and b < 8: return ch('in%d' % (b + 1)) + ' dynamics', 'on' if v else 'off', v
        if a == 421 and b < 8: return ch('in%d' % (b + 1)) + ' delay', 'on' if v else 'off', v
        if a == 387 and b < 8: return ch('in%d' % (b + 1)) + ' phase', 'reverse' if v else 'normal', v
        if a == 351 and b < 8: return ch('in%d' % (b + 1)) + ' to stereo', 'on' if v else 'off', v
        if 298 <= a < 324 and b < 6: return ch(ORDER[a - 298]) + ' AUX%d send' % (b + 1), 'on' if v else 'off', v
        if 272 <= a < 298 and b < 6: return ch(ORDER[a - 272]) + ' AUX%d send' % (b + 1), 'pre' if v else 'post', v
        if 324 <= a < 332: return ch('in%d' % (a - 323)) + ' to bus%d' % (b + 1), 'on' if v else 'off', v
        if a in (348, 349): return ch('rtn%d' % (a - 347)) + ' to bus%d' % (b + 1), 'on' if v else 'off', v
        if a == awlib.PAIRS and b < 4: return 'pair in%d-in%d' % (2 * b + 1, 2 * b + 2), 'paired' if v else 'unpaired', v
        if 922 <= a < 986 and (a - 922) % 8 == 0:
            return ch('in%d' % ((a - 922) // 8 + 1)) + ' dyn ' + ('link bit' if b < 4 else 'key bit'), str(v), v
        return 'addr %d bit %d' % (a, b), str(v), v
    _, a, v = change
    if a in FADERS:
        db = awlib.master_to_db(v) if a >= 59 else awlib.fader_to_db(v)
        return ch(FADERS[a]) + ' fader', db_text(db), db
    if 74 <= a < 74 + 6 * 26:
        i, k = divmod(a - 74, 6)
        db = awlib.fader_to_db(v)
        return ch(ORDER[i]) + ' AUX%d send' % (k + 1), db_text(db), db
    if 356 <= a < 364:
        p = v - 16
        return ch('in%d' % (a - 355)) + ' pan', 'C' if p == 0 else ('L%d' % -p if p < 0 else 'R%d' % p), p
    if a == 384: return 'st balance', str(v - 16), v - 16
    if 484 <= a < 484 + 16 * 27:
        i, o = divmod(a - 484, 16)
        band, slot = ['low', 'lmid', 'hmid', 'high'][o // 4], o % 4
        c = ch(ORDER[i]) + ' EQ %s' % band
        if slot == 0: q = awlib.EQ_Q[v] if v < len(awlib.EQ_Q) else v; return c + ' Q', str(q), q
        if slot == 1: f = awlib.eq_f_hz(v); return c + ' freq', '%g Hz' % f, f
        if slot == 2: g = signed(v) / 2; return c + ' gain', '%+.1f dB' % g, g
        return c + ' type', str(v), v
    if 922 <= a < 922 + 64:
        i, o = divmod(a - 922, 8)
        c = ch('in%d' % (i + 1)) + ' dyn ' + DYN_BYTES[o]
        if o == 1: return c, awlib.DYN_TYPES.get(v, str(v)), v
        if o == 2: return c, '%d dB' % signed(v), signed(v)
        if o == 3: return c, '%d ms' % v, v
        return c, 'raw %d' % v, v
    for fx, base in ((1, 1122), (2, 1186)):
        if base + 16 <= a < base + 50: return 'fx%d parameter byte %d' % (fx, a - base - 16), 'raw %d' % v, v
        if a == base + 56: return 'fx%d mix' % fx, str(v), v
        if a == base + 57: return 'fx%d type' % fx, str(v), v
        if a == base + 60: return 'fx%d bypass' % fx, 'on' if v else 'off', v
    return 'addr %d' % a, 'raw %d' % v, v


def apply(state, change):
    """The byte address a change touches, its value before and after; state (a list) is updated."""
    a = change[1]
    old = state[a]
    new = change[2] if change[0] == 'byte' else (old | 1 << change[2]) if change[3] else (old & ~(1 << change[2]))
    state[a] = new
    return a, old, new


class PanelLog:
    """Merge each control's burst of reports into one line, written once the control rests for `rest` seconds.
    Switches (ON, EQ on, send on, ...) are written at once, one line per change. With `state` (the AW's edit buffer
    as a list, kept by the caller) each line has the true value before the move, and goes to `journal` for undo."""

    def __init__(self, write, names=None, rest=0.4, clock=time.monotonic, state=None, journal=None):
        self.write, self.names, self.rest, self.clock = write, names or {}, rest, clock
        self.state, self.journal = state, journal
        self.open = {}           # control -> [first text, last text, first pos, last pos, last time, old, new]

    def feed(self, changes, pos):
        """changes from decode_tx (remote ones already taken out); pos: 'bar 3 beat 1.25' or a clock time."""
        now = self.clock()
        for c in changes or []:
            if c[0] not in ('byte', 'bit'): continue
            control, text, _ = describe(c, self.names)
            first = None
            if self.state is not None:
                a, old, new = apply(self.state, c)
                if old == new: continue                      # a second report of the same change (CC and bit)
                first = describe(('byte', a, old) if c[0] == 'byte' else ('bit', a, c[2], old >> c[2] & 1), self.names)[1]
            o = self.open.get(control)
            if o is None:
                o = self.open[control] = [first or text, text, pos, pos, now, {}, {}]
                if c[0] == 'bit' and first is None: o[0] = None
            else: o[1], o[3], o[4] = text, pos, now
            if self.state is not None: o[5].setdefault(a, old); o[6][a] = new
            if c[0] == 'bit': self._out(control)             # a switch: at once

    def _out(self, control):
        first, last, p0, p1, _, old, new = self.open.pop(control)
        where = p0 if p0 == p1 else '%s .. %s' % (p0, p1)
        line = '%-42s %-30s %s' % (where, control, last if first in (None, last) else '%s -> %s' % (first, last))
        self.write(line)
        if self.journal is not None and old: self.journal.add(where, control, line, old, new)

    def flush(self, force=False):
        now = self.clock()
        for control, o in list(self.open.items()):
            if force or now - o[4] >= self.rest: self._out(control)


class Journal:
    """The moves that can be undone, kept in a JSON-lines file: {"id", "time", "pos", "control", "line", "old", "new"},
    {"play": time} at each play start, {"undone": id} after an undo."""

    def __init__(self, path=None):
        self.path, self.entries, self.undone, self.play_from = path, [], set(), 0
        if path and os.path.exists(path):
            with open(path) as f: rows = f.readlines()
            for l in rows:
                try: r = json.loads(l)
                except ValueError: continue
                if 'undone' in r: self.undone.add(r['undone'])
                elif 'play' in r: self.play_from = len(self.entries)
                elif 'id' in r:
                    r['old'] = {int(a): v for a, v in r['old'].items()}; r['new'] = {int(a): v for a, v in r['new'].items()}
                    self.entries.append(r)
        self.next_id = max([e['id'] for e in self.entries] + [0]) + 1

    def _keep(self, r):
        if self.path:
            with open(self.path, 'a') as f: f.write(json.dumps(r) + '\n')

    def add(self, pos, control, line, old, new):
        e = {'id': self.next_id, 'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'pos': pos, 'control': control,
             'line': line.strip(), 'old': dict(old), 'new': dict(new)}
        self.next_id += 1; self.entries.append(e)
        self._keep(dict(e, old={str(a): v for a, v in old.items()}, new={str(a): v for a, v in new.items()}))

    def play(self):
        self.play_from = len(self.entries); self._keep({'play': time.strftime('%Y-%m-%d %H:%M:%S')})

    def pending(self, what='1'):
        """The entries an undo of `what` would take back, newest first: a count, or 'play' (this play's moves)."""
        open_ = [e for e in self.entries if e['id'] not in self.undone]
        if what == 'play': return [e for e in self.entries[self.play_from:] if e['id'] not in self.undone][::-1]
        return open_[::-1][:max(1, int(what))]

    def undo(self, what, current, write):
        """Undo: current(addr) -> the value now, write(addr, [values]) puts values back. A move whose control has
        changed since is skipped. Returns the report lines."""
        out = []
        for e in self.pending(what):
            changed = [a for a, v in e['new'].items() if current(a) != v]
            if changed:
                out.append('skipped (changed since): ' + e['line']); continue
            addrs = sorted(e['old'])
            run = [addrs[0]]
            for a in addrs[1:] + [None]:               # neighbouring bytes in one message (2-byte effect parameters)
                if a is not None and a == run[-1] + 1: run.append(a); continue
                write(run[0], [e['old'][x] for x in run])
                if a is not None: run = [a]
            self.undone.add(e['id']); self._keep({'undone': e['id']})
            out.append('undone: ' + e['line'])
        return out or ['nothing to undo']


def main(argv=None):
    """./lab aw undo [N|play] [--list]: through the running awbridge.py, or straight to the AW when none runs."""
    import argparse, socket
    import awosc
    a = argparse.ArgumentParser(description='take back moves made on the AW panel')
    a.add_argument('what', nargs='?', default='1', help='how many moves (default 1), or "play": all of the last play')
    a.add_argument('--list', action='store_true', help='show what would be undone, change nothing')
    a.add_argument('--port', type=int, default=57140)
    o = a.parse_args(argv)
    if o.what != 'play' and not o.what.isdigit(): a.error('N or play')
    if o.list:
        for e in Journal(JOURNAL).pending(o.what) or []: print(e['line'])
        return 0
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(('127.0.0.1', 0)); s.settimeout(3)
    s.sendto(awosc.osc_encode('/aw/undo', o.what), ('127.0.0.1', o.port))
    try:
        data, _ = s.recvfrom(65536)
        print(awosc.osc_decode(data)[0][1][0]); return 0
    except socket.timeout:
        pass                                           # no bridge: the port is free
    from awlib import AW, RawMidi
    aw = AW(RawMidi())
    for line in Journal(JOURNAL).undo(o.what, lambda x: aw.read(x, 1)[0], lambda x, v: aw.write(x, v, verify=True)):
        print(line)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

#!/usr/bin/env python3
"""./lab ready [--check] [--json] [typhon] [nerdseq] [roland]

Is the studio ready to play? Starts JACK and sets up the Typhon's USB if needed, checks everything else and ends with
one line. The RME, JACK, Rustel and the AW2816 must be there; other gear is only reported, unless you name it.
  --check   change nothing, only look
  --json    the result as JSON
Exit code: 0 ready, 1 not ready, 2 wrong use. It never changes the AW or any audio connection.
Environment: JACK_PERIOD_FRAMES (512), AW_MIDI, TYPHON_USB (~/projects/polyseq/typhon-usb)."""
import errno, glob, json, os, re, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, '..', 'aw2816'))
import awlib
HOME = os.path.expanduser('~'); GEAR = ('typhon', 'nerdseq', 'roland')
STATE = os.path.join(os.environ.get('XDG_STATE_HOME', HOME + '/.local/state'), 'rustel-jack')
PERIOD = os.environ.get('JACK_PERIOD_FRAMES', '512')                  # 512 since the fathom takes, 2026-12-26
RME = '/proc/asound/Digi9652/rme9652'


class Studio:
    """Everything that touches the machine, so the tests can stand in for it."""
    def read(self, path):
        try:
            with open(path, errors='replace') as f: return f.read()
        except OSError: return ''

    def run(self, *cmd, timeout=20):
        try: r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as e: return 1, str(e)
        return r.returncode, r.stdout + r.stderr

    def processes(self):
        out = []
        for d in glob.glob('/proc/[0-9]*'):
            a = self.read(d + '/cmdline').split('\0')[:-1]
            if a: out.append((int(d[6:]), a))
        return out

    def usb(self): return [self.read(p).strip() for p in glob.glob('/sys/bus/usb/devices/*/product')]
    def midi_names(self): return re.findall(r'Client +\d+ : "([^"]*)"', self.read('/proc/asound/seq/clients'))
    def disk_free_gb(self): return shutil.disk_usage(HOME).free / 1e9
    def executable(self, path): return os.access(path, os.X_OK)
    def camera(self): return bool(glob.glob('/dev/video*'))

    def holder(self, dev):
        for fd in glob.glob('/proc/[0-9]*/fd/*'):
            try:
                if os.path.realpath(fd) == dev:
                    pid = fd.split('/')[2]; return '%s (process %s)' % (' '.join(self.read('/proc/%s/cmdline' % pid).replace('\0', ' ').split())[:60], pid)
            except OSError: pass
        return 'another program'

    def start_jack(self):
        os.makedirs(STATE, exist_ok=True)
        with open(STATE + '/jackd.log', 'w') as log:
            p = subprocess.Popen(['jackd', '-R', '-P70', '-m', '-dalsa', '-dhw:CARD=Digi9652,DEV=0', '-r48000', '-p' + PERIOD, '-n2', '-i26', '-o26'],
                                 stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        for _ in range(60):
            if self.run('jack_lsp')[0] == 0:
                with open(STATE + '/jack.pid', 'w') as f: f.write('%d\n' % p.pid)
                return ''
            if p.poll() is not None: break
            time.sleep(.1)
        return ' '.join(self.read(STATE + '/jackd.log').split()[-25:]) or 'no answer'

    def aw(self):
        """{'playing': True} (its clock runs, so it is not asked anything), or {'slots': [...], 'inputs': [...]}. Raises AWError."""
        port = awlib.RawMidi(); ticks = []
        try:
            port.on_realtime = ticks.append; end = time.time() + .3
            while time.time() < end: port.recv(.05)
            if any(0xF8 in t for t in ticks): return {'playing': True}
            port.on_realtime = None; m = awlib.Mixer(awlib.AW(port, retries=1))
            return {'slots': [str(m.slot_out(i)) for i in range(1, 9)], 'inputs': [str(m.input_source(i)) for i in range(1, 9)]}
        finally: port.close()


def connections(text):
    """jack_lsp -c -> [(capture port, playback port)] made straight from input to output."""
    out, src = [], None
    for line in text.splitlines():
        if not line.startswith(' '): src = line.strip()
        elif src and src.startswith('system:capture_') and line.strip().startswith('system:playback_'): out.append((int(src.rsplit('_', 1)[1]), int(line.strip().rsplit('_', 1)[1])))
    return out


def feedback(wires, slots, inputs=None):
    """What could howl: an ADAT feed from the AW that goes back into the AW, or its live inputs sent to the Roland, whose monitor returns to them
    (analog 1 and 2). An input known to be another analog jack is a synth: no loop."""
    bad = []
    for c, p in sorted(wires):
        src = slots[c - 1] if slots and c <= 8 else ''
        if c <= 8 and p <= 8: bad.append('AW output %d goes back into the AW (undo: jack_disconnect system:capture_%d system:playback_%d)' % (c, c, p))
        elif re.fullmatch(r'DIR[1-8]', src) and re.fullmatch(r'AD[3-8]', inputs[int(src[3]) - 1] if inputs else ''): continue
        elif c <= 8 and 9 <= p <= 16 and re.match(r'DIR|ST', src): bad.append('AW slot out %d carries %s to the Roland, which comes back into the AW (undo: jack_disconnect system:capture_%d system:playback_%d)' % (c, src, c, p))
    return bad


def check(s, need=(), change=True):
    """-> [(state, name, text)]; states: ok, fixed, note (does not stop you), FAIL."""
    R = []; add = lambda st, n, t: R.append((st, n, t)); gear = lambda n, t: add('FAIL' if n.lower() in need else 'note', n, t)
    procs = s.processes(); rme = s.read(RME); adat = lambda n: 'ADAT%d: Sync' % n in rme
    # the card and JACK
    if not rme: add('FAIL', 'RME', 'the sound card is not there: restart lab')
    up = s.run('jack_lsp')[0] == 0; jack = next((a for _, a in procs if os.path.basename(a[0]) == 'jackd'), None)
    if up:
        p = next((a[2:] for a in jack or [] if re.fullmatch(r'-p\d+', a)), '?')
        x = s.read(STATE + '/jackd.log').count('XRun'); extra = ', %d dropouts since it started' % x if x else ''
        add('ok' if p == PERIOD else 'note', 'JACK', 'running, %s frames%s' % (p, extra) + ('' if p == PERIOD else ': usually %s, and measured delays belong to that' % PERIOD))
    elif jack: add('FAIL', 'JACK', 'jackd is there but does not answer: stop it (pkill -x jackd) and run this again')
    elif not rme: add('FAIL', 'JACK', 'cannot start without the RME')
    elif not change: add('FAIL', 'JACK', 'not running: run ./lab ready without --check')
    else:
        e = s.start_jack(); up = not e; add('fixed' if up else 'FAIL', 'JACK', 'started, %s frames' % PERIOD if up else 'did not start: ' + e)
        if up: rme = s.read(RME)
    # the AW
    slots, inputs, link = None, None, adat(1)
    try:
        a = s.aw(); slots, inputs = a.get('slots'), a.get('inputs'); add('ok', 'AW MIDI', 'playing (not disturbed)' if a.get('playing') else 'answers')
        alive = True
    except awlib.AWError as e:
        alive = False; c = getattr(e.__cause__, 'errno', None)
        if c == errno.EBUSY:
            dev = awlib.find_port(); add('note', 'AW MIDI', 'in use by ' + s.holder(dev) + ': not checked'); alive = True
        elif c in (errno.ENOENT, errno.ENODEV, errno.ENXIO): add('FAIL', 'AW MIDI', 'no %s: ' % awlib.find_port() + ('AW_MIDI is set to a wrong port' if os.environ.get('AW_MIDI') else 'its MIDI interface (MidiLink) is not on USB, replug it'))
        else: add('FAIL', 'AW MIDI', 'no answer: check the MIDI cables' if link else 'no answer: is the AW on?')
    if rme: add('ok' if link else 'FAIL', 'AW audio', 'ADAT in step' if link else 'no ADAT signal from the AW: check the optical cable' if alive else 'no ADAT signal from the AW')
    if up:
        wires = connections(s.run('jack_lsp', '-c')[1]); bad = feedback(wires, slots, inputs)
        for b in bad: add('FAIL', 'FEEDBACK', b)
        if not bad:
            if any(c <= 8 and 9 <= p <= 16 for c, p in wires) and slots is None: add('note', 'Feedback', 'the AW feeds the Roland, and its slot outs could not be read: check they carry no DIR or ST')
            else: add('ok', 'Feedback', 'no loops')
    # Rustel
    b = HOME + '/.local/lib/rustel-jack/rustel'
    if not s.executable(b): add('FAIL', 'Rustel', 'not installed: scripts/build-rustel-jack')
    else:
        r = [p for p, a in procs if os.path.basename(a[0]) == 'rustel' and 'play' in a]
        add('note' if r else 'ok', 'Rustel', 'already playing (process %s)' % ', '.join(map(str, r)) if r else 'installed, nothing playing')
    # the gear
    names = s.midi_names(); fix = os.environ.get('TYPHON_USB', HOME + '/projects/polyseq/typhon-usb')
    if 'Typhon' not in s.usb(): gear('Typhon', 'not on USB (off or unplugged)')
    elif not change:
        if 'Typhon' in names: add('ok', 'Typhon', 'MIDI port there')
        else: gear('Typhon', 'on USB without a MIDI port: run ./lab ready without --check')
    else:
        had = 'Typhon' in names; c, t = s.run(fix)
        if c == 0 and 'Typhon' in s.midi_names(): add('ok' if had else 'fixed', 'Typhon', 'MIDI port there' if had else 'USB set up, MIDI port there')
        else: gear('Typhon', 'its USB setup failed: ' + (t.strip().splitlines() or ['?'])[-1])
    if any('NerdSEQ' in n for n in names): add('ok', 'NerdSEQ', 'MIDI port there')
    else: gear('NerdSEQ', 'not on USB (off or unplugged)')
    if rme:
        if adat(2): add('ok', 'Roland', 'MOTU in step (what comes after it cannot be checked from here)')
        else: gear('Roland', 'no ADAT signal from the MOTU (off or unplugged)')
    if not s.camera(): add('note', 'Camera', 'not there: the AW screen cannot be read')
    g = s.disk_free_gb()                                                    # a 16-track hour in 24 bit is about 8 GB
    add('FAIL' if g < 2 else 'note' if g < 8 else 'ok', 'Disk', '%.0f GB free' % g + (': make room before recording' if g < 8 else ''))
    return R


def verdict(R):
    bad = [n for st, n, _ in R if st == 'FAIL']
    return 'NOT READY: ' + ', '.join(dict.fromkeys(bad)) if bad else 'READY'


def main(argv):
    if '-h' in argv or '--help' in argv: print(__doc__); return 0
    need = {a.lower() for a in argv if not a.startswith('-')}; opts = {a for a in argv if a.startswith('-')}
    if need - set(GEAR) or opts - {'--check', '--json'}: print('ready: unknown %s\n\n%s' % (', '.join(sorted((need - set(GEAR)) | (opts - {'--check', '--json'}))), __doc__), file=sys.stderr); return 2
    R = check(Studio(), need, '--check' not in opts); v = verdict(R)
    if '--json' in opts: print(json.dumps({'ready': v == 'READY', 'verdict': v, 'checks': [{'state': a, 'name': b, 'text': c} for a, b, c in R]}))
    else:
        for st, n, t in R: print('%-6s %-9s %s' % (st, n, t))
        print('\n' + v)
    return 0 if v == 'READY' else 1


if __name__ == '__main__': sys.exit(main(sys.argv[1:]))

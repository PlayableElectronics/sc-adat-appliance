#!/usr/bin/env python3
"""sessionrec.py: long recording sessions on the host JACK (Rustel + AW2816), with jack_rec.

    sessionrec.py start [--name NAME] [--ports all|aw|stems|PORT,...] [--segment 900] [--dir DIR]
    sessionrec.py stop | status

- Segments: one jack_rec per segment (24-bit WAV, all ports in one file). The next segment starts OVERLAP seconds
  before the current one ends, so nothing falls between them; session.json records where each one started.
- Disk: a segment starts only with room for all of it plus the emergency reserve (mixer/recorder_policy.py);
  otherwise the current one is the last (FINAL_SEGMENT). Below the reserve the session stops (STOPPED_FULL).
- Ports: lost connections are made again every second, so a session survives Rustel restarting between scores.
  A port that doesn't exist yet (Rustel not started) is recorded as silence until it appears: jack_rec refuses
  missing ports, so it gets a silent stand-in that is disconnected at once.
- Stop (SIGINT/SIGTERM, `stop`): the running jack_rec are ended and their WAV headers repaired (jack_rec leaves the
  sizes at 0 when it is stopped early).
"""
import argparse, json, os, re, shutil, signal, subprocess, sys, time
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'mixer'))
from recorder_policy import EMERGENCY_RESERVE, bytes_per_second, segment_can_start   # noqa: E402

RATE, BITS = 48000, 24
STEMS = ['rustel:out_l', 'rustel:out_r'] + ['rustel:out_%d' % i for i in range(3, 9)]
AW = ['system:capture_1', 'system:capture_2']
PRESETS = {'all': STEMS + AW, 'stems': STEMS, 'aw': AW}
LABELS = {'system:capture_1': 'aw_l', 'system:capture_2': 'aw_r', 'rustel:out_l': 'rustel_l', 'rustel:out_r': 'rustel_r'}
STAND_IN = 'system:capture_24'   # silent: ADAT3 has no bracket on this DIGI9652; jack_rec needs every port to exist
STATE_DIR = os.path.join(os.environ.get('XDG_STATE_HOME', os.path.expanduser('~/.local/state')), 'sessionrec')
DEFAULT_DIR = os.environ.get('SESSIONREC_DIR', os.path.expanduser('~/recordings'))


def ports_for(spec):
    if spec in PRESETS: return list(PRESETS[spec])
    ports = [p.strip() for p in spec.split(',') if p.strip()]
    if not ports or not all(':' in p for p in ports): raise ValueError('ports: all, aw, stems or client:port,...')
    return ports


def label(port):
    return LABELS.get(port, port.split(':', 1)[1] if port.startswith('rustel:') else port.replace(':', '_'))


def fix_wav(path, channels, bits=BITS):
    """Fill in the RIFF and data sizes jack_rec leaves at 0 when stopped early; drop a partial last frame.
    Returns the frames in the file."""
    frame = channels * bits // 8
    with open(path, 'r+b') as f:
        head = f.read(44)
        if len(head) < 44 or head[:4] != b'RIFF' or head[36:40] != b'data': raise ValueError('%s: not a jack_rec WAV' % path)
        size = os.path.getsize(path)
        frames = (size - 44) // frame
        f.truncate(44 + frames * frame)
        f.seek(4); f.write((36 + frames * frame).to_bytes(4, 'little'))
        f.seek(40); f.write((frames * frame).to_bytes(4, 'little'))
    return frames


class Jack:
    """The outside world: processes, JACK and the disk. Tests replace it."""
    def clock(self): return time.monotonic()
    def sleep(self, s): time.sleep(s)
    def free_bytes(self, path): return shutil.disk_usage(path).free
    def clients(self):
        out = subprocess.run(['jack_lsp'], capture_output=True, text=True, timeout=5).stdout.split('\n')
        return {p.split(':', 1)[0] for p in out if ':' in p}
    def spawn(self, path, seconds, ports):
        return subprocess.Popen(['jack_rec', '-f', path, '-d', str(seconds), '-b', str(BITS)] + ports,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    def connections(self):
        """{port: set(connected ports)} for the whole graph."""
        out = subprocess.run(['jack_lsp', '-c'], capture_output=True, text=True, timeout=5).stdout.split('\n')
        con, cur = {}, None
        for line in out:
            if not line.strip(): continue
            if line[0].isspace(): con.setdefault(cur, set()).add(line.strip())
            else: cur = line.strip(); con.setdefault(cur, set())
        return con
    def connect(self, src, dst):
        return subprocess.run(['jack_connect', src, dst], capture_output=True, timeout=5).returncode == 0
    def disconnect(self, src, dst):
        return subprocess.run(['jack_disconnect', src, dst], capture_output=True, timeout=5).returncode == 0


class Session:
    def __init__(self, root, name, ports, segment=900, overlap=2.0, reserve=EMERGENCY_RESERVE, jack=None, log=print):
        if segment <= 4 * overlap: raise ValueError('segment must be longer than 4 x overlap')
        self.jack, self.log = jack or Jack(), log
        self.ports, self.segment, self.overlap, self.reserve = list(ports), int(segment), float(overlap), int(reserve)
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        safe = re.sub(r'[^A-Za-z0-9._-]+', '-', name or 'session').strip('-') or 'session'
        self.dir = os.path.join(root, '%s-%s' % (stamp, safe))
        self.state, self.reason, self.stopping = 'READY', '', False
        self.active = []          # [{'n', 'proc', 'client', 'started', 'path'}]
        self.segments = []        # for session.json
        self.reconnects = 0
        self.t0 = None

    # --- bookkeeping
    def rate(self): return bytes_per_second(RATE, len(self.ports), BITS)

    def write_manifest(self):
        m = {'name': os.path.basename(self.dir), 'created_utc': self.created, 'state': self.state, 'reason': self.reason,
             'rate': RATE, 'bits': BITS, 'ports': self.ports, 'channels': [label(p) for p in self.ports],
             'segment_seconds': self.segment, 'overlap_seconds': self.overlap, 'reconnects': self.reconnects,
             'segments': self.segments, 'free_bytes': self.jack.free_bytes(self.dir)}
        tmp = os.path.join(self.dir, '.session.json')
        with open(tmp, 'w') as f: json.dump(m, f, indent=1)
        os.replace(tmp, os.path.join(self.dir, 'session.json'))

    # --- segments
    def start_segment(self):
        n = len(self.segments) + 1
        path = os.path.join(self.dir, 'seg-%03d.wav' % n)
        before = self.jack.clients()
        present = self.jack.connections()
        given = [p if p in present else STAND_IN for p in self.ports]
        proc = self.jack.spawn(path, self.segment, given)
        client = None
        for _ in range(50):                               # the name jack_rec got: jackrec, jackrec-01, ...
            new = [c for c in self.jack.clients() - before if c.startswith('jackrec')]
            if new: client = new[0]; break
            if proc.poll() is not None: break
            self.jack.sleep(0.05)
        if client:
            for i, (want, got) in enumerate(zip(self.ports, given), 1):
                if got != want: self.jack.disconnect(got, '%s:input%d' % (client, i))
        missing = [label(p) for p, g in zip(self.ports, given) if p != g]
        if missing: self.log('waiting for %s (silence until they appear)' % ', '.join(missing))
        now = self.jack.clock() - self.t0
        seg = {'file': os.path.basename(path), 'started_s': round(now, 3), 'started_utc': datetime.now(timezone.utc).isoformat(),
               'seconds': None, 'complete': False}
        self.segments.append(seg)
        self.active.append({'n': n, 'proc': proc, 'client': client, 'started': self.jack.clock(), 'path': path, 'seg': seg})
        self.log('segment %d started%s' % (n, '' if client else ' (jack_rec client not seen)'))
        self.write_manifest()

    def finish(self, a, stopped):
        frames = fix_wav(a['path'], len(self.ports)) if os.path.exists(a['path']) else 0
        a['seg'].update(seconds=round(frames / RATE, 3), complete=not stopped)
        self.active.remove(a)
        self.log('segment %d: %.1f s%s' % (a['n'], frames / RATE, ' (stopped early)' if stopped else ''))

    def reconnect(self):
        con = self.jack.connections()
        for a in self.active:
            if not a['client']: continue
            for i, src in enumerate(self.ports, 1):
                dst = '%s:input%d' % (a['client'], i)
                if src in con and dst in con and src not in con[dst]:
                    if self.jack.connect(src, dst):
                        self.reconnects += 1; self.log('reconnected %s -> %s' % (src, dst))

    # --- the session
    def run(self):
        need = self.rate() * self.segment + self.reserve
        free = self.jack.free_bytes(os.path.dirname(self.dir) or '.')
        if free < need:
            raise SystemExit('not enough disk: %.1f GB free, a %d s segment of %d channels needs %.1f GB with the reserve'
                             % (free / 1e9, self.segment, len(self.ports), need / 1e9))
        os.makedirs(self.dir)
        self.created = datetime.now(timezone.utc).isoformat()
        self.t0 = self.jack.clock(); self.state = 'RECORDING'
        self.log('recording %d channels to %s (%.1f GB an hour)' % (len(self.ports), self.dir, self.rate() * 3600 / 1e9))
        self.start_segment()
        last_check = -1.0
        while self.active:
            now = self.jack.clock()
            for a in list(self.active):
                if a['proc'].poll() is not None: self.finish(a, stopped=False)
            if self.stopping:
                self.stop_all(); break
            if now - last_check >= 1.0:
                last_check = now
                free = self.jack.free_bytes(self.dir)
                if free < self.reserve:
                    self.state, self.reason = 'STOPPED_FULL', 'free disk below the reserve'
                    self.stop_all(); break
                self.reconnect()
                self.write_manifest()
            newest = self.active[-1] if self.active else None
            if (newest and self.state == 'RECORDING' and len(self.active) == 1
                    and now - newest['started'] >= self.segment - self.overlap):
                if segment_can_start(self.jack.free_bytes(self.dir), self.segment, RATE, len(self.ports), BITS, self.reserve):
                    self.start_segment()
                else:
                    self.state, self.reason = 'FINAL_SEGMENT', 'no room for another segment'
                    self.log('no room for another segment: this one is the last')
            self.jack.sleep(0.1)
        if self.state in ('RECORDING', 'FINAL_SEGMENT'): self.state = 'STOPPED'
        if not self.reason: self.reason = 'stopped' if self.stopping else 'last segment ended'
        self.write_manifest()
        self.log('%s: %d segments in %s' % (self.state, len(self.segments), self.dir))
        return self.state

    def stop_all(self):
        for a in list(self.active):
            if a['proc'].poll() is None:
                a['proc'].send_signal(signal.SIGTERM)
                try: a['proc'].wait(5)
                except subprocess.TimeoutExpired: a['proc'].kill(); a['proc'].wait(5)
            self.finish(a, stopped=True)
        if self.state in ('RECORDING', 'FINAL_SEGMENT'): self.state = 'STOPPED'


# --- command line
def pidfile(): return os.path.join(STATE_DIR, 'sessionrec.pid')


def cmd_start(o):
    os.makedirs(STATE_DIR, exist_ok=True)
    if os.path.exists(pidfile()):
        try:
            os.kill(int(open(pidfile()).read()), 0); raise SystemExit('a session is already recording (./lab rec stop)')
        except (OSError, ValueError):
            os.remove(pidfile())
    os.makedirs(o.dir, exist_ok=True)
    s = Session(o.dir, o.name, ports_for(o.ports), o.segment, o.overlap)
    def stop(*_): s.stopping = True
    signal.signal(signal.SIGINT, stop); signal.signal(signal.SIGTERM, stop)
    with open(pidfile(), 'w') as f: f.write(str(os.getpid()))
    with open(os.path.join(STATE_DIR, 'last'), 'w') as f: f.write(s.dir)
    try:
        state = s.run()
    finally:
        if os.path.exists(pidfile()): os.remove(pidfile())
    return 0 if state in ('STOPPED',) else 1


def cmd_stop(o):
    try: pid = int(open(pidfile()).read())
    except (OSError, ValueError): print('no session recording'); return 1
    os.kill(pid, signal.SIGTERM)
    for _ in range(100):
        try: os.kill(pid, 0)
        except OSError: break
        time.sleep(0.1)
    return cmd_status(o)


def cmd_status(o):
    try: d = open(os.path.join(STATE_DIR, 'last')).read().strip()
    except OSError: print('no session yet'); return 1
    try: m = json.load(open(os.path.join(d, 'session.json')))
    except (OSError, ValueError): print(d, '(no session.json)'); return 1
    total = sum(s['seconds'] or 0 for s in m['segments'])
    running = os.path.exists(pidfile())
    print('%s  %s%s' % (m['name'], m['state'], '' if running or not m['reason'] else ' (%s)' % m['reason']))
    print('  %d channels: %s' % (len(m['channels']), ' '.join(m['channels'])))
    print('  %d segments, %.0f s finished, %d reconnects, %.1f GB free' % (len(m['segments']), total, m['reconnects'],
                                                                          m['free_bytes'] / 1e9))
    print('  ' + d)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = p.add_subparsers(dest='cmd', required=True)
    a = sub.add_parser('start', help='record until stopped (foreground; ./lab rec start runs it in the background)')
    a.add_argument('--name', default='session')
    a.add_argument('--ports', default='all', help='all (Rustel 8 + AW mix), aw, stems, or client:port,...')
    a.add_argument('--segment', type=int, default=900, help='seconds per file (default 900)')
    a.add_argument('--overlap', type=float, default=2.0)
    a.add_argument('--dir', default=DEFAULT_DIR, help='sessions folder (default ~/recordings or $SESSIONREC_DIR)')
    a.add_argument('--fg', action='store_true', help=argparse.SUPPRESS)      # ./lab rec: stay in the foreground
    sub.add_parser('stop'); sub.add_parser('status')
    o = p.parse_args(argv)
    return {'start': cmd_start, 'stop': cmd_stop, 'status': cmd_status}[o.cmd](o)


if __name__ == '__main__':
    sys.exit(main())

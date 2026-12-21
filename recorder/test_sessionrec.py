import json, os, signal, struct, tempfile, unittest, wave

import sessionrec
from sessionrec import Session, fix_wav, ports_for, RATE

HEADER = lambda ch: (b'RIFF' + b'\0' * 4 + b'WAVEfmt ' + struct.pack('<IHHIIHH', 16, 1, ch, RATE, RATE * ch * 3, ch * 3, 24)
                     + b'data' + b'\0' * 4)          # what jack_rec writes first: sizes 0


class FakeProc:
    def __init__(self, env, path, seconds, ports):
        self.env, self.path, self.end, self.ch = env, path, env.now + seconds, len(ports)
        self.start, self.rc = env.now, None
        with open(path, 'wb') as f: f.write(HEADER(self.ch))

    def _write(self):
        frames = int((min(self.env.now, self.end) - self.start) * RATE)
        with open(self.path, 'r+b') as f:
            f.truncate(44 + frames * self.ch * 3)

    def poll(self):
        if self.rc is None and self.env.now >= self.end:
            self._write(); self.rc = 0
            fix_wav(self.path, self.ch)                    # a jack_rec that ran its length closes the file itself
        return self.rc

    def send_signal(self, sig):
        self._write(); self.rc = -sig                     # stopped early: the header sizes stay 0
        with open(self.path, 'r+b') as f: f.write(HEADER(self.ch))
        with open(self.path, 'ab') as f: f.write(b'\x01')  # and half a frame at the end

    def wait(self, t=None): return self.rc
    def kill(self): self.rc = -9


class FakeJack:
    def __init__(self, free=10 ** 12):
        self.now, self.free, self.procs, self.con, self.made, self.cut = 0.0, free, [], {}, [], []
        self.on_tick = None

    def clock(self): return self.now
    def sleep(self, s):
        self.now += s
        if self.on_tick: self.on_tick(self)
    def free_bytes(self, path): return self.free
    def clients(self): return {'system', 'rustel'} | {'jackrec' + ('-%02d' % i if i else '') for i, p in enumerate(self.procs) if p.rc is None}
    def spawn(self, path, seconds, ports):
        p = FakeProc(self, path, seconds, ports); self.procs.append(p)
        name = 'jackrec' + ('-%02d' % (len(self.procs) - 1) if len(self.procs) > 1 else '')
        for i, src in enumerate(ports, 1):
            if src not in self.con: raise AssertionError('jack_rec would refuse the missing port %s' % src)
            self.con['%s:input%d' % (name, i)] = {src}
        return p
    def connections(self): return self.con
    def connect(self, src, dst): self.con[dst].add(src); self.made.append((src, dst)); return True
    def disconnect(self, src, dst): self.con[dst].discard(src); self.cut.append((src, dst)); return True


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = self.tmp.name
        self.logs = []

    def tearDown(self): self.tmp.cleanup()

    def session(self, jack, **kw):
        for p in ['system:capture_1', 'system:capture_2', sessionrec.STAND_IN, 'rustel:out_l', 'rustel:out_r']:
            jack.con.setdefault(p, set())
        kw.setdefault('segment', 20); kw.setdefault('overlap', 2.0); kw.setdefault('reserve', 1000)
        return Session(self.root, kw.pop('name', 'test'), kw.pop('ports', ['system:capture_1', 'system:capture_2']),
                       jack=jack, log=self.logs.append, **kw)

    def manifest(self, s): return json.load(open(os.path.join(s.dir, 'session.json')))

    def test_ports(self):
        self.assertEqual(len(ports_for('all')), 10)
        self.assertEqual(ports_for('aw'), ['system:capture_1', 'system:capture_2'])
        self.assertEqual(ports_for('a:b, c:d'), ['a:b', 'c:d'])
        with self.assertRaises(ValueError): ports_for('nonsense')
        self.assertEqual([sessionrec.label(p) for p in ports_for('all')][:3] + [sessionrec.label('system:capture_2')],
                         ['rustel_l', 'rustel_r', 'out_3', 'aw_r'])

    def test_fix_wav(self):
        p = os.path.join(self.root, 'x.wav')
        with open(p, 'wb') as f: f.write(HEADER(2) + b'\0' * (6 * 480 + 4))   # 480 frames and a broken one
        self.assertEqual(fix_wav(p, 2), 480)
        w = wave.open(p); self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getnframes()), (2, 3, 480))

    def test_segments_overlap_and_stop(self):
        j = FakeJack()
        s = self.session(j)
        def tick(j):
            if j.now >= 50: s.stopping = True
        j.on_tick = tick
        self.assertEqual(s.run(), 'STOPPED')
        m = self.manifest(s)
        self.assertEqual([x['file'] for x in m['segments']], ['seg-001.wav', 'seg-002.wav', 'seg-003.wav'])
        for got, want in zip([x['started_s'] for x in m['segments']], [0.0, 18.0, 36.0]):   # 2 s before the last ends
            self.assertAlmostEqual(got, want, delta=0.15)                                     # (0.1 s loop step)
        self.assertEqual([x['complete'] for x in m['segments']], [True, True, False])
        self.assertAlmostEqual(m['segments'][2]['seconds'], 14.0, delta=0.15)
        for x in m['segments']:
            w = wave.open(os.path.join(s.dir, x['file'])); self.assertAlmostEqual(w.getnframes() / RATE, x['seconds'], 2)
        self.assertEqual((m['state'], m['reason'], m['channels']), ('STOPPED', 'stopped', ['aw_l', 'aw_r']))

    def test_no_room_for_another_segment(self):
        j = FakeJack(free=10 ** 9)
        s = self.session(j, reserve=10 ** 9 - 2 * s_bytes(2, 20) // 2)    # room for one segment, not two
        def tick(j): j.free = 10 ** 9 - s_bytes(2, 20)                      # after the first, less is left
        j.on_tick = tick
        self.assertEqual(s.run(), 'STOPPED')
        m = self.manifest(s)
        self.assertEqual(len(m['segments']), 1)
        self.assertEqual((m['segments'][0]['complete'], m['reason']), (True, 'no room for another segment'))

    def test_disk_full_stops(self):
        j = FakeJack()
        s = self.session(j, reserve=10 ** 6)
        def tick(j):
            if j.now >= 7: j.free = 10 ** 5
        j.on_tick = tick
        self.assertEqual(s.run(), 'STOPPED_FULL')
        m = self.manifest(s)
        self.assertEqual((len(m['segments']), m['segments'][0]['complete']), (1, False))
        self.assertTrue(7.0 <= m['segments'][0]['seconds'] <= 8.05)          # free space is checked once a second

    def test_refuses_without_room(self):
        with self.assertRaises(SystemExit): self.session(FakeJack(free=10 ** 6), reserve=10 ** 6).run()

    def test_reconnects_after_a_restart(self):
        j = FakeJack()
        s = self.session(j, ports=['rustel:out_l', 'rustel:out_r'])
        def tick(j):
            if 3 <= j.now < 3.1: j.con['jackrec:input1'] = set(); j.con['jackrec:input2'] = set()   # rustel restarted
            if j.now >= 6: s.stopping = True
        j.on_tick = tick
        s.run()
        self.assertEqual(j.made, [('rustel:out_l', 'jackrec:input1'), ('rustel:out_r', 'jackrec:input2')])
        self.assertEqual(self.manifest(s)['reconnects'], 2)

    def test_missing_port_waits_on_silence(self):
        j = FakeJack()
        s = self.session(j, ports=['rustel:out_l', 'system:capture_1'])
        del j.con['rustel:out_l']                                         # Rustel not started yet
        def tick(j):
            if 4 <= j.now < 4.1: j.con.setdefault('rustel:out_l', set())   # now it is
            if j.now >= 6: s.stopping = True
        j.on_tick = tick
        s.run()
        self.assertEqual(j.cut, [(sessionrec.STAND_IN, 'jackrec:input1')])
        self.assertEqual(j.made, [('rustel:out_l', 'jackrec:input1')])
        self.assertTrue(any('waiting for rustel_l' in l for l in self.logs))


def s_bytes(ch, seconds): return sessionrec.bytes_per_second(RATE, ch, 24) * seconds


if __name__ == '__main__':
    unittest.main()

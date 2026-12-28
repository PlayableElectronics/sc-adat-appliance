import errno, unittest
import ready as S
from awlib import AWError
SYNC = 'ADAT1: Sync\nADAT2: Sync\nADAT3: No Lock\n'
def aw_error(code):
    e = AWError('x'); e.__cause__ = OSError(code, 'x') if code else None; return e
class Fake(S.Studio):
    """A healthy studio; tests break one thing at a time."""
    def __init__(self, **k):
        self.rme, self.jack, self.wires, self.aw_says, self.names, self.usb_, self.free, self.starts, self.fix, self.ran = SYNC, '512', '', {'slots': ['RDR%d' % i for i in range(1, 9)]}, ['Typhon', 'XOR NerdSEQ'], ['Typhon'], 50, '', (0, ''), []
        self.procs = []; self.__dict__.update(k)
    def read(self, p): return self.rme if p == S.RME else ''
    def run(self, *c, timeout=0):
        self.ran.append(c)
        if c[0] == 'jack_lsp': return (0, self.wires) if self.jack else (1, '')
        if c[0].endswith('typhon-usb') and self.fix[0] == 0: self.names = self.names + ['Typhon']
        return self.fix
    def processes(self): return self.procs + ([(1, ['jackd', '-R', '-p' + self.jack])] if self.jack else [])
    def usb(self): return self.usb_
    def midi_names(self): return self.names
    def disk_free_gb(self): return self.free
    def executable(self, p): return True
    def camera(self): return True
    def holder(self, d): return 'awbridge'
    def start_jack(self):
        self.ran.append('start'); self.jack = '' if self.starts else '512'; return self.starts
    def aw(self):
        if isinstance(self.aw_says, Exception): raise self.aw_says
        return self.aw_says
class Ready(unittest.TestCase):
    def look(self, need=(), change=True, **k):
        self.s = Fake(**k); R = S.check(self.s, need, change); return {n: (st, t) for st, n, t in R}, S.verdict(R)
    def test_all_there(self): r, v = self.look(S.GEAR); self.assertEqual(v, 'READY'); self.assertEqual({x[0] for x in r.values()}, {'ok'})
    def test_starts_jack(self): r, v = self.look(jack=''); self.assertEqual((r['JACK'][0], v), ('fixed', 'READY'))
    def test_jack_fails(self): r, v = self.look(jack='', starts='device busy'); self.assertIn('device busy', r['JACK'][1]); self.assertEqual(v, 'NOT READY: JACK')
    def test_check_changes_nothing(self):
        r, v = self.look(change=False, jack='', names=[]); self.assertEqual(v, 'NOT READY: JACK'); self.assertEqual(self.s.ran, [('jack_lsp',)])
    def test_jack_hangs(self):
        s = Fake(); s.processes = lambda: [(1, ['/usr/bin/jackd', '-p512'])]; s.jack = ''; R = S.check(s); self.assertNotIn('start', s.ran); self.assertEqual(S.verdict(R), 'NOT READY: JACK')
    def test_other_period_is_a_note(self): r, v = self.look(jack='128'); self.assertEqual((r['JACK'][0], v), ('note', 'READY'))
    def test_aw_off(self): r, v = self.look(aw_says=aw_error(0), rme='ADAT1: No Lock\n'); self.assertIn('is the AW on', r['AW MIDI'][1]); self.assertEqual(v, 'NOT READY: AW MIDI, AW audio')
    def test_aw_cable(self): self.assertIn('cables', self.look(aw_says=aw_error(0))[0]['AW MIDI'][1])
    def test_aw_interface_gone(self): self.assertIn('replug', self.look(aw_says=aw_error(errno.ENOENT))[0]['AW MIDI'][1])
    def test_aw_busy(self): r, v = self.look(aw_says=aw_error(errno.EBUSY)); self.assertIn('awbridge', r['AW MIDI'][1]); self.assertEqual(v, 'READY')
    def test_gear(self):
        r, v = self.look(names=[], usb_=[], rme='ADAT1: Sync\n'); self.assertEqual(v, 'READY'); self.assertEqual({r[n][0] for n in ('Typhon', 'NerdSEQ', 'Roland')}, {'note'})
        self.assertEqual(self.look(('typhon', 'roland'), names=[], usb_=[], rme='ADAT1: Sync\n')[1], 'NOT READY: Typhon, Roland')
    def test_typhon_set_up(self): self.assertEqual(self.look(names=[])[0]['Typhon'][0], 'fixed'); r, v = self.look(('typhon',), names=[], fix=(1, 'a\nreplug it\n')); self.assertIn('replug it', r['Typhon'][1]); self.assertEqual(v, 'NOT READY: Typhon')
    def test_feedback(self):
        w = 'system:capture_1\n   system:playback_9\nsystem:capture_2\n   rustel:in_1\nrustel:out_l\n   system:playback_1\n'
        self.assertEqual(self.look(wires=w)[1], 'READY')                                              # tracks to the Roland, Rustel to the AW
        for src in ('DIR1', 'STL'): self.assertEqual(self.look(wires=w, aw_says={'slots': [src] + ['RDR2'] * 7})[1], 'NOT READY: FEEDBACK')
        self.assertEqual(self.look(wires=w, aw_says={'playing': True})[0]['Feedback'][0], 'note')
        self.assertEqual(self.look(wires='system:capture_3\n   system:playback_5\n')[1], 'NOT READY: FEEDBACK')
    def test_synth_feeds(self):                                                                       # analog 3-8 are synths, 1 and 2 the Roland's return
        w = 'system:capture_3\n   system:playback_13\n'; look = lambda slot, src: self.look(wires=w, aw_says={'slots': ['RDR1', 'RDR2', slot] + ['RDR4'] * 5, 'inputs': ['AD1', 'AD2', src] + ['SLOT4'] * 5})[1]
        self.assertEqual(look('DIR3', 'AD3'), 'READY')
        for slot, src in (('DIR3', 'AD1'), ('DIR3', 'SLOT3'), ('DIR1', 'AD3'), ('STL', 'AD3')): self.assertEqual(look(slot, src), 'NOT READY: FEEDBACK', (slot, src))
    def test_disk(self): self.assertEqual([self.look(free=g)[0]['Disk'][0] for g in (1, 5, 50)], ['FAIL', 'note', 'ok'])
    def test_wrong_use(self): self.assertEqual(S.main(['--chekc']), 2)
if __name__ == '__main__': unittest.main()

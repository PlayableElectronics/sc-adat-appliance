"""Hardware test on a real AW2816. Use an EMPTY TEST SONG: it changes settings, then restores them.

  AW_HW=1 python3 -m unittest -v hwtest_awlib      (AW_MIDI selects the device)

Safety: never changes routing that could feed ADAT outputs back into the appliance (no slot-out
or input-source writes), never stores scenes, never writes setup memory.
"""
import os, unittest
import awlib
from awlib import AW, Mixer, RawMidi


@unittest.skipUnless(os.environ.get('AW_HW') == '1', 'set AW_HW=1 with an empty test song loaded')
class Hardware(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = Mixer(AW(RawMidi()))
        cls.snap = cls.m.aw.snapshot()

    @classmethod
    def tearDownClass(cls):
        cls.m.aw.restore(cls.snap)                      # verifies byte-for-byte
        cls.m.aw.port.close()

    def test_1_levels(self):
        m = self.m
        self.assertEqual(m.fader('in2', db=-10)['raw'], 57)
        self.assertEqual(m.fader('st', db=-20)['db'], -20.0)
        self.assertEqual(m.fader('aux5', db=0)['raw'], 127)          # master curve: 0 dB is the top
        self.assertFalse(m.on('in3', False)); self.assertTrue(m.on('in3', True))
        self.assertEqual(m.pan('in2', 5), 5)
        r = m.send('in2', 6, db=-12, on=True, post=False)
        self.assertEqual((r['on'], r['post'], r['db']), (True, False, awlib.fader_to_db(awlib.db_to_fader(-12))))

    def test_2_channel(self):
        m = self.m
        self.assertTrue(m.route('in2', 'bus7', True)); self.assertFalse(m.route('in2', 'bus7', False))
        self.assertTrue(m.phase('in4', True))
        self.assertEqual(m.eq('in2', 'hmid', gain_db=4.5)['gain_db'], 4.5)
        self.assertEqual(m.eq('in2', 'lmid', f=1000, q=0.7)['f'], 1000.0)
        self.assertEqual(m.eq('in2', 'low', type='HPF', f=80, filt=True)['type'], 'HPF')
        self.assertEqual(m.fade('in2', 1.5), 1.5)
        self.assertEqual(m.group('in5', 'fader', 'C'), 'C')
        self.assertEqual(m.group('in5', 'mute', 'H'), 'H')

    def test_3_effects(self):
        m = self.m
        info = m.fx_load(1, 'Delay+Rev')
        self.assertEqual(info['type_name'], 'Delay+Rev')
        self.assertEqual(info['params']['DELAY L'], 410.0)       # factory program, seen on screen
        self.assertEqual(info['params']['LPF'], 3150)
        self.assertEqual(m.fx_param(1, 'rev time', 2.5), 2.5)
        self.assertEqual(m.fx_param(1, 'delay l', 123.4), 123.4)
        self.assertEqual(m.fx_param(1, 'hpf', 100), 100)
        self.assertEqual(m.fx_param(1, 'mix', 55), 55)
        self.assertEqual(m.fx_load(1, 'Mono Delay')['params']['DELAY'], 250.0)
        self.assertEqual(m.fx_param(1, 'delay', 2100.5), 2100.5)            # 32-bit value, 4-byte write
        self.assertEqual(m.fx_param(1, 'lpf', 'Thru'), 'Thru')
        self.assertEqual(m.fx_load(2, 19)['type_name'], 'HQ.Pitch')
        self.assertEqual(m.fx_param(2, 'pitch', 7), 7)

    def test_4_setup_read(self):
        self.assertEqual(bytes(self.m.aw.setup_dump()[240:246]), b'AW2816')


if __name__ == '__main__':
    unittest.main()

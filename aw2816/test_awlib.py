"""Offline tests: run with  python3 -m unittest -v  in this directory (no hardware needed).

Expected display values come from camera photos of the real AW2816 (see AUTOMATION.md)."""
import io, json, os, socket, tempfile, unittest
from contextlib import redirect_stdout

import awlib, awctl, awosc, awsurface
from awlib import AW, AWError, Mixer
from fakeaw import FakeAW


def mixer():
    fake = FakeAW()
    return fake, Mixer(AW(fake, pace=0, timeout=0.05))


class Tables(unittest.TestCase):
    def test_fader_curve(self):
        self.assertEqual(awlib.db_to_fader(0), 101)
        self.assertEqual(awlib.db_to_fader(6), 127)
        self.assertEqual(awlib.db_to_fader('-inf'), 0)
        self.assertEqual(awlib.fader_to_db(19), -35)        # input 1 on the VIEW page
        self.assertIsNone(awlib.fader_to_db(0))
        for raw in range(1, 128):
            self.assertEqual(awlib.db_to_fader(awlib.fader_to_db(raw)), raw)

    def test_symphonic_photo(self):
        t = awlib.effect_type('Symphonic')
        raws = [249, 60, 599, 1, 12, 41, 18, 38, 14, 21, 33]
        want = [12.5, 60, 59.9, 'Tri', 42.5, 8.5, 280, 7.0, 2.0, 170, 4.5]
        names = awlib.EFFECT_TYPES[t][1]
        for n, r, w in zip(names, raws, want):
            to_user, to_raw = awlib.param_codec(t, n)
            self.assertEqual(to_user(r), w, n)
            self.assertEqual(to_raw(w), r, n)

    def test_delay_rev_factory(self):
        t = awlib.effect_type('delay+rev')
        raws = [4100, 3980, 4100, 146, 0, 33, 250, 6, 10, 94, 0, 72, 46]
        want = [410.0, 398.0, 410.0, 47, 0.1, 3.6, 25.0, 0.7, 10, 94, 'Thru', 3150, 46]
        for n, r, w in zip(awlib.EFFECT_TYPES[t][1], raws, want):
            self.assertEqual(awlib.param_codec(t, n)[0](r), w, n)

    def test_reverb_tables(self):
        t = awlib.effect_type(1)
        self.assertEqual(awlib.param_codec(t, 'LPF')[0](101), 'Thru')
        self.assertEqual(awlib.param_codec(t, 'LPF')[0](0), 50.0)
        self.assertEqual(awlib.param_codec(t, 'HPF')[1]('thru'), 0)
        self.assertEqual(awlib.param_codec(t, 'HPF')[0](1), 21.2)
        self.assertEqual(awlib.param_codec(t, 'GATE LVL')[0](0), 'OFF')
        self.assertEqual(awlib.param_codec(t, 'GATE LVL')[0](1), -60)
        self.assertEqual(awlib.param_codec(t, 'REV TIME')[1](2.5), 22)
        self.assertEqual(awlib.param_codec(t, 'HOLD')[0](215), 1960)
        self.assertEqual(awlib.param_codec(t, 'DECAY')[0](159), 42300)

    def test_screen_verified_layouts(self):
        """Raw slots of factory programs -> values the AW2816 screen showed (camera pass, all 41 types)."""
        cases = {
            'Mono Delay': ([0, 2500, 139, 5, 0, 92], {'DELAY': 250.0, 'FB.GAIN': 40, 'HI.RATIO': 0.6, 'HPF': 'Thru', 'LPF': 10000}),
            'Delay LCR': ([0, 2500, 0, 7500, 0, 5000, 180, 180, 180, 0, 7500, 139, 5, 0, 101],
                          {'DELAY C': 750.0, 'LEVEL R': 80, 'FB.DLY': 750.0, 'FB.GAIN': 40, 'LPF': 'Thru'}),
            'Ring Mod.': ([0, 0, 9055, 3, 60], {'SOURCE': 'OSC', 'OSC FREQ': 905.5, 'FM FREQ': 0.2, 'FM DEPTH': 60}),
            'Early Ref.': ([1, 23, 7, 50, 7, 85, 10, 101, 3, 0, 95], {'TYPE': 'L-Hall', 'ROOMSIZE': 2.4, 'ER NUM.': 11,
                                                                      'FB.GAIN': 2, 'LPF': 11800}),
            'Dual Pitch': ([12, 37, 0, 600, 99, 200, 31, 47, 32, 300, 99, 160, 5],
                           {'PITCH 1': -12, 'FINE 1': -13, 'PAN 1': -16, 'LEVEL 1': 100, 'PITCH 2': 7, 'PAN 2': 16,
                            'LEVEL 2': 60, 'MODE': 6}),
            'Rotary': ([1, 1, 80, 5, 100, 95, 12, 41], {'ROTATE': 'START', 'SPEED': 'FAST', 'SLOW': 0.65, 'FAST': 2.1}),
            'Amp Simulate': ([1, 0, 2, 90, 60, 20, 95, 100, 91, 37, 26, 28],
                             {'AMP TYPE': 'STK-M2', 'EQ F': 850, 'EQ G': 1.0, 'EQ Q': 0.4}),
            'Dyna.Phaser': ([0, 62, 11, 29, 4, 0, 70], {'SOURCE': 'INPUT', 'FB.GAIN': -88, 'STAGE': 10, 'DIR.': 'UP', 'DECAY': 944}),
            'Rev->Pan': ([49, 300, 7, 10, 82, 0, 94, 12, 98, 0, 0, 30], {'REV TIME': 6.0, 'LPF': 11200, 'FREQ.': 0.65, 'DIR.': 'L<->R'}),
            'Dist->Delay': ([0, 90, 40, 4, 3, 0, 3850, 129, 2, 6, 78, 23], {'TONE': -6, 'DELAY': 385.0, 'FB.GAIN': 30, 'DLY BAL': 23}),
            'Multi Filter': ([0, 2, 1, 74, 62, 60, 100, 100, 100, 2, 2, 2],
                             {'TYPE 1': 'LPF', 'TYPE 2': 'BPF', 'TYPE 3': 'HPF', 'FREQ. 1': 2000, 'FREQ. 2': 1000, 'FREQ. 3': 900}),
        }
        for tname, (slots, want) in cases.items():
            t = awlib.effect_type(tname)
            for name, slot, w in awlib.layout(t):
                if name in want:
                    v = slots[slot] << 16 | slots[slot + 1] if w == 2 else slots[slot]
                    self.assertEqual(awlib.param_codec(t, name)[0](v), want[name], '%s %s' % (tname, name))
                    self.assertEqual(awlib.param_codec(t, name)[1](want[name]), v, '%s %s back' % (tname, name))

    def test_hq_pitch_photo(self):
        t = awlib.HQ_PITCH
        got = [awlib.param_codec(t, n)[0](r) for n, r in zip(awlib.EFFECT_TYPES[t][1], [10, 64, 4000, 153, 6])]
        self.assertEqual(got, [-2, 14, 400.0, 54, 7])

    def test_types_and_codes(self):
        self.assertEqual(len(awlib.EFFECT_TYPES), 41)
        self.assertEqual(awlib.EFFECT_TYPES[40][0], 'Multi Filter')
        self.assertEqual(awlib.effect_type('rev->chorus'), 29)
        self.assertEqual(awlib.OUTPUT_CODES['BUS1'], 46)
        self.assertEqual(awlib.OUTPUT_CODES['DIR8'], 61)
        self.assertEqual(awlib.CODE_NAMES[42], 'STL')
        self.assertEqual(awlib.channel('mon16')[2], 23)
        self.assertEqual(awlib.channel('rtn2')[2], 25)
        with self.assertRaises(AWError): awlib.channel('in9')

    def test_frames(self):
        msgs, rest = awlib.frames(b'\xf8\xc0\x05\xf0\x43\x10\xf7\xb0\x01')
        self.assertEqual(msgs, [b'\xc0\x05', b'\xf0\x43\x10\xf7'])
        self.assertEqual(rest, b'\xb0\x01')


class Device(unittest.TestCase):
    def test_read_write_and_refusal(self):
        fake, m = mixer()
        m.aw.write(400, [1, 2, 3], verify=True)
        self.assertEqual(m.aw.read(399, 5), [0, 1, 2, 3, 0])
        with self.assertRaises(AWError): m.aw.write(33, [200], verify=True)   # fader > 127 refused
        with self.assertRaises(AWError): m.aw.write(1429, [1, 2])

    def test_long_read_chunks(self):
        fake, m = mixer()
        fake.mem[1000:1300] = [i % 256 for i in range(300)]
        self.assertEqual(m.aw.read(1000, 300), fake.mem[1000:1300])

    def test_snapshot_restore(self):
        fake, m = mixer()
        snap = m.aw.snapshot()
        m.fader('in1', db=-20); m.on('in2', False); m.fx_load(1, 'Symphonic'); m.fx_param(1, 'depth', 33)
        self.assertNotEqual(m.aw.snapshot(), snap)
        m.aw.restore(snap)
        self.assertEqual(m.aw.snapshot(), snap)

    def test_keys_and_functions(self):
        fake, m = mixer()
        m.aw.key('HOME')
        self.assertEqual(fake.keys, [(8, 2, True), (8, 2, False)])
        m.scene_recall(3)
        self.assertEqual(fake.functions[-1], (0, 3, 0))
        with self.assertRaises(AWError): m.scene_store(0)

    def test_setup_dump(self):
        fake, m = mixer()
        self.assertEqual(bytes(m.aw.setup_dump()[240:246]), b'AW2816')


class Controls(unittest.TestCase):
    def test_fader_on_pan(self):
        fake, m = mixer()
        self.assertEqual(m.fader('in3', db=-10)['raw'], 57)
        self.assertEqual(fake.mem[35], 57)
        self.assertEqual(m.fader('st', db=0)['db'], 0.0)
        self.assertEqual(fake.mem[59], 127)     # master curve: 0 dB is the top (measured)
        self.assertEqual(m.fader('bus2', raw=0)['db'], None)
        self.assertFalse(m.on('in2', False)); self.assertEqual(fake.mem[263], 0xFD)
        self.assertTrue(m.on('rtn2', True)); self.assertEqual(fake.mem[267], 1 << 5)
        self.assertEqual(m.pan('in1', -8), -8); self.assertEqual(fake.mem[356], 8)
        with self.assertRaises(AWError): m.pan('in1', 20)
        with self.assertRaises(AWError): m.on('bus1', True)          # monitors are mapped now; buses have no ON

    def test_send_route_groups_fade(self):
        fake, m = mixer()
        r = m.send('mon2', 5, db=-6, on=True, post=True)       # mon2 = channel index 9
        self.assertEqual(fake.mem[74 + 6 * 9 + 4], awlib.db_to_fader(-6))
        self.assertTrue(r['on'] and r['post'])
        self.assertEqual(fake.mem[298 + 9], 1 << 4)
        self.assertTrue(m.route('in4', 'bus3', True)); self.assertEqual(fake.mem[327], 4)
        self.assertTrue(m.route('in4', 'st', True)); self.assertEqual(fake.mem[351], 8)
        m.route('rtn1', 'bus3', True); m.route('rtn1', 'bus4', True); self.assertEqual(fake.mem[348] & 12, 12)
        self.assertTrue(m.route('rtn2', 'bus4', True)); self.assertEqual(fake.mem[349] & 8, 8)
        self.assertTrue(m.route('mon11', 'bus6', True)); self.assertEqual(fake.mem[342], 32)
        self.assertTrue(m.route('rtn2', 'st', True)); self.assertEqual(fake.mem[355], 32)
        self.assertTrue(m.route('mon11', 'st', True)); self.assertTrue(m.route('mon2', 'st', True)); self.assertEqual((fake.mem[352], fake.mem[353]), (4, 2))
        self.assertRaises(awlib.AWError, m.route, 'rtn1', 'bus9', True)
        self.assertEqual(m.group('rtn1', 'mute', 'G'), 'G'); self.assertEqual(fake.mem[1277 + 24], 4)
        self.assertIsNone(m.group('rtn1', 'mute', 'none'))
        self.assertEqual(m.fade('st', 2.5), 2.5); self.assertEqual(fake.mem[1333], 25)
        with self.assertRaises(AWError): m.fade('in1', 30)
        self.assertEqual(m.eq('in1', 'high', gain_db=-3.5)['gain_db'], -3.5)
        self.assertEqual(fake.mem[484 + 14], 256 - 7)

    def test_patching(self):
        fake, m = mixer()
        self.assertEqual(m.input_source(1, 'slot1'), 'SLOT1'); self.assertEqual(fake.mem[1334], 24)
        self.assertEqual(m.slot_out(1, 'bus1'), 'BUS1'); self.assertEqual(fake.mem[1366], 46)
        self.assertEqual(m.omni_out(3, 'aux3'), 'AUX3'); self.assertEqual(fake.mem[1364], 64)
        self.assertEqual(m.rec_input(13, 'bus4'), 'BUS4')
        with self.assertRaises(AWError): m.slot_out(1, 'nowhere')

    def test_effects(self):
        fake, m = mixer()
        info = m.fx_load(1, 'reverb hall')
        self.assertEqual((info['type'], info['type_name']), (0, 'Reverb Hall'))
        self.assertEqual(fake.functions[-1], (3, 0, 24))
        self.assertEqual(m.fx_param(1, 'rev time', 2.5), 2.5)
        self.assertEqual(fake.mem[1138:1140], [0, 22])
        self.assertEqual(m.fx_param(1, 'ini.dly', 400.0), 400.0)
        self.assertEqual(fake.mem[1140:1142], [0x0F, 0xA0])            # 4000, both bytes in one message
        self.assertEqual(m.fx_param(1, 'lpf', 'Thru'), 'Thru')
        self.assertEqual(m.fx_param(1, 'mix', 70), 70); self.assertEqual(fake.mem[1178], 70)
        with self.assertRaises(AWError): m.fx_param(1, 'depth', 3)
        with self.assertRaises(AWError): m.fx_load(1, 19)                # HQ.Pitch is effect 2 only
        self.assertEqual(m.fx_load(2, 19)['type_name'], 'HQ.Pitch')
        self.assertEqual(m.fx_param(2, 'pitch', -5), -5)
        self.assertEqual(m.fx_info(2)['params']['PITCH'], -5)
        m.fx_load(1, 'mono delay')
        self.assertEqual(m.fx_param(1, 'delay', 1234.5), 1234.5)
        self.assertEqual(fake.mem[1138:1142], [0, 0, 12345 >> 8, 12345 & 255])     # 32-bit, one message
        self.assertEqual(m.fx_param(1, 'fb.gain', -20), -20)
        self.assertEqual(m.fx_info(1)['params']['DELAY'], 1234.5)


class Cli(unittest.TestCase):
    def run_cli(self, *argv):
        fake = FakeAW(); buf = io.StringIO()
        with redirect_stdout(buf):
            rc = awctl.main(list(argv), port=fake)
        return rc, buf.getvalue(), fake

    def test_commands(self):
        rc, out, fake = self.run_cli('--json', 'fader', 'in1', '-10')
        self.assertEqual((rc, json.loads(out)), (0, {'raw': 57, 'db': -10.0}))
        rc, out, fake = self.run_cli('fx', '1', 'set', 'rev time', '3.6')
        self.assertEqual(rc, 0); self.assertEqual(out.strip(), '3.6')
        rc, out, _ = self.run_cli('key', 'NOPE')
        self.assertEqual(rc, 1)
        rc, out, _ = self.run_cli('scene', 'store', '5')
        self.assertEqual(rc, 1)                                    # needs --yes
        rc, out, _ = self.run_cli('--json', 'status')
        self.assertEqual(json.loads(out)['inputs']['in1']['fader_db'], 0.0)

    def test_snapshot_never_overwrites(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, 's.json')
            self.assertEqual(self.run_cli('snapshot', f)[0], 0)
            self.assertEqual(self.run_cli('snapshot', f)[0], 1)
            self.assertEqual(self.run_cli('restore', f)[0], 0)


class Osc(unittest.TestCase):
    def setUp(self):
        self.fake = FakeAW()
        self.m = Mixer(AW(self.fake, pace=0, timeout=0.05))
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); self.srv.bind(('127.0.0.1', 0))
        self.cli = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); self.cli.bind(('127.0.0.1', 0))
        self.cli.settimeout(1)
        self.b = awosc.Bridge(self.m, self.srv)

    def tearDown(self):
        self.srv.close(); self.cli.close()

    def call(self, path, *args):
        self.b.handle(path, list(args), self.cli.getsockname())
        return awosc.osc_decode(self.cli.recvfrom(4096)[0])[0]

    def test_codec_roundtrip(self):
        data = awosc.osc_encode('/aw/fader', 'in1', -10.5, 3)
        self.assertEqual(awosc.osc_decode(data), [('/aw/fader', ['in1', -10.5, 3])])
        bundle = b'#bundle\0' + b'\0' * 8 + len(data).to_bytes(4, 'big') + data
        self.assertEqual(awosc.osc_decode(bundle), [('/aw/fader', ['in1', -10.5, 3])])

    def test_set_query_error(self):
        self.assertEqual(self.call('/aw/ping'), ('/aw/pong', []))
        self.assertEqual(self.call('/aw/fader', 'in2', -10.0), ('/aw/fader', ['in2', -10.0]))
        self.assertEqual(self.fake.mem[34], 57)
        self.assertEqual(self.call('/aw/fader', 'in2'), ('/aw/fader', ['in2', -10.0]))
        self.assertEqual(self.call('/aw/fader', 'in2', -99.0)[1][1], float('-inf'))
        self.assertEqual(self.call('/aw/on', 'in1', 0), ('/aw/on', ['in1', 0]))
        self.assertEqual(self.call('/aw/fx/load', 1, 'Symphonic'), ('/aw/fx/load', [1, 'Symphonic']))
        self.assertEqual(self.call('/aw/fx/param', 1, 'EQ F', 280.0), ('/aw/fx/param', [1, 'EQ F', 280.0]))
        self.assertEqual(self.call('/aw/fx/bypass', 1, 0), ('/aw/fx/bypass', [1, 0]))
        self.assertEqual(self.call('/aw/fx/bypass', 2, 1), ('/aw/fx/bypass', [2, 1]))
        self.assertEqual(self.call('/aw/slot', 2, 'DIR3'), ('/aw/slot', [2, 'DIR3']))
        path, args = self.call('/aw/fader', 'in9', 0.0)
        self.assertEqual((path, args[0]), ('/aw/error', '/aw/fader'))
        self.assertEqual(self.call('/aw/nope')[0], '/aw/error')

    def test_coalesce(self):
        a = ('127.0.0.1', 1)
        batch = [('/aw/fader', ['in1', -20.0], a), ('/aw/fader', ['in2', -5.0], a), ('/aw/fader', ['in1'], a),
                 ('/aw/fader', ['in1', -10.0], a)]
        self.assertEqual(awosc.Bridge.coalesce(batch),
                         [('/aw/fader', ['in2', -5.0], a), ('/aw/fader', ['in1'], a), ('/aw/fader', ['in1', -10.0], a)])

    def test_feedback(self):
        self.assertEqual(self.call('/aw/subscribe'), ('/aw/subscribed', [self.cli.getsockname()[1]]))
        msg = bytes([0xF0, 0x43, 0x10, 0x3E, 0x07, 0x00, 0x00, 33, 6, 5, 0xF7])    # input 1 fader moved to 101
        self.b.feedback([msg])
        got = [awosc.osc_decode(self.cli.recvfrom(4096)[0])[0] for _ in range(2)]
        self.assertEqual(got, [('/aw/changed', [33, 101]), ('/aw/fader', ['in1', 0.0])])

    def test_feedback_bits_ccs_and_raw(self):
        """The exact messages the AW sent for ON keys (2026-12-21), a pan CC and something unknown."""
        self.call('/aw/subscribe')
        msgs = [bytes.fromhex('f0 43 10 3e 07 40 02 09 00 01 f7'),     # monitor 1+2 (paired) OFF
                bytes.fromhex('f0 43 10 3e 07 40 02 08 08 f7'),        # monitor 9 ON
                bytes.fromhex('b0 29 7f'),                             # input 1 ON by CC 41
                bytes.fromhex('b0 44 00'),                             # input 5 pan to L16 by CC 68
                bytes.fromhex('b0 17 7f'),                             # stereo master to the top by CC 23
                bytes.fromhex('f0 43 10 3e 07 10 00 29 60 60 f7'),     # monitor 1+2 (paired) faders, 7-bit
                bytes.fromhex('f0 43 10 3e 07 20 00 21 05 f7')]        # a format we haven't seen
        self.b.feedback(msgs)
        got = []
        while True:
            try: got.append(awosc.osc_decode(self.cli.recvfrom(4096)[0])[0])
            except socket.timeout: break
            self.cli.settimeout(0.2)
        self.assertEqual(got, [
            ('/aw/bit', [265, 0, 0]), ('/aw/on', ['mon1', 0]), ('/aw/bit', [265, 1, 0]), ('/aw/on', ['mon2', 0]),
            ('/aw/bit', [264, 0, 1]), ('/aw/on', ['mon9', 1]),
            ('/aw/bit', [263, 0, 1]), ('/aw/on', ['in1', 1]),
            ('/aw/changed', [360, 0]), ('/aw/pan', ['in5', -16]),
            ('/aw/changed', [59, 127]), ('/aw/fader', ['st', 0.0]),
            ('/aw/changed', [41, 96]), ('/aw/fader', ['mon1', awlib.fader_to_db(96)]),
            ('/aw/changed', [42, 96]), ('/aw/fader', ['mon2', awlib.fader_to_db(96)]),
            ('/aw/raw', ['f0 43 10 3e 07 20 00 21 05 f7'])])

    def test_decode_tx_cc_scaling(self):
        # pan CCs measured against memory: 0 -> 0 (L16), 63/64/65 -> 16, 126/127 -> 32
        self.assertEqual([awlib.decode_tx(bytes([0xB0, 68, v]))[0][2] for v in (0, 64, 127)], [0, 16, 32])
        self.assertEqual(awlib.decode_tx(bytes([0xB0, 45, 0])), [('bit', 263, 4, 0)])
        self.assertIsNone(awlib.decode_tx(bytes([0xB1, 1, 0])))                 # another MIDI channel


class SurfaceTests(unittest.TestCase):
    """REMOTE B layer: faders send CC 7 on MIDI channels 9-16, ON keys anything else on the strip's channel."""

    class Seq:
        def __init__(self): self.sent = []
        def send(self, data): self.sent.append(bytes(data).hex(' '))

    def setUp(self):
        self.rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); self.rx.bind(('127.0.0.1', 0)); self.rx.settimeout(1)
        self.seq = self.Seq()
        self.s = awsurface.Surface(self.rx.getsockname(), self.seq)

    def tearDown(self):
        self.rx.close()

    def got(self):
        return awosc.osc_decode(self.rx.recvfrom(4096)[0])[0]

    def test_decode(self):
        d = lambda h: awlib.decode_tx(bytes.fromhex(h))
        self.assertEqual(d('b8 07 65'), [('remote', 1, 'fader', 101)])
        self.assertEqual(d('bf 07 7f'), [('remote', 8, 'fader', 127)])
        self.assertEqual(d('b9 50 00'), [('remote', 2, 'on', 0)])
        self.assertEqual(d('9c 3c 40'), [('remote', 5, 'on', 1)])
        self.assertEqual(d('8c 3c 00'), [])
        self.assertEqual(d('b0 07 10'), [('byte', 39, 16)])             # channel 1 is still the AW's own table
        self.assertIsNone(d('b1 07 10'))

    def test_fader_curve(self):
        self.assertEqual([awsurface.fader_amp(r) for r in (0, 101, 127)], [0.0, 1.0, 1.9953])

    def test_mixer_and_score(self):
        self.s.feed(awlib.decode_tx(bytes.fromhex('b8 07 65')))           # fader 1 at 0 dB
        self.assertEqual(self.got(), ('/mixer/set', ['groupLevel0', 1.0]))
        press8 = bytes.fromhex('bf 50 7f')                                # ON 8 as programmed with LEARN
        self.s.feed(awlib.decode_tx(press8))                              # first press: mute, score on
        self.assertEqual(self.got(), ('/mixer/set', ['group7Mute', 1.0]))
        self.s.feed(awlib.decode_tx(press8))                              # second press: back
        self.assertEqual(self.got(), ('/mixer/set', ['group7Mute', 0.0]))
        self.assertEqual(self.seq.sent, ['b0 01 65', 'b0 12 7f', 'b0 12 00'])

    def test_osc_bridge_passes_remote_moves(self):
        b = awosc.Bridge(Mixer(AW(FakeAW(), pace=0, timeout=0.05)), self.rx, surface=self.s)
        out = b.feedback([bytes.fromhex('ba 07 00'), bytes.fromhex('b0 01 65')])
        self.assertEqual(out, [('/aw/remote', 3, 'fader', 0), ('/aw/changed', 33, 101), ('/aw/fader', 'in1', 0.0)])
        self.assertEqual(self.got(), ('/mixer/set', ['groupLevel2', 0.0]))
        self.assertEqual(self.seq.sent, ['b0 03 00'])


class Dynamics(unittest.TestCase):
    def test_presets_as_photographed(self):
        fake, m = mixer()
        fake.mem[930:938] = [0, 0, 246, 9, 6, 37, 8, 0]          # preset 13 Syn.Bass on input 2
        self.assertEqual(m.dyn('in2'), {'type': 'COMP', 'on': False, 'key': 'SELF POST', 'link': 'OFF', 'threshold': -10,
                                        'attack': 9, 'gain': 3.0, 'release': 229, 'ratio': 3.5, 'knee': 'hard'})
        fake.mem[938:946] = [0, 2, 237, 93, 234, 202, 113, 0]    # preset 35 BGM Ducking on input 3
        d = m.dyn('in3')
        self.assertEqual((d['type'], d['threshold'], d['attack'], d['range'], d['hold'], d['decay']),
                         ('DUCKING', -19, 93, -22, 1100, 5800))

    def test_sidechain_settings(self):
        fake, m = mixer()
        fake.mem[930:938] = [52, 0, 246, 9, 6, 37, 8, 0]          # linked, key AUX2
        d = m.dyn('in2', key='LEFT POST', link='OFF', threshold=-18, ratio=2, attack=0, release=100, gain=0, knee=2)
        self.assertEqual(fake.mem[930:938], [0x40, 0, 238, 0, 0, 18, 5, 2])
        self.assertEqual((d['key'], d['link'], d['ratio'], d['release']), ('LEFT POST', 'OFF', 2.0, 101))
        with self.assertRaises(AWError): m.dyn('in2', threshold=-60)

    def test_compander_width_and_gain(self):
        fake, m = mixer()
        fake.mem[938:946] = [0, 5, 248, 11, 9, 21, 4, 30]          # input 3 as photographed: COMPANDER S
        d = m.dyn('in3')
        self.assertEqual((d['type'], d['threshold'], d['attack'], d['ratio'], d['release'], d['width'], d['gain']),
                         ('COMPANDER S', -8, 11, 1.7, 117, 10, -15.0))
        d = m.dyn('in3', width=20, gain=-3)
        self.assertEqual((d['width'], d['gain'], fake.mem[942], fake.mem[945]), (20, -3.0, 19, 6))
        with self.assertRaises(AWError): m.dyn('in3', gain=3)

    def test_monitor_on_and_fader(self):
        fake, m = mixer()
        fake.mem[264] = fake.mem[265] = 255
        self.assertFalse(m.on('mon3', False)); self.assertEqual(fake.mem[265], 251)
        self.assertFalse(m.on('mon16', False)); self.assertEqual(fake.mem[264], 127)
        self.assertEqual(m.fader('mon16', raw=36)['db'], -19.5); self.assertEqual(fake.mem[56], 36)

    def test_fx_bypass(self):
        fake, m = mixer()
        fake.mem[1182] = 1
        self.assertTrue(m.fx_bypass(1))
        self.assertFalse(m.fx_bypass(1, False))
        self.assertEqual(fake.mem[1182], 0)
        self.assertTrue(m.fx_bypass(2, True))
        self.assertEqual(fake.mem[1246], 1)

    def test_restore_recalls_dynamics_type(self):
        fake, m = mixer()
        snap = list(fake.mem); snap[922 + 8 * 2 + 1] = 2           # input 3 was DUCKING
        m.aw.restore(snap)
        self.assertEqual(fake.mem[939], 2)
        self.assertIn((2, 34, 2), fake.functions)

    def test_send_pre_polarity(self):
        fake, m = mixer()
        m.send('in1', 1, post=False)                             # pre-fader = bit set (measured)
        self.assertEqual(fake.mem[272] & 1, 1)
        self.assertFalse(m.send('in1', 1)['post'])
        m.send('in1', 1, post=True)
        self.assertEqual(fake.mem[272] & 1, 0)


class Eq(unittest.TestCase):
    def test_as_photographed(self):
        fake, m = mixer()
        fake.mem[516:532] = [0, 124, 255, 5, 23, 72, 0, 0, 23, 96, 0, 0, 40, 112, 0, 3]   # input 3, test song
        self.assertEqual(m.eq('in3', 'low'), {'type': 'HPF', 'f': 20158.7, 'on': False})
        self.assertEqual(m.eq('in3', 'lmid'), {'type': 'PEAK', 'f': 1000.0, 'gain_db': 0.0, 'q': 0.7})
        self.assertEqual(m.eq('in3', 'high'), {'type': 'H.SHELF', 'f': 10079.4, 'gain_db': 0.0})
        self.assertEqual([awlib.eq_f_raw(x) for x in (16, 21, 281, 4000, 8980, 16900)], [0, 5, 50, 96, 110, 121])

    def test_write(self):
        fake, m = mixer()
        d = m.eq('in3', 'low', type='HPF', f=80, filt=True)
        self.assertEqual((d['type'], d['on'], fake.mem[517]), ('HPF', True, awlib.eq_f_raw(80)))
        d = m.eq('in3', 'hmid', f=2500, q=1.4, gain_db=-4.5)
        self.assertEqual(d, {'type': 'PEAK', 'f': round(1000 * 2 ** ((awlib.eq_f_raw(2500) - 72) / 12), 1), 'gain_db': -4.5, 'q': 1.4})
        with self.assertRaises(AWError): m.eq('in3', 'lmid', f=25000)
        with self.assertRaises(AWError): m.eq('in3', 'lmid', gain_db=18.5)
        with self.assertRaises(AWError): m.eq('in3', 'lmid', type='HPF')


class PanelLogTests(unittest.TestCase):
    def test_describe(self):
        import awpanel
        d = lambda h, names=None: [awpanel.describe(c, names)[:2] for c in awlib.decode_tx(bytes.fromhex(h))]
        names = {'in3': 'clap', 'in1': 'kick'}
        self.assertEqual(d('b0 03 65', names), [('in3 (clap) fader', '0.0 dB')])            # CC 3 = input 3 fader
        self.assertEqual(d('b0 29 00', names), [('in1 (kick) ON', 'off')])
        self.assertEqual(d('b0 44 00'), [('in5 pan', 'L16')])
        self.assertEqual(d('b0 17 7f')[0][0], 'st fader')
        a = 74 + 6 * 2 + 5                                                                  # in3 AUX6 send
        self.assertEqual(awpanel.describe(('byte', a, 0), names)[:2], ('in3 (clap) AUX6 send', 'off'))
        self.assertEqual(awpanel.describe(('byte', a, 101), names)[:2], ('in3 (clap) AUX6 send', '0.0 dB'))
        self.assertEqual(awpanel.describe(('byte', 484 + 16 + 6, 252))[:2], ('in2 EQ lmid gain', '-2.0 dB'))
        self.assertEqual(awpanel.describe(('byte', 922 + 8 + 2, 240))[:2], ('in2 dyn threshold', '-16 dB'))
        self.assertEqual(awpanel.describe(('bit', 917, 3, 1))[:2], ('in4 dynamics', 'on'))
        self.assertEqual(awpanel.describe(('bit', 298 + 2, 5, 0))[:2], ('in3 AUX6 send', 'off'))
        self.assertEqual(awpanel.describe(('byte', 1182, 1))[:2], ('fx1 bypass', 'on'))
        self.assertEqual(awpanel.describe(('bit', 1304, 0, 0))[:2], ('pair in1-in2', 'unpaired'))

    def test_bursts_merge(self):
        import awpanel
        now = [0.0]; lines = []
        log = awpanel.PanelLog(lines.append, {'in3': 'clap'}, clock=lambda: now[0])
        a = 74 + 6 * 2 + 5
        for i, raw in enumerate([90, 80, 70, 60]):
            log.feed([('byte', a, raw)], 'bar 37 beat %.2f' % (2.5 + i * .25)); now[0] += .05; log.flush()
        self.assertEqual(lines, [])                                   # still moving
        now[0] += .5; log.flush()
        self.assertEqual(len(lines), 1)
        self.assertIn('bar 37 beat 2.50 .. bar 37 beat 3.25', lines[0])
        self.assertIn('in3 (clap) AUX6 send', lines[0]); self.assertIn('-> ', lines[0])
        lines.clear()
        log.state = [0] * awlib.EDIT_SIZE; log.state[263] = 0xFF
        for v in (0, 0, 1):                                           # two presses; the CC and bit report of one press
            log.feed([('bit', 263, 2, v)], 'bar 40 beat %d' % (1 + v))
        self.assertEqual([l.split()[-1] for l in lines], ['off', 'on'])

    def test_bridge_logs_panel_moves(self):
        import awbridge, io
        fake, m = mixer()
        out = io.StringIO(); logged = []
        b = awbridge.Bridge(m.aw, verbose=False, log=logged.append, moves=out)
        b.panel.names = {'in3': 'clap'}
        b.started, b.tick = True, 96 * 36 + 36                          # bar 37 beat 2.50
        fake.out.append(bytes.fromhex('b0 03 40'))                       # in3 fader moved on the panel
        with b.port_lock: b.drain(0)
        b.panel.flush(force=True)
        self.assertIn('bar 37 beat 2.50', out.getvalue()); self.assertIn('in3 (clap) fader', out.getvalue())
        self.assertTrue(logged and logged[0].startswith('panel: '))


    def test_bridge_live_tweak_keeps_forwarding(self):
        import awbridge, io, json
        fake, m = mixer()
        b = awbridge.Bridge(m.aw, verbose=False, log=lambda s: None, moves=io.StringIO())
        b.panel.names = {'in3': 'clap'}; b.mode = 'forward'
        b.on_setup(json.dumps({'cmds': [['/aw/fader', 'bus1', -3], ['/aw/send', 'clap', 6, -25]]}))
        self.assertEqual(b.mode, 'forward')
        self.assertAlmostEqual(m.fader('bus1')['db'], -3, delta=.6)
        self.assertAlmostEqual(m.send('in3', 6)['db'], -25, delta=1)


class RecorderSync(unittest.TestCase):
    def test_mmc_messages(self):
        self.assertEqual(awlib.mmc_message('play'), bytes.fromhex('f07f7f0602f7'))
        self.assertEqual(awlib.mmc_message('arm', '1'), bytes.fromhex('f07f7f0640054f03200000f7'))
        self.assertEqual(awlib.mmc_message('arm', '1-8'), bytes.fromhex('f07f7f0640054f03603f00f7'))
        self.assertEqual(awlib.mmc_message('arm', '9,16'), bytes.fromhex('f07f7f0640054f0300' + '40' + '40' + 'f7'))
        self.assertEqual(awlib.mmc_message('arm', 'none'), bytes.fromhex('f07f7f0640054f03000000f7'))
        self.assertEqual(awlib.mmc_message('locate', 65.5), bytes.fromhex('f07f7f06440601600105' + '0f' + '00f7'))
        with self.assertRaises(AWError): awlib.mmc_message('arm', '17')
        with self.assertRaises(AWError): awlib.mmc_message('rewind')

    def test_frames_keep_realtime_in_order(self):
        data = b'\xf2\x00\x00\xfa\xf8\xf1\x10\xf8'
        self.assertEqual(awlib.frames(data)[0], [b'\xf2\x00\x00', b'\xf1\x10'])
        self.assertEqual(awlib.frames(data, True)[0], [b'\xf2\x00\x00', b'\xfa', b'\xf8', b'\xf1\x10', b'\xf8'])

    def test_bridge_passes_the_aws_clock_on(self):
        import awbridge, io, types
        fake, m = mixer()
        sent, lines = [], []
        surface = types.SimpleNamespace(seq=types.SimpleNamespace(send=lambda d: sent.append(bytes(d))), feed=lambda c: c)
        b = awbridge.Bridge(m.aw, verbose=False, log=lines.append, surface=surface, moves=io.StringIO())
        self.assertIsNotNone(fake.on_realtime)
        fake.out = [b'\xf2\x00\x00', b'\xfa', b'\xf8', b'\xf1\x10', b'\xf8', b'\xfc']
        with b.port_lock: b.drain(0)
        self.assertEqual(sent, [b'\xf2\x00\x00', b'\xfa', b'\xf8', b'\xf8', b'\xfc'])     # MTC dropped
        b.panel.flush(force=True)
        self.assertFalse([l for l in lines if 'unknown' in l])

    def test_transport_and_recorder_input_as_live_tweaks(self):
        import awbridge, io, json
        fake, m = mixer()
        b = awbridge.Bridge(m.aw, verbose=False, log=lambda s: None, moves=io.StringIO())
        b.mode = 'forward'
        b.on_setup(json.dumps({'cmds': [['/aw/recin', 1, 'DIR1'], ['/aw/mmc', 'arm', '1-8'], ['/aw/mmc', 'play']]}))
        self.assertEqual(m.rec_input(1), 'DIR1')
        self.assertEqual(fake.mmc, [awlib.mmc_message('arm', '1-8'), awlib.mmc_message('play')])
        self.assertEqual(b.mode, 'forward')


class TrackChannels(unittest.TestCase):
    def test_track_on_switches_eq_dyn_and_pan(self):
        fake, m = mixer()
        self.assertTrue(m.dyn_on('mon1', True)); self.assertEqual(fake.mem[919] & 1, 1)
        self.assertTrue(m.dyn_on('mon9', True)); self.assertEqual(fake.mem[918] & 1, 1)
        m.eq_on('mon2', False); self.assertEqual(fake.mem[481] >> 1 & 1, 0)
        self.assertEqual(m.pan('mon3', -5), -5); self.assertEqual(fake.mem[356 + 10], 11)
        m.dyn('mon5', threshold=-20); self.assertEqual(fake.mem[922 + 8 * 12 + 2], 256 - 20)
        with self.assertRaises(AWError): m.delay_on('mon1', True)

    def test_setup_with_tracks_records_dry(self):
        import awbridge
        spec = {'inputs': {'1': {'src': 'SLOT1', 'db': 0, 'st': False}},
                'tracks': {'1': {'eq': {'low': {'type': 'HPF', 'f': 40, 'filt': True}}, 'dyn': {'type': 'COMP', 'threshold': -12},
                                 'pan': -4, 'sends': {'5': {'post': True}}},
                           '9': {'db': -6}},
                'recin': {'1': 'DIR1', '9': 'DIR1'}}
        cmds = awbridge.setup_commands(spec)
        self.assertIn(['/aw/route', 'in1', 'st', 0], cmds)
        self.assertIn(['/aw/fader', 'in1', 0.0], cmds)
        self.assertIn(['/aw/dyn/type', 'mon1', 'COMP'], cmds)
        self.assertIn(['/aw/pan', 'mon1', -4], cmds)
        self.assertIn(['/aw/recin', 9, 'DIR1'], cmds)
        self.assertLess(cmds.index(['/aw/fader', 'mon9', -99]), cmds.index(['/aw/fader', 'mon9', -6.0]))
        fake, m = mixer()
        awbridge.apply_setup(m, spec, log=lambda s: None)
        self.assertEqual(m.rec_input(9), 'DIR1')
        self.assertTrue(m.dyn_on('mon1')); self.assertEqual(m.dyn('mon1')['threshold'], -12)
        self.assertFalse(m.dyn_on('mon9')); self.assertAlmostEqual(m.fader('mon9')['db'], -6, delta=.6)
        with self.assertRaises(AWError): awbridge.setup_commands({'tracks': {'17': {}}})
        fake.mem[awlib.TRACK_PAIRS] = 0b100                # tracks 5-6 paired
        with self.assertRaises(AWError): awbridge.apply_setup(m, {'tracks': {'6': {}}}, log=lambda s: None)

    def test_channel_15_lanes_reach_track_channels(self):
        import awbridge
        aw = mixer()[1].aw
        self.assertEqual(awbridge.extra_mon(aw, 3, 114)[1], 'fader mon3 +0.0 dB')
        self.assertEqual(awbridge.extra_mon(aw, 36, 54)[1], 'aux5 mon16 -30.0 dB')
        self.assertEqual(awbridge.extra_mon(aw, 41, 114)[1], 'aux6 mon1 +0.0 dB')
        self.assertEqual(awbridge.extra_mon(aw, 61, 0)[1], 'pan mon1 -16')
        self.assertEqual(awbridge.extra_mon(aw, 17, 100), (None, None))
        self.assertEqual(awbridge.extra_mon(aw, 81, 100), (None, None))
        fake, m = mixer()
        b = awbridge.Bridge(m.aw, verbose=False, log=lambda s: None)
        b.mode, b.started = 'forward', True
        b.on_cc(14, 5, 102); b.on_cc(14, 25, 74); b.on_cc(14, 65, 127)
        self.assertAlmostEqual(m.fader('mon5')['db'], -6, delta=.6)
        self.assertAlmostEqual(m.send('mon5', 5)['db'], -20, delta=1)
        self.assertEqual(m.pan('mon5'), 16)
        with b.port_lock: b.load_state()
        n = b.forwarded
        b.on_cc(14, 5, 102)                                      # the same fader value again: not sent
        self.assertEqual((b.forwarded, b.skipped), (n, 1))
        b.on_cc(14, 5, 90)
        self.assertEqual(b.forwarded, n + 1)


class UndoTests(unittest.TestCase):
    def setUp(self):
        import awbridge, awpanel, tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.path = self.tmp.name + '/undo.jsonl'
        self.fake, self.m = mixer()
        self.b = awbridge.Bridge(self.m.aw, verbose=False, log=lambda s: None, journal=awpanel.Journal(self.path))
        with self.b.port_lock: self.b.load_state()
        self.b.panel.names = {'in3': 'clap'}

    def tearDown(self): self.tmp.cleanup()

    def panel(self, addr, values, msg):
        """A move on the panel: the AW's memory changes and it reports msg."""
        for v in values:
            self.fake.mem[addr] = v
            self.fake.out.append(bytes.fromhex(msg % v) if isinstance(msg, str) else msg(v))
            with self.b.port_lock: self.b.drain(0)
        self.b.panel.flush(force=True)

    def test_undo_a_fader_sweep_and_a_send(self):
        a6 = 74 + 6 * 2 + 5
        self.fake.mem[a6] = 80; self.fake.mem[35] = 101
        with self.b.port_lock: self.b.load_state()
        self.panel(35, [90, 70, 40], 'b0 03 %02x')                            # in3 fader pulled down
        byte = lambda v: bytes([0xF0, 0x43, 0x10, 0x3E, 0x07, 0x00, a6 >> 7, a6 & 0x7F, v >> 4, v & 15, 0xF7])
        self.panel(a6, [60, 0], byte)                                           # AUX6 send to off
        E = self.b.journal.entries
        self.assertEqual([e['control'] for e in E], ['in3 (clap) fader', 'in3 (clap) AUX6 send'])
        self.assertIn('0.0 dB -> ', E[0]['line'])                              # the true value before the sweep
        self.assertTrue(self.b.undo('1')[0].startswith('undone: '))
        self.assertEqual(self.fake.mem[a6], 80); self.assertEqual(self.fake.mem[35], 40)
        self.b.undo('1'); self.assertEqual(self.fake.mem[35], 101)
        self.assertEqual(self.b.undo('1'), ['nothing to undo'])

    def test_undo_skips_a_changed_control_and_play_scope(self):
        self.panel(36, [50], 'b0 04 %02x')                                     # in4 fader, before the play
        self.b.on_start()
        self.panel(35, [30], 'b0 03 %02x'); self.panel(37, [20], 'b0 05 %02x')
        self.fake.mem[37] = 99; self.b.track(bytes.fromhex('b0 05 63'))      # the score moved in5 since
        out = self.b.undo('play')
        self.assertTrue(out[0].startswith('skipped') and out[1].startswith('undone'))
        self.assertEqual((self.fake.mem[35], self.fake.mem[37], self.fake.mem[36]), (self.b.state[35], 99, 50))
        import awpanel
        j = awpanel.Journal(self.path)                                        # read back from the file
        self.assertEqual([e['control'] for e in j.pending('5')], ['in5 fader', 'in4 fader'])


class BridgeTests(unittest.TestCase):
    SPEC = {'bars': 4, 'inputs': {'1': {'src': 'SLOT1', 'pan': -5, 'sends': {'5': {'post': True}}}},
            'masters': {'aux5': 0}, 'fx': {'1': {'load': 'Stereo Delay', 'params': {'delay l': 391.3}, 'mix': 100}},
            'returns': {'rtn1': 6}, 'slots': {'1': 'ST L'}}

    def test_setup_applies_and_checks(self):
        import awbridge
        fake, m = mixer()
        fake.mem[1182] = 1
        n = awbridge.apply_setup(m, self.SPEC)
        self.assertGreater(n, 30)
        self.assertEqual(m.input_source(1), 'SLOT1')
        self.assertEqual(m.pan('in1'), -5)
        self.assertEqual(fake.mem[33], 0)                         # fader down
        self.assertTrue(m.send('in1', 5)['on']); self.assertFalse(m.send('in1', 6)['on'])
        self.assertEqual(m.fx_info(1)['type_name'], 'Stereo Delay')
        self.assertFalse(m.fx_bypass(1))
        with self.assertRaises(AWError): awbridge.apply_setup(m, {'inputs': {'9': {}}})
        with self.assertRaises(AWError): awbridge.setup_commands({'cmds': [['/aw/nope']]})

    def test_setup_batch_writes_only_changes(self):
        import awbridge
        fake, m = mixer()
        base = {k: v for k, v in self.SPEC.items() if k != 'fx'}  # an effect load resets its parameters: they go again
        awbridge.apply_setup(m, base)
        before = fake.writes
        awbridge.apply_setup(m, base)                            # the same setup again: nothing differs
        self.assertEqual(fake.writes, before)
        spec = dict(base, returns={'rtn1': 3})                   # one value differs: one write
        awbridge.apply_setup(m, spec)
        self.assertEqual(fake.writes, before + 1)

    def test_batch_reports_refused_values(self):
        fake, m = mixer()
        m.aw.begin_batch()
        m.aw.write(33, [200])                                     # out of range: the AW keeps the old value
        self.assertEqual(m.aw.read(33, 1), [200])                 # the batch's copy has it...
        with self.assertRaises(AWError): m.aw.end_batch()         # ...the check at the end finds the refusal
        self.assertIsNone(m.aw._cache)

    def test_setup_eq_and_dynamics(self):
        import awbridge
        fake, m = mixer()
        spec = {'inputs': {'2': {'eq': {'low': {'type': 'HPF', 'f': 35, 'filt': True}, 'hmid': {'f': 300, 'gain_db': -2, 'q': 1.4}},
                                 'dyn': {'type': 'COMP', 'threshold': -18, 'ratio': 2, 'attack': 30, 'release': 250, 'knee': 3, 'gain': 2}},
                           '3': {'dyn': {'type': 'GATE', 'threshold': -40, 'range': -30, 'hold': 20, 'decay': 200}}}}
        awbridge.apply_setup(m, spec)
        self.assertTrue(m.eq_on('in2')); self.assertTrue(m.dyn_on('in2')); self.assertFalse(m.eq_on('in3'))
        self.assertEqual(m.eq('in2', 'low'), {'type': 'HPF', 'f': m.eq('in2', 'low')['f'], 'on': True})
        self.assertAlmostEqual(m.eq('in2', 'low')['f'], 35, delta=2)
        hm = m.eq('in2', 'hmid'); self.assertEqual(hm['gain_db'], -2); self.assertAlmostEqual(hm['f'], 300, delta=15)
        d = m.dyn('in2')
        self.assertEqual((d['type'], d['threshold'], d['ratio'], d['attack'], d['knee'], d['gain']), ('COMP', -18, 2.0, 30, 3, 2.0))
        self.assertEqual(d['key'], 'SELF POST')
        g = m.dyn('in3'); self.assertEqual((g['type'], g['on'], g['threshold'], g['range']), ('GATE', True, -40, -30))
        awbridge.apply_setup(m, {'inputs': {'2': {}}})               # not given: off again
        self.assertFalse(m.eq_on('in2')); self.assertFalse(m.dyn_on('in2'))
        self.assertEqual(m.eq('in2', 'high')['gain_db'], 0)          # bands not given: flat
        self.assertEqual(m.eq('in2', 'high')['type'], 'PEAK')
        for bad in ({'eq': {'mid': {}}}, {'eq': {'low': {'gain': 1}}}, {'dyn': {'ratio': 2, 'speed': 1}}, {'dyn': {'type': 'LIMIT'}}):
            with self.assertRaises(AWError): awbridge.apply_setup(m, {'inputs': {'1': bad}})

    def test_setup_dynamics_on_a_stereo_pair(self):
        import awbridge
        fake, m = mixer()
        fake.input_pairs = [(1, 2)]                                   # a recall on in1 or in2 loads both
        gate = {'type': 'GATE', 'threshold': -45, 'range': -20}
        comp = {'type': 'GATE', 'threshold': -30, 'range': -10}
        awbridge.apply_setup(m, {'inputs': {'1': {'dyn': gate}, '2': {'dyn': comp}}})
        self.assertEqual((m.dyn('in1')['threshold'], m.dyn('in2')['threshold']), (-45, -30))   # nothing wiped
        with self.assertRaisesRegex(AWError, 'stereo pair'):
            awbridge.apply_setup(m, {'inputs': {'1': {'dyn': gate}, '2': {'dyn': {'type': 'COMP'}}}})

    def test_moves_dropped_on_new_setup_then_forwarded(self):
        import awbridge, json
        fake, m = mixer()
        b = awbridge.Bridge(m.aw, verbose=False, log=lambda s: None)
        text = json.dumps(self.SPEC)
        b.on_start(); b.on_setup(text)
        self.assertEqual(b.mode, 'drop')
        b.on_cc(15, 46, 114); self.assertEqual(b.forwarded, 0)
        b.setup_at = -9; b.on_start(); b.on_setup(text)            # play again: same setup
        self.assertEqual((b.mode, b.bars), ('forward', 4))
        b.on_cc(15, 46, 114); b.on_cc(0, 104, 127); b.on_cc(0, 123, 0); b.on_cc(15, 120, 0)
        self.assertEqual((b.forwarded, b.refused), (2, 2))       # CC 123 on ch 1 and CC 120 on ch 16 refused

    def test_extra_scales(self):
        import awbridge
        aw = mixer()[1].aw
        self.assertEqual(awbridge.extra(aw, 46, 114)[1], 'fader in6 +0.0 dB')
        self.assertEqual(awbridge.extra(aw, 68, 54)[1], 'aux6 in8 -30.0 dB')
        self.assertEqual(awbridge.extra(aw, 20, 61)[1], 'fb1 48%')
        self.assertEqual(awbridge.extra(aw, 38, 24)[1], 'pan in8 -10')
        self.assertEqual(awbridge.extra(aw, 49, 10), (None, None))

    def test_position_relay_resends_position_before_continue(self):
        out = []; r = awlib.position_relay(out.append)
        r(b'\xfb')                                      # Continue before any position: passed on alone
        r(b'\xf2\x4f\x15'); r(b'\xfc')                  # locate, stop
        r(b'\xfb'); r(b'\xf8')
        self.assertEqual(out, [b'\xfb', b'\xf2\x4f\x15', b'\xfc', b'\xf2\x4f\x15', b'\xfb', b'\xf8'])
        out.clear(); r(b'\xfa'); r(b'\xfc'); r(b'\xfb')    # after a Start, Continue resumes from the top
        self.assertEqual(out, [b'\xfa', b'\xfc', b'\xf2\x00\x00', b'\xfb'])


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.fake, self.m = mixer(); self.t = awlib.Transport(self.m.aw)

    def test_waits_for_the_aw(self):
        self.assertEqual(self.t.locate(10.01), 10)                    # 1/30 s steps
        self.t.arm('9'); self.assertEqual(self.t.record(), 'recording'); self.assertTrue(self.t.is_running())
        self.t.stop(); self.assertFalse(self.t.is_running()); self.t.arm('none')
        self.assertEqual(self.fake.log, ['arm', 'record', 'stop', 'disarm'])

    def test_record_without_armed_tracks_is_an_error(self):
        with self.assertRaisesRegex(AWError, 'no track armed'): self.t.record()

    def test_punch_records_only_the_passage_and_always_disarms(self):
        r = self.t.punch(1, 1.1, '16', pre=0.1, post=0.05)
        self.assertEqual(self.fake.log, ['arm', 'play', 'in', 'out', 'stop', 'disarm']); self.assertTrue(r['recorded'])
        self.fake.log.clear(); self.t.punch(1, 1.1, '16', pre=0.1, post=0, play=True)
        self.assertNotIn('in', self.fake.log); self.assertNotIn('arm', self.fake.log)
        for bad in ((2, 1, '16'), (0, 1, ''), (0, 1, '17'), (0, 1, 'none')):
            self.fake.log.clear()
            with self.assertRaises(AWError): self.t.punch(*bad)
            self.assertEqual(self.fake.log, [])                        # refused before anything moved

    def test_auto_punch_sets_the_points(self):
        self.t.auto_punch(3, 5, '9')
        K = awlib.KEYS
        self.assertEqual(self.fake.keys[:4], [K['SET'] + (True,), K['IN'] + (True,), K['IN'] + (False,), K['SET'] + (False,)])
        self.assertEqual(self.fake.keys[5], K['OUT'] + (True,))
        self.assertEqual(sum(k == K['PUNCH'] + (True,) for k in self.fake.keys), 2)      # on, and off again
        self.assertEqual(self.fake.log, ['arm', 'record', 'disarm'])

    def test_stop_from_another_thread_ends_a_punch(self):
        import threading, time
        err = []
        self.t.pump = False; stop = threading.Event()                   # a reader thread, as in the bridge
        def read():
            while not stop.is_set(): self.m.aw.poll(0); time.sleep(.001)
        def punch():
            try: self.t.punch(1, 60, '16', pre=0.05)
            except AWError as e: err.append(str(e))
        threads = [threading.Thread(target=f) for f in (read, punch)]
        for x in threads: x.start()
        time.sleep(.6); t0 = time.time(); self.t.stop(); threads[1].join(3); took = time.time() - t0
        stop.set(); threads[0].join()
        self.assertEqual(err, ['cancelled by a stop']); self.assertLess(took, 2)
        self.assertEqual(self.fake.log[-2:], ['stop', 'disarm']); self.assertFalse(self.fake.running)


class ExternalFx(unittest.TestCase):
    def test_loop_and_back(self):
        fake, m = mixer(); fake.mem[1334 + 6] = 30; m.send('in7', 3, db=-6, on=True); m.route('in7', 'st', False)
        before_mem = list(fake.mem)
        before = m.ext_fx(3, returns=[7, 8], level=-3)
        self.assertEqual((m.omni_out(3), m.fader('aux3')['db']), ('AUX3', 0.0))
        self.assertEqual((m.input_source(7), m.input_source(8), m.pan('in7'), m.pan('in8')), ('AD7', 'AD8', -16, 16))
        self.assertFalse(m.send('in7', 3)['on'])                       # no loop
        self.assertTrue(m.route('in7', 'st')); self.assertAlmostEqual(m.fader('in7')['db'], -3, delta=.3)
        m.ext_fx_off(json.loads(json.dumps(before)))
        self.assertEqual(fake.mem, before_mem)
        for bad in (dict(aux=5), dict(aux=1, omni=5), dict(aux=1, returns=[9]), dict(aux=1, returns=[1, 1])):
            with self.assertRaises(AWError): m.ext_fx(**bad)

    def test_in_a_score_setup(self):
        import awbridge
        spec = {'inputs': {'1': {'src': 'SLOT1', 'pan': 0, 'sends': {'3': {'post': True}}}},
                'cmds': [['/aw/fader', 'in7', -138]] * 5 + [['/aw/extfx', 3, {'returns': [7, 8], 'level': -3}]]}
        fake, m = mixer()
        for _ in range(2):                                            # a second play of the same score
            awbridge.apply_setup(m, spec, log=lambda s: None)
            self.assertEqual((m.input_source(7), m.omni_out(3)), ('AD7', 'AUX3')); self.assertAlmostEqual(m.fader('in7')['db'], -3, delta=.3)

    def test_lanes_for_aux_1_to_4(self):
        import awbridge
        aw = mixer()[1].aw
        for cc, want in ((1, 'aux1 mon1 +0.0 dB'), (64, 'aux4 mon16 +0.0 dB'), (65, 'aux1 in1 +0.0 dB'), (96, 'aux4 in8 +0.0 dB'), (99, 'aux3 master +0.0 dB')):
            self.assertEqual(awbridge.extra_aux(aw, cc, 114)[1], want)
        self.assertEqual(awbridge.extra_aux(aw, 120, 0), (None, None))   # Rustel's all-sound-off at stop
        fake, m = mixer(); b = awbridge.Bridge(m.aw, verbose=False, log=lambda s: None); b.mode, b.started = 'forward', True
        b.on_cc(13, 34, 74); self.assertAlmostEqual(m.send('mon2', 3)['db'], -20, delta=1)


class CommandTests(unittest.TestCase):
    def bridge(self):
        import awbridge, awpanel
        fake, m = mixer(); self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        b = awbridge.Bridge(m.aw, verbose=False, log=lambda s: None, journal=awpanel.Journal(self.tmp.name + '/u'))
        with b.port_lock: b.load_state()
        b.panel.names = {'in3': 'clap'}
        return fake, m, b

    def test_bridge_follows_writes_without_rereading(self):
        fake, m, b = self.bridge(); reads = []
        real = m.aw._read_chunk; m.aw._read_chunk = lambda a, n: (reads.append(n), real(a, n))[1]
        self.assertAlmostEqual(b.do([['/aw/fader', 'clap', -10]])[0], -10, delta=.5)       # a part name
        self.assertLess(sum(reads), 10); self.assertEqual(b.state, fake.mem)
        b.do([['/aw/fx/load', 1, 'Stereo Delay']]); self.assertEqual(b.state, fake.mem)       # a recall: reread
        reads.clear(); st = b.do([['/aw/status']])[0]
        self.assertEqual(reads, []); self.assertEqual(st['fx'][0]['type'], 'Stereo Delay')     # from the copy
        self.assertEqual(st['inputs']['in3']['db'], m.fader('in3')['db'])

    def test_transport_through_the_bridge(self):
        fake, m, b = self.bridge()
        self.assertEqual(b.do([['/aw/locate', 5], ['/aw/arm', '1-8'], ['/aw/record'], ['/aw/stop'], ['/aw/arm', 'none']])[0], 5)
        self.assertEqual(fake.log, ['arm', 'record', 'stop', 'disarm'])
        with self.assertRaisesRegex(AWError, 'unknown command'): b.do([['/aw/fader', 'in1', 0], ['/aw/nope']])
        self.assertEqual(m.fader('in1')['raw'], 101)

    def test_do_over_osc(self):
        fake, m, b = self.bridge(); got = []
        b.on_do(json.dumps([['/aw/pan', 'in1', 5]]), lambda p, *a: got.append((p,) + a))
        b.on_do(json.dumps([['/aw/pan', 'in1', 99]]), lambda p, *a: got.append((p,) + a))
        self.assertEqual(got[:2], [('/aw/doing',), ('/aw/done', '{"ok": [5]}')])
        self.assertIn('error', json.loads(got[3][1]))

    def test_batch_still_checks_skipped_values(self):
        fake, m = mixer()
        m.aw.begin_batch(); fake.mem[33] = 7                            # changed behind our back
        m.aw.write(33, [101])                                           # looks unchanged: not sent
        with self.assertRaises(AWError): m.aw.end_batch()


class McpTests(unittest.TestCase):
    def setUp(self):
        import awcmd, awmcp
        from unittest import mock
        self.fake, self.m = mixer(); self.mcp = awmcp; t = awlib.Transport(self.m.aw); m = self.m
        class S:
            via = 'direct'
            def do(self, cmds, timeout=60): return [awcmd.run(m, t, c) for c in cmds]
            def __enter__(self): return self
            def __exit__(self, *_): pass
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        for p in (mock.patch.object(awcmd, 'Session', S), mock.patch.object(awmcp, 'STATE', tmp.name)):
            p.start(); self.addCleanup(p.stop)

    def call(self, name, **a):
        r = self.mcp.handle({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': name, 'arguments': a}})['result']
        return r.get('isError', False), r['content'][0]['text']

    def test_protocol(self):
        h = self.mcp.handle
        self.assertEqual(h({'id': 1, 'method': 'initialize', 'params': {'protocolVersion': 'x'}})['result']['protocolVersion'], 'x')
        self.assertIsNone(h({'method': 'notifications/initialized'}))
        for t in h({'id': 2, 'method': 'tools/list'})['result']['tools']:
            self.assertLessEqual(set(t['inputSchema']['required']), set(t['inputSchema']['properties']))
        self.assertIn('error', h({'id': 3, 'method': 'tools/call', 'params': {'name': 'nope'}}))
        self.assertIn('error', h({'id': 4, 'method': 'resources/list'}))

    def test_tools(self):
        bad, r = self.call('aw_channel', channel='mon3', db=-6, sends={'3': -10}, eq={'low': {'type': 'HPF', 'f': 80, 'filt': True}})
        self.assertFalse(bad, r); self.assertAlmostEqual(self.m.send('mon3', 3)['db'], -10, delta=.5); self.assertTrue(self.m.eq_on('mon3'))
        self.assertAlmostEqual(json.loads(self.call('aw_status', section='tracks')[1])['tracks']['mon3']['db'], -6, delta=.5)
        self.assertEqual(json.loads(self.call('aw_fx', fx=1, load='Stereo Delay', mix=80)[1])['mix'], 80)
        self.assertFalse(self.call('aw_transport', action='record', tracks='16', seconds=3)[0])
        self.assertFalse(self.call('aw_transport', action='stop')[0]); self.assertFalse(self.fake.armed)
        self.assertTrue(self.call('aw_transport', action='record')[0])        # no tracks named
        self.assertTrue(self.call('aw_channel', channel='in1', volume=3)[0]); self.assertTrue(self.call('aw_channel', channel='in99', db=0)[0])

    def test_save_presses_enter_only_on_the_song_list(self):
        from unittest import mock
        with mock.patch.object(self.mcp.time, 'sleep'), mock.patch.object(self.mcp, 'photo', lambda: {'type': 'image', 'text': ''}):
            bad, r = self.call('aw_save_song', step='open')             # the simulated AW answers locate: not on the list
        self.assertTrue(bad); self.assertIn('did not open', r)
        self.assertNotIn(awlib.KEYS['ENTER'] + (True,), self.fake.keys)

    def test_ext_fx_and_back(self):
        mem = list(self.fake.mem)
        self.assertFalse(self.call('aw_ext_fx', aux=3, returns=[7])[0]); self.assertTrue(self.call('aw_ext_fx', aux=3)[0])
        self.assertFalse(self.call('aw_ext_fx', aux=3, off=True)[0]); self.assertEqual(self.fake.mem, mem)
        self.assertTrue(self.call('aw_ext_fx', aux=3, off=True)[0])


if __name__ == '__main__':
    unittest.main()

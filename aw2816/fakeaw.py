"""A small simulated AW2816 for offline tests: answers the same MIDI the real one does.

Behaviour copied from hardware measurements (AUTOMATION.md): value requests answered with
nibble data, byte writes applied, 1-byte writes into a 2-byte effect parameter ignored,
out-of-range fader writes refused, effect library recall, setup memory bulk dump.
"""
import awlib

FX_PAIRS = [(1138, 1172), (1202, 1236)]


class FakeAW:
    def __init__(self, channel=1):
        self.ch = channel - 1
        self.mem = [0] * awlib.EDIT_SIZE
        self.mem[33:41] = [101] * 8          # input faders at 0 dB
        self.mem[263] = 0xFF                 # inputs ON
        self.mem[356:364] = [16] * 8         # pans centred
        self.mem[1334:1342] = list(range(16, 24))
        self.mem[1366:1374] = list(range(8))
        self.recall_effect(1, 0); self.recall_effect(2, awlib.HQ_PITCH)
        self.setup = [0] * awlib.SETUP_SIZE
        self.setup[240:246] = list(b'AW2816')
        self.out = []          # messages waiting to be read by the host
        self.mmc = []          # MMC messages received
        self.running = self.armed = False
        self.log = []          # what the transport did
        self.on_realtime = None
        self.keys = []         # (key, bit, down)
        self.functions = []
        self.input_pairs = []  # e.g. [(1, 2)]: a dynamics library recall on one input of a pair loads both (seen 2026-12-21)
        self.program_changes = []
        self.writes = 0

    def recall_effect(self, fx, t):
        base = 1122 + 64 * (fx - 1)
        name = awlib.EFFECT_TYPES[t][0].encode()[:16].ljust(16)
        self.mem[base:base + 16] = list(name)
        self.mem[base + 16:base + 50] = [0] * 34
        self.mem[base + 56] = 100
        self.mem[base + 57] = t

    def transport(self, code, m):
        """What the AW reports on its clock (measured 2026-12-23): locate -> position; play, record -> Continue; stop ->
        Stop, position. An arm message is ignored until the position after a stop or locate was sent."""
        pos = bytes([0xF2, 0x10, 0])
        if code == 0x44:
            if not self.running and not getattr(self, 'punch', False): self.out.append(pos)      # AUTO PUNCH on: refused
        elif code in (0x02, 0x03) or (code == 0x06 and not self.running and self.armed):
            if not self.running:
                self.running = True; self.out.append(b'\xfb'); self.log.append('record' if code == 6 else 'play')
                if getattr(self, 'punch', False): self.running = False; self.out += [b'\xfc', pos]     # auto punch ends itself
        elif code == 0x06 and self.running: self.log.append('in')
        elif code == 0x07: self.log.append('out')
        elif code == 0x01 and self.running: self.running = False; self.out += [b'\xfc', pos]; self.log.append('stop')
        elif code == 0x40: self.armed = bytes(m[8:11]) != b'\0\0\0'; self.log.append('arm' if self.armed else 'disarm')

    # --- port interface
    def fileno(self):
        return -1

    def recv(self, timeout):
        import awlib
        out, self.out = self.out, []
        if self.running: out = out + [b'\xf8']
        return awlib.take_clock(out, self.on_realtime)

    def send(self, data):
        m = list(data)
        if m[:4] == [0xF0, 0x7F, 0x7F, 0x06]:
            self.mmc.append(bytes(m)); self.transport(m[4], m); return
        if m and 0xC0 <= m[0] <= 0xCF:
            self.program_changes.append(m[1]); return
        if m[:5] == [0xF0, 0x43, 0x30 | self.ch, 0x3E, 0x07] and m[5] == 0x00:
            a, n = m[6] << 7 | m[7], m[8]
            body = []
            for v in self.mem[a:a + n]: body += [v >> 4, v & 15]
            self.out.append(bytes([0xF0, 0x43, 0x10 | self.ch, 0x3E, 0x07, 0x00, m[6], m[7]] + body + [0xF7]))
        elif m[:5] == [0xF0, 0x43, 0x10 | self.ch, 0x3E, 0x07]:
            t = m[5]
            if t == 0x00:
                a = m[6] << 7 | m[7]
                vals = [m[8 + 2 * i] << 4 | m[9 + 2 * i] for i in range((len(m) - 9) // 2)]
                self._write(a, vals)
            elif t == 0x43:
                self.keys.append((m[7], m[8] & 7, bool(m[8] & 8)))
                if awlib.KEYS['REC'] == (m[7], m[8] & 7): self.rec_held = bool(m[8] & 8)
                if m[8] & 8 and awlib.KEYS['PLAY'] == (m[7], m[8] & 7) and getattr(self, 'rec_held', False): self.transport(6, m)
                if m[8] & 8 and awlib.KEYS['PUNCH'] == (m[7], m[8] & 7):
                    self.punch = not getattr(self, 'punch', False)
                    if self.punch: self.out.append(bytes([0xF2, 0, 0]))      # jumps to the pre-roll point
            elif t == 0x02:
                fn, num, ch = m[6], m[7], m[8]
                self.functions.append((fn, num, ch))
                if fn == 3 and ch in (24, 25) and num < len(awlib.EFFECT_TYPES):
                    if not (num == awlib.HQ_PITCH and ch == 24):
                        self.recall_effect(ch - 23, num)
                if fn == 2 and ch < 8:                    # dynamics library: sets the type (and parameters) of input ch+1
                    kinds = {v - 1: k for k, v in awlib.DYN_TYPE_PRESET.items()}
                    if num in kinds:
                        both = [p for p in self.input_pairs if ch + 1 in p]
                        for k in (both[0] if both else (ch + 1,)):
                            self.mem[922 + 8 * (k - 1) + 1:922 + 8 * k] = [kinds[num], 0xF0 - num, 0, 0, 0, 0, 0]
        elif m[:4] == [0xF0, 0x43, 0x20 | self.ch, 0x7E] and bytes(m[12:14]) == b'S ':
            body = []
            for v in self.setup: body += [v >> 4, v & 15]
            head = [0x4C, 0x4D, 0x20, 0x20, 0x38, 0x43, 0x33, 0x36, 0x53, 0x20]
            cs = (-sum(head + body)) & 0x7F
            self.out.append(bytes([0xF0, 0x43, self.ch, 0x7E, 0x04, 0x0A] + head + body + [cs, 0xF7]))

    def _write(self, a, vals):
        if len(vals) == 1 and any(lo <= a < hi for lo, hi in FX_PAIRS):
            return                                    # half of a 2-byte effect parameter: ignored
        for i, v in enumerate(vals):
            addr = a + i
            if 33 <= addr < 230 and v > 127:          # faders, masters, sends: 0-127
                continue
            if 356 <= addr < 364 and v > 32:          # pans
                continue
            if addr in (1179, 1243) or (922 <= addr < 986 and (addr - 922) % 8 == 1):   # effect / dynamics type: library recall only
                continue
            self.mem[addr] = v
        self.writes += 1

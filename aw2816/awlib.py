"""Control library for the Yamaha AW2816 over MIDI (Parameter Change, key remote, function calls).

Everything here comes from ../live-processor/aw2816/address-map.json, which was measured on the
real mixer (see ../live-processor/aw2816/AUTOMATION.md). Standard library only.

Layers:
  RawMidi      ALSA rawmidi device ($AW_MIDI, or the MidiLink found by name), non-blocking, SysEx framing
  AW           memory read/write, bits, key presses, function calls, snapshot/restore
  Transport    the recorder: locate, play, record, arm, punch in/out, take undo; waits for the AW's own confirmation
  Mixer        named controls: faders in dB, ON, pan, sends, routing, EQ, patching, effects, scenes, external effects
"""
import json, os, select, threading, time
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
MAP_PATH = os.path.join(HERE, '..', 'live-processor', 'aw2816', 'address-map.json')
EDIT_SIZE = 1430          # edit buffer 0x0000-0x0595
PAIRS = 1304              # input pairs: bit k = inputs 2k+1 and 2k+2 (seen in the panel log, 2026-12-21)
TRACK_PAIRS = 1306        # monitor (track) pairs 1-8: bit k = mon 2k+1 and 2k+2 (Pair page, unpaired by hand and
                          # diffed, 2026-12-22); 9-16 are likely 1307 (they were unpaired already: unconfirmed)
SETUP_SIZE = 256

# ---------------------------------------------------------------- tables
with open(MAP_PATH) as _f:
    MAP = json.load(_f)
FADER_DB = MAP['fader_db']['values']                 # index 0 = -inf (None)
FREQ_HZ = MAP['effect_tables']['freq_hz']
EQ_Q = MAP['effect_tables']['eq_q']
REV_TIME_S = MAP['effect_tables']['rev_time_s']
GATE_HOLD_MS = MAP['effect_tables']['gate_hold_ms_48k']
GATE_DECAY_MS = MAP['effect_tables']['gate_decay_ms_48k']

# Panel key table (Owner's Manual p. 413, typos fixed: key7 bit4 SEL3, key6 bit5 MARK>)
KEY_TABLE = [
    ['SONG', 'PATCH', 'AUX3', 'MON9-16', 'CTRL', 'SEL7', 'ON3', 'ONRTN1'],
    ['CUE', 'REC6', 'REC13', 'AUTOMIX', 'REDO', 'NUM', 'SET', 'END'],
    ['FILE', 'VIEW', 'AUX4', 'SHIFT', 'SEL1', 'SEL8', 'ON4', 'ONRTN2'],
    ['METER', 'REC7', 'REC14', 'SCENE', 'JOGON', 'MARK<', 'REPEAT', 'CANCEL'],
    ['CD', 'PAN', 'AUX5', 'F1', 'SEL2', 'SELST', 'ON5', 'SOLO'],
    ['REC1', 'REC8', 'REC15', 'STORE', 'UP', 'MARK>', 'A', 'REW'],
    ['QUICK', 'EQ', 'AUX6', 'F2', 'SEL3', 'SELRTN1', 'ON6', 'REMOTE'],
    ['REC2', 'REC9', 'REC16', 'SCENE-', 'DOWN', 'MARK', 'B', 'FF'],
    ['SETUP', 'DYN', 'HOME', 'F3', 'SEL4', 'SELRTN2', 'ON7', 'SAFE'],
    ['REC3', 'REC10', 'RECST', 'SCENE+', 'LEFT', 'PUNCH', 'ROLL', 'STOP'],
    ['UTILITY', 'AUX1', 'INPUT', 'F4', 'SEL5', 'ON1', 'ON8', None],
    ['REC4', 'REC11', 'TRACK', 'RECALL', 'RIGHT', 'IN', 'TOP', 'PLAY'],
    ['MIDI', 'AUX2', 'MONI1-8', 'F5', 'SEL6', 'ON2', 'ONST', 'FOOTSW'],
    ['REC5', 'REC12', 'EDIT', 'UNDO', 'ENTER', 'OUT', 'RTZ', 'REC'],
]
KEYS = {n: (k, b) for k, row in enumerate(KEY_TABLE) for b, n in enumerate(row) if n}

# Output-source codes (slot outs, OMNI outs, recorder inputs, effect inputs)
OUTPUT_CODES = {}
for _i in range(16): OUTPUT_CODES['RDR%d' % (_i + 1)] = _i
OUTPUT_CODES.update({'AUX5': 34, 'AUX6': 35, 'EFF1': 36, 'EFF2': 38, 'STL': 42, 'STR': 43, 'ST': 42,
                     'I-STL': 44, 'I-STR': 45, 'I-R1L': 76, 'I-R1R': 77, 'I-R2L': 78, 'I-R2R': 79})
for _i in range(8):
    OUTPUT_CODES['BUS%d' % (_i + 1)] = 46 + _i
    OUTPUT_CODES['DIR%d' % (_i + 1)] = 54 + _i
    OUTPUT_CODES['I-I%d' % (_i + 1)] = 68 + _i
for _i in range(4): OUTPUT_CODES['AUX%d' % (_i + 1)] = 62 + _i
for _i in range(16): OUTPUT_CODES['I-M%d' % (_i + 1)] = 80 + _i
CODE_NAMES = {}
for _n, _c in OUTPUT_CODES.items():
    if _n != 'ST': CODE_NAMES.setdefault(_c, _n)
INPUT_SOURCES = {**{'AD%d' % (i + 1): 16 + i for i in range(8)}, **{'SLOT%d' % (i + 1): 24 + i for i in range(8)}}


class AWError(Exception):
    pass


# ---------------------------------------------------------------- channels
def channel(name):
    """'in3' -> ('in', 3, index in the 26-channel order). Also mon1-16, rtn1-2, st (index 26)."""
    n = str(name).lower().replace(' ', '')
    for kind, count, base in (('in', 8, 0), ('mon', 16, 8), ('rtn', 2, 24)):
        if n.startswith(kind) and n[len(kind):].isdigit():
            k = int(n[len(kind):])
            if 1 <= k <= count:
                return kind, k, base + k - 1
    if n in ('st', 'stereo'):
        return 'st', 1, 26
    raise AWError('unknown channel %r (use in1-8, mon1-16, rtn1-2, st)' % name)


def db_to_fader(db):
    """Nearest raw fader value for a dB figure ('-inf' or None -> 0)."""
    if db is None or (isinstance(db, str) and db.lower() in ('-inf', 'off')) or float(db) < -80:
        return 0
    db = float(db)
    return min(range(1, 128), key=lambda i: (abs(FADER_DB[i] - db), i))


def fader_to_db(raw):
    return None if raw == 0 else FADER_DB[raw]


# Master faders (stereo out, AUX 1-6, bus 1-8) follow another curve than the channel faders: top = 0 dB, raw 101
# = -10.4 dB. Measured 2026-12-21 with a steady tone, as real gain (stereo out every 3rd step from raw 19, AUX 1 at
# 4 points within 0.6 dB; bus 1 master measured with a tone: within 0.1 dB from raw 127 to 26, 2026-12-21). Between points: linear; below raw 19: the channel curve's shape.
MASTER_DB = [None, -90.7, -87.7, -85.7, -82.7, -80.7, -78.7, -75.7, -73.7, -70.7, -68.7, -65.7, -63.7, -60.7, -58.7, -57.7, -56.7, -55.7, -54.7, -53.7, -52.7, -51.7, -50.7, -49.9, -49.1, -48.3, -47.6, -46.9, -46.2, -45.5, -44.9, -44.2, -43.5, -42.7, -42.0, -41.3, -40.6, -39.9, -39.3, -38.6, -38.0, -37.3, -36.7, -36.0, -35.3, -34.7, -34.0, -33.3, -32.7, -32.0, -31.3, -30.7, -30.0, -29.5, -29.0, -28.5, -28.0, -27.6, -27.1, -26.6, -26.2, -25.7, -25.2, -24.8, -24.3, -23.8, -23.3, -22.8, -22.3, -21.9, -21.4, -20.9, -20.5, -20.0, -19.7, -19.3, -19.0, -18.7, -18.3, -18.0, -17.7, -17.3, -17.0, -16.7, -16.3, -16.0, -15.7, -15.3, -15.0, -14.6, -14.2, -13.8, -13.4, -13.1, -12.7, -12.3, -11.9, -11.5, -11.1, -10.8, -10.4, -10.0, -9.7, -9.3, -9.0, -8.6, -8.3, -8.0, -7.6, -7.3, -7.0, -6.6, -6.3, -6.0, -5.6, -5.3, -4.9, -4.5, -4.1, -3.6, -3.2, -2.7, -2.2, -1.8, -1.3, -0.9, -0.4, 0.0]


def db_to_master(db):
    if db is None or (isinstance(db, str) and db.lower() in ('-inf', 'off')) or float(db) < -80: return 0
    return min(range(1, 128), key=lambda i: (abs(MASTER_DB[i] - float(db)), i))


def master_to_db(raw): return None if raw == 0 else MASTER_DB[raw]


# Channel EQ block (16 bytes at 484 + 16*i, inputs/monitors/returns, st = 26): bands low/lmid/hmid/high at +0/+4/+8/+12
# as Q, F, gain; +3 low type, +15 high type. Checked on the EQ Edit screen (camera, 2026-12-21).
EQ_LOW_TYPES = {'PEAK': 0, 'L.SHELF': 2, 'HPF': 5}       # read: 0-1 PEAK, 2-4 L.SHELF, 5 HPF
EQ_HIGH_TYPES = {'PEAK': 0, 'H.SHELF': 3, 'LPF': 4}      # read: 0-2 PEAK, 3 H.SHELF, 4-5 LPF


def eq_f_hz(raw): return round(1000 * 2 ** ((raw - 72) / 12), 1)


def eq_f_raw(hz):
    import math
    r = int(round(72 + 12 * math.log2(float(hz) / 1000)))
    if not 0 <= r <= 124: raise AWError('EQ frequency is 16 Hz - 20.1 kHz')
    return r


def eq_band_decode(blk, band):
    o = {'low': 0, 'lmid': 4, 'hmid': 8, 'high': 12}[band]
    q, f, g = blk[o:o + 3]
    if band == 'low': kind = 'PEAK' if blk[3] <= 1 else 'L.SHELF' if blk[3] <= 4 else 'HPF'
    elif band == 'high': kind = 'PEAK' if blk[15] <= 2 else 'H.SHELF' if blk[15] == 3 else 'LPF'
    else: kind = 'PEAK'
    out = {'type': kind, 'f': eq_f_hz(f)}
    if kind in ('HPF', 'LPF'): out['on'] = g != 0xFF
    else:
        out['gain_db'] = (g - 256 if g > 127 else g) / 2
        if kind == 'PEAK': out['q'] = EQ_Q[q] if q < len(EQ_Q) else q
    return out


def _nearest(table, value):
    return min(range(len(table)), key=lambda i: abs(table[i] - float(value)))


# ---------------------------------------------------------------- effect types
_EQ3 = ['LSH F', 'LSH G', 'EQ F', 'EQ G', 'EQ Q', 'HSH F', 'HSH G']
_REV = ['REV TIME', 'INI.DLY', 'HI.RATIO', 'LO.RATIO', 'DIFF.', 'DENSITY', 'E/R DLY', 'E/R BAL.', 'HPF', 'LPF',
        'GATE LVL', 'ATTACK', 'HOLD', 'DECAY']
_ER = ['TYPE', 'ROOMSIZE', 'LIVENESS', 'INI.DLY', 'DIFF.', 'DENSITY', 'ER NUM.', 'FB.GAIN', 'HI.RATIO', 'HPF', 'LPF']
_RV5 = ['REV TIME', 'INI.DLY', 'HI.RATIO', 'DIFF.', 'DENSITY', 'HPF', 'LPF']
_DER = ['DELAY L', 'DELAY R', 'FB.DLY', 'FB.GAIN', 'HI.RATIO', 'TYPE', 'ROOMSIZE', 'LIVENESS', 'INI.DLY', 'DIFF.',
        'DENSITY', 'ER NUM.', 'HPF', 'LPF']
_DRV = ['DELAY L', 'DELAY R', 'FB.DLY', 'FB.GAIN', 'DELAY HI', 'REV TIME', 'INI.DLY', 'REV HI', 'DIFF.', 'DENSITY',
        'HPF', 'LPF']
# type number = factory program number - 1. Slot lists exclude MIX BAL (its own byte).
# 'NAME:2' = a 32-bit value over two slots (high word first): delays up to 2730 ms, ring-mod OSC FREQ.
EFFECT_TYPES = [
    ('Reverb Hall', _REV), ('Reverb Room', _REV), ('Reverb Stage', _REV), ('Reverb Plate', _REV),
    ('Early Ref.', _ER), ('Gate Reverb', _ER), ('Reverse Gate', _ER),
    ('Mono Delay', ['DELAY:2', 'FB.GAIN', 'HI.RATIO', 'HPF', 'LPF']),
    ('Stereo Delay', ['DELAY L', 'FB.G L', 'DELAY R', 'FB.G R', 'HI.RATIO', 'HPF', 'LPF']),
    ('Mod.Delay', ['DELAY:2', 'FB.GAIN', 'HI.RATIO', 'FREQ.', 'DEPTH', 'WAVE', 'HPF', 'LPF']),
    ('Delay LCR', ['DELAY L:2', 'DELAY C:2', 'DELAY R:2', 'LEVEL L', 'LEVEL C', 'LEVEL R', 'FB.DLY:2', 'FB.GAIN',
                   'HI.RATIO', 'HPF', 'LPF']),
    ('Echo', ['DELAY L', 'FB.DLY L', 'FB.G L', 'DELAY R', 'FB.DLY R', 'FB.G R', 'L->R FBG', 'R->L FBG',
              'HI.RATIO', 'HPF', 'LPF']),
    ('Chorus', ['FREQ.', 'PM DEP.', 'AM DEP.', 'MOD.DLY', 'WAVE'] + _EQ3),
    ('Flange', ['FREQ.', 'DEPTH', 'MOD.DLY', 'FB.GAIN', 'WAVE'] + _EQ3),
    ('Symphonic', ['FREQ.', 'DEPTH', 'MOD.DLY', 'WAVE'] + _EQ3),
    ('Phaser', ['FREQ.', 'DEPTH', 'FB.GAIN', 'OFFSET', 'STAGE', 'LSH F', 'LSH G', 'HSH F', 'HSH G']),
    ('Auto Pan', ['FREQ.', 'DEPTH', 'DIR.', 'WAVE'] + _EQ3),
    ('Tremolo', ['FREQ.', 'DEPTH', 'WAVE'] + _EQ3),
    ('HQ.Pitch', ['PITCH', 'FINE', 'DELAY', 'FB.GAIN', 'MODE']),
    ('Dual Pitch', ['PITCH 1', 'FINE 1', 'PAN 1', 'DELAY 1', 'FB.G 1', 'LEVEL 1', 'PITCH 2', 'FINE 2', 'PAN 2',
                    'DELAY 2', 'FB.G 2', 'LEVEL 2', 'MODE']),
    ('Rotary', ['ROTATE', 'SPEED', 'DRIVE', 'ACCEL', 'LOW', 'HIGH', 'SLOW', 'FAST']),
    ('Ring Mod.', ['SOURCE', 'OSC FREQ:2', 'FM FREQ', 'FM DEPTH']),
    ('Mod.Filter', ['FREQ.', 'DEPTH', 'TYPE', 'OFFSET', 'RESO.', 'PHASE', 'LEVEL']),
    ('Distortion', ['DST TYPE', 'DRIVE', 'MASTER', 'TONE', 'N.GATE']),
    ('Amp Simulate', ['AMP TYPE', 'DST TYPE', 'N.GATE', 'DRIVE', 'MASTER', 'CAB DEP', 'BASS', 'MIDDLE', 'TREBLE',
                      'EQ F', 'EQ G', 'EQ Q']),
    ('Dyna.Filter', ['SOURCE', 'SENSE', 'TYPE', 'OFFSET', 'RESO.', 'DIR.', 'DECAY', 'LEVEL']),
    ('Dyna.Flange', ['SOURCE', 'SENSE', 'FB.GAIN', 'OFFSET', 'DIR.', 'DECAY'] + _EQ3),
    ('Dyna.Phaser', ['SOURCE', 'SENSE', 'FB.GAIN', 'OFFSET', 'STAGE', 'DIR.', 'DECAY', 'LSH F', 'LSH G', 'HSH F',
                     'HSH G']),
    ('Rev+Chorus', _RV5 + ['FREQ.', 'PM DEP.', 'AM DEP.', 'MOD.DLY', 'WAVE', 'REV/CHO']),
    ('Rev->Chorus', _RV5 + ['FREQ.', 'PM DEP.', 'AM DEP.', 'MOD.DLY', 'WAVE', 'REV.BAL']),
    ('Rev+Flange', _RV5 + ['FREQ.', 'DEPTH', 'MOD.DLY', 'FB.GAIN', 'WAVE', 'REV/FLG']),
    ('Rev->Flange', _RV5 + ['FREQ.', 'DEPTH', 'MOD.DLY', 'FB.GAIN', 'WAVE', 'REV.BAL']),
    ('Rev+Sympho.', _RV5 + ['FREQ.', 'DEPTH', 'MOD.DLY', 'WAVE', 'REV/SYM']),
    ('Rev->Sympho.', _RV5 + ['FREQ.', 'DEPTH', 'MOD.DLY', 'WAVE', 'REV.BAL']),
    ('Rev->Pan', _RV5 + ['FREQ.', 'DEPTH', 'DIR.', 'WAVE', 'REV.BAL']),
    ('Delay+ER.', _DER + ['DLY/ER']),
    ('Delay->ER.', _DER + ['DLY.BAL']),
    ('Delay+Rev', _DRV + ['DLY/REV']),
    ('Delay->Rev', _DRV + ['DLY.BAL']),
    ('Dist->Delay', ['DST TYPE', 'DRIVE', 'MASTER', 'TONE', 'N.GATE', 'DELAY:2', 'FB.GAIN', 'HI.RATIO',
                     'FREQ.', 'DEPTH', 'DLY BAL']),
    ('Multi Filter', ['TYPE 1', 'TYPE 2', 'TYPE 3', 'FREQ. 1', 'FREQ. 2', 'FREQ. 3', 'LEVEL 1', 'LEVEL 2',
                      'LEVEL 3', 'RESO. 1', 'RESO. 2', 'RESO. 3']),
]
# Channel dynamics block, 8 bytes at 922 + 8*i (inputs 1-8, i = n-1). Checked on the Dyn. Edit screen (camera,
# 2026-12-21) against presets 1, 2, 3, 13, 34, 35, 36 and written key-in/link values.
DYN_TYPES = {0: 'COMP', 1: 'GATE', 2: 'DUCKING', 3: 'EXPAND', 4: 'COMPANDER H', 5: 'COMPANDER S'}   # all seen on screen
DYN_KEYIN = ['SELF POST', 'SELF PRE', 'AUX1', 'AUX2', 'LEFT POST', 'LEFT PRE']                       # byte +0 >> 4
DYN_LINK = {0: 'OFF', 4: 'BOTH', 5: 'L', 6: 'R'}                                                      # byte +0 & 15; all seen on screen
# a factory dynamics preset of each type (for restore): 1 A.Dr.BD CMP, 3 GAT, 35 DUK, 2 EXP, 4 CPH, 8 CPS
DYN_TYPE_PRESET = {0: 1, 1: 3, 2: 35, 3: 2, 4: 4, 5: 8}
DYN_RATIOS = [1.0, 1.1, 1.3, 1.5, 1.7, 2.0, 2.5, 3.0, 3.5, 4.0, 5.0, 6.0, 8.0, 10, 20, 'inf']

HQ_PITCH = 18          # effect 2 only
# Every type's layout and decoded factory values were compared with the AW2816 screen (camera, 2026-12-21).
# Open point: Chorus shows AM DEP. before PM DEP. on screen, Rev+Chorus the reverse; equal factory values.
VERIFIED_TYPES = {n for n, _ in EFFECT_TYPES}


def layout(type_no):
    """[(name, first slot, width in slots)] for an effect type."""
    out, slot = [], 0
    for entry in EFFECT_TYPES[type_no][1]:
        name, _, w = entry.partition(':')
        w = int(w or 1)
        out.append((name, slot, w)); slot += w
    return out


def _norm(s):
    return ''.join(c for c in s.upper() if c.isalnum() or c in '+>')


def effect_type(name_or_number):
    """Type number from a name ('reverb hall', 'Delay+Rev') or factory program number (int, 1-41)."""
    if isinstance(name_or_number, int) or str(name_or_number).isdigit():
        n = int(name_or_number) - 1
        if 0 <= n < len(EFFECT_TYPES): return n
        raise AWError('factory effect programs are 1-41')
    want = _norm(name_or_number)
    for i, (n, _) in enumerate(EFFECT_TYPES):
        if _norm(n) == want: return i
    raise AWError('unknown effect type %r' % name_or_number)


# Unit conversion for effect parameters: (to_user(raw) -> value, to_raw(value) -> raw).
_ENUMS = {
    'WAVE': ['Sine', 'Tri', 'Square'], 'DST TYPE': ['DST1', 'DST2', 'OVD1', 'OVD2', 'CRUNCH'],
    'ROTATE': ['STOP', 'START'], 'SPEED': ['SLOW', 'FAST'],
    'AMP TYPE': ['STK-M1', 'STK-M2', 'THRASH', 'MIDBST', 'CMB-PG', 'CMB-VR', 'CMB-DX', 'CMB-TW', 'MINI', 'FLAT'],
}
_FILTER_TYPES = ['LPF', 'HPF', 'BPF']


def _enum(e):
    return (lambda r: e[r] if r < len(e) else r), (lambda v: [x.upper() for x in e].index(str(v).upper()) if str(v).upper() in [x.upper() for x in e] else int(v))


def _lin(scale, offset=0.0):
    return (lambda r: round((r + offset) * scale, 4)), (lambda v: int(round(float(v) / scale - offset)))


def _table(t, base=0, thru_low=False, thru_high=None):
    def to_user(r):
        if thru_low and r == 0: return 'Thru'
        if thru_high is not None and r == thru_high: return 'Thru'
        i = r + base - (1 if thru_low else 0)
        return t[i] if 0 <= i < len(t) else r          # out of table: the slot layout is wrong, show raw

    def to_raw(v):
        if str(v).lower() == 'thru':
            if thru_low: return 0
            if thru_high is not None: return thru_high
            raise AWError('no Thru setting')
        return _nearest(t, v) - base + (1 if thru_low else 0)
    return to_user, to_raw


def param_codec(type_no, pname):
    """(to_user, to_raw) for one parameter; raw passthrough when the scaling is not known."""
    p = pname.upper().partition(':')[0]
    tname = EFFECT_TYPES[type_no][0]
    if p in _ENUMS: return _enum(_ENUMS[p])
    if p == 'TYPE' or p.startswith('TYPE '):
        if tname in ('Gate Reverb', 'Reverse Gate'): return _enum(['Type-A', 'Type-B'])
        if tname in ('Mod.Filter', 'Dyna.Filter', 'Multi Filter'): return _enum(_FILTER_TYPES)
        return _enum(['S-Hall', 'L-Hall', 'Random', 'Reverse', 'Plate', 'Spring'])
    if p == 'SOURCE': return _enum(['OSC', 'SELF'] if tname == 'Ring Mod.' else ['INPUT', 'MIDI'])
    if p == 'DIR.':
        if tname.startswith('Dyna'): return _enum(['UP', 'DOWN'])
        return _enum(['L<->R', 'L->R', 'L<-R', 'Turn L', 'Turn R'])
    if p == 'LSH F': return _table(FREQ_HZ)
    if p == 'EQ F': return _table(FREQ_HZ, 27)
    if p == 'HSH F': return _table(FREQ_HZ, 15)
    if p.startswith('FREQ. ') and tname == 'Multi Filter': return _table(FREQ_HZ, 5)
    if p == 'HPF': return _table(FREQ_HZ, 0, thru_low=True)
    if p == 'LPF': return _table(FREQ_HZ, 15, thru_high=101)
    if p == 'EQ Q': return _table(EQ_Q)
    if p == 'REV TIME': return _table(REV_TIME_S)
    if p == 'HOLD': return _table(GATE_HOLD_MS)
    if p == 'DECAY': return _table(GATE_DECAY_MS)
    if p in ('LSH G', 'EQ G', 'HSH G'): return _lin(0.5, -24)
    if p.startswith('FB.G') or p.endswith('FBG'): return _lin(1, -99)
    if p in ('HI.RATIO', 'LO.RATIO', 'DELAY HI', 'REV HI'): return _lin(0.1, 1)
    if p in ('FREQ.', 'FM FREQ', 'SLOW', 'FAST'): return _lin(0.05, 1)
    if p == 'OSC FREQ': return _lin(0.1)
    if p.startswith('DELAY') or p.startswith('FB.DLY') or p in ('INI.DLY', 'MOD.DLY', 'E/R DLY'):
        return _lin(0.1)
    if p == 'GATE LVL':
        return (lambda r: 'OFF' if r == 0 else r - 61), (lambda v: 0 if str(v).upper() == 'OFF' else int(v) + 61)
    if p == 'PITCH' and tname == 'HQ.Pitch': return _lin(1, -12)
    if p.startswith('PITCH '): return _lin(1, -24)
    if p.startswith('PAN '): return _lin(1, -16)
    if p.startswith('LEVEL ') and tname in ('Delay LCR', 'Dual Pitch'): return _lin(1, -100)
    if p.startswith('FINE'): return _lin(1, -50)
    if p in ('MODE', 'ER NUM.'): return _lin(1, 1)
    if p == 'ROOMSIZE': return _lin(0.1, 1)
    if p == 'STAGE': return _lin(2, 1)
    if p == 'PHASE': return _lin(5.625)            # 0.00-354.38 deg in 64 steps (screen: raw 1/2/8/16 = 5.63/11.25/45/90)
    if p == 'TONE': return _lin(1, -10)
    return (lambda r: r), (lambda v: int(v))


# ---------------------------------------------------------------- MIDI framing
def frames(buf, keep_realtime=False):
    """Split raw MIDI bytes into messages; returns (messages, remaining bytes). Realtime bytes (clock, Start,
    Stop...) are dropped, or kept as one-byte messages in their place with keep_realtime."""
    out, i = [], 0
    while i < len(buf):
        b = buf[i]
        if b == 0xF0:
            j = buf.find(b'\xf7', i)
            if j < 0: break
            out.append(bytes(buf[i:j + 1])); i = j + 1
        elif b >= 0xF8:
            if keep_realtime: out.append(bytes([b]))
            i += 1
        elif b & 0x80:
            n = {0x80: 3, 0x90: 3, 0xA0: 3, 0xB0: 3, 0xC0: 2, 0xD0: 2, 0xE0: 3}.get(b & 0xF0)
            if n is None: n = {0xF1: 2, 0xF2: 3, 0xF3: 2}.get(b, 1)
            if i + n > len(buf): break
            out.append(bytes(buf[i:i + n])); i += n
        else:
            i += 1
    return out, bytes(buf[i:])


# The AW reports panel moves four ways (checked 2026-12-21 with key remote and the desk):
#  - byte-format Parameter Change  F0 43 1n 3E 07 00 aH aL (dH dL)... F7
#  - 7-bit Parameter Change        F0 43 1n 3E 07 10 aH aL v... F7, one value per address (monitor faders)
#  - bit-format Parameter Change   F0 43 1n 3E 07 40 aH aL d... F7, one d per changed bit: value * 8 + bit.
#    Paired channels send two (monitor ON1 -> bits 0 and 1).
#  - the factory CTL table's CC, for anything in it (input ON, faders, pans, masters, AUX 5 sends).
TX_CC_BYTE = {}
for _i in range(8):
    TX_CC_BYTE[1 + _i] = 33 + _i                 # input faders (value = byte)
    TX_CC_BYTE[33 + _i] = 66 + _i                # bus masters
    TX_CC_BYTE[102 + _i] = 74 + 6 * _i + 4       # input sends to AUX 5
TX_CC_BYTE.update({21: 57, 22: 58, 23: 59})      # return faders, stereo master
for _i in range(6): TX_CC_BYTE[24 + _i] = 60 + _i  # AUX masters
TX_CC_PAN = {64 + _i: 356 + _i for _i in range(8)}   # byte = round(cc * 32 / 127), 16 = centre
TX_CC_ON = {41 + _i: _i for _i in range(8)}          # input ON: bit at 263, cc >= 64 = ON


def decode_tx(msg, ch=0):
    """One message the AW sent -> [('byte', addr, value) | ('bit', addr, bit, 0/1) | ('remote', strip, kind, value)],
    or None if unknown. Remote: the REMOTE B layer sends on MIDI channels 9-16, one per strip; CC 7 is the fader
    (kind 'fader', 0-127), anything else is the strip's ON key (kind 'on'; each message is a press, programmed
    as CC 80 = 127, see awsurface.py; value is 1 for 127 or a note-on, 0 for a CC value below 64)."""
    if len(msg) == 3 and 0x88 <= msg[0] <= 0x9F or len(msg) == 3 and 0xB8 <= msg[0] <= 0xBF:
        if msg[0] & 0x0F >= 8:
            strip = (msg[0] & 0x0F) - 7
            if msg[0] & 0xF0 == 0xB0:
                return [('remote', strip, 'fader', msg[2])] if msg[1] == 7 else [('remote', strip, 'on', int(msg[2] >= 64))]
            if msg[0] & 0xF0 == 0x90 and msg[2] > 0: return [('remote', strip, 'on', 1)]
            return []                                   # note-off: nothing to do
    if len(msg) == 3 and msg[0] == 0xB0 | ch:
        n, v = msg[1], msg[2]
        if n in TX_CC_BYTE: return [('byte', TX_CC_BYTE[n], v)]
        if n in TX_CC_PAN: return [('byte', TX_CC_PAN[n], int(round(v * 32 / 127)))]
        if n in TX_CC_ON: return [('bit', 263, TX_CC_ON[n], int(v >= 64))]
        return None
    if len(msg) >= 10 and msg[:5] == bytes([0xF0, 0x43, 0x10 | ch, 0x3E, 0x07]) and msg[-1] == 0xF7:
        kind, a, d = msg[5], msg[6] << 7 | msg[7], msg[8:-1]
        if kind == 0x00 and len(d) % 2 == 0:
            return [('byte', a + i, d[2 * i] << 4 | d[2 * i + 1]) for i in range(len(d) // 2)]
        if kind == 0x10:                         # 7-bit: one value per address (monitor faders; a pair sends 2)
            return [('byte', a + i, x) for i, x in enumerate(d)]
        if kind == 0x40:
            return [('bit', a, x & 7, x >> 3 & 1) for x in d]
    return None


ON_BITS = {(263, b): 'in%d' % (b + 1) for b in range(8)}
ON_BITS.update({(265, b): 'mon%d' % (b + 1) for b in range(8)})
ON_BITS.update({(264, b): 'mon%d' % (b + 9) for b in range(8)})
ON_BITS.update({(267, 4): 'rtn1', (267, 5): 'rtn2', (267, 6): 'st'})


def find_port():
    """$AW_MIDI, or the MidiLink's port by its card name: its number changes when USB gear is replugged."""
    if os.environ.get('AW_MIDI'): return os.environ['AW_MIDI']
    card = os.path.realpath('/proc/asound/Mini')
    return '/dev/snd/midiC%sD0' % (card[len('/proc/asound/card'):] if card.startswith('/proc/asound/card') else 2)


class RawMidi:
    """ALSA rawmidi device opened read/write, non-blocking."""

    def __init__(self, dev=None):
        self.dev = dev or find_port()
        try:
            self.fd = os.open(self.dev, os.O_RDWR | os.O_NONBLOCK)
        except OSError as e:
            raise AWError('cannot open %s: %s (is another program using the port?)' % (self.dev, e)) from e
        self.rest = b''
        self.on_realtime = None              # callable(bytes): realtime and song position, passed on as read

    def fileno(self):
        return self.fd

    def send(self, data):
        data = bytes(data); sent = 0
        while sent < len(data):
            try:
                sent += os.write(self.fd, data[sent:])
            except BlockingIOError:
                select.select([], [self.fd], [], 0.1)

    def recv(self, timeout):
        r, _, _ = select.select([self.fd], [], [], timeout)
        if r:
            try:
                self.rest += os.read(self.fd, 4096)
            except BlockingIOError:
                pass
        msgs, self.rest = frames(self.rest, self.on_realtime is not None)
        return take_clock(msgs, self.on_realtime)

    def close(self):
        os.close(self.fd)


# ---------------------------------------------------------------- device layer
class AW:
    """Memory-level access. channel = the AW2816's MIDI Rx/Tx channel (1-16)."""

    def __init__(self, port, channel=1, pace=0.005, timeout=1.0, retries=3):
        self.port, self.ch, self.pace, self.timeout, self.retries = port, channel - 1, pace, timeout, retries
        self.events = deque(maxlen=1000)     # unsolicited messages (AW TX), oldest dropped
        self.on_write = None                 # callable(addr, values): the bridge's copy of the memory follows writes
        self.recalled = False                # a library/scene recall changed memory we didn't write (the bridge rereads)

    # --- raw messages
    def _pc_head(self, kind):
        return [0xF0, 0x43, kind | self.ch, 0x3E, 0x07]

    # Measured 2026-12-23 (48 writes in a row, read back): a parameter change every 2 ms arrives whole, back to back
    # they get lost. 5 ms leaves room (it was 20); a long message also needs its time on the wire (0.32 ms a byte).
    def send(self, msg):
        self.port.send(msg)
        if self.pace: time.sleep(max(self.pace, len(msg) * 0.00033))

    def poll(self, timeout=0.0):
        """Collect unsolicited messages into self.events; returns those that arrived."""
        got = self.port.recv(timeout)
        self.events.extend(got)
        return got

    # --- batches: a setup reads the edit buffer once, writes only what differs, and checks it all at the end
    _cache = None

    def begin_batch(self):
        """Until end_batch: reads come from one snapshot, writes go out only when the value differs and unchecked
        (one round trip each saved), AW functions refresh the snapshot. end_batch reads it all back and raises on any
        byte the AW refused."""
        self._cache = self._read_real(0, EDIT_SIZE); self._expect = {}

    def end_batch(self):
        if self._cache is None: return 0
        expect, self._cache = self._expect, None
        now = self.after_batch = self.snapshot()
        bad = sorted(a for a, v in expect.items() if now[a] != v)
        if bad:
            raise AWError('AW2816 refused values at %s: wrote %s, reads %s' % (
                bad[:8], [expect[a] for a in bad[:8]], [now[a] for a in bad[:8]]))
        return len(expect)

    # --- edit buffer
    def read(self, addr, n):
        if self._cache is not None:
            if addr < 0 or addr + n > EDIT_SIZE: raise AWError('read outside the edit buffer: %d+%d' % (addr, n))
            return list(self._cache[addr:addr + n])
        return self._read_real(addr, n)

    def _read_real(self, addr, n):
        out = []
        while n > 0:
            k = min(n, 120)
            out += self._read_chunk(addr, k); addr += k; n -= k
        return out

    def _read_chunk(self, addr, n):
        if addr < 0 or addr + n > EDIT_SIZE: raise AWError('read outside the edit buffer: %d+%d' % (addr, n))
        want = bytes(self._pc_head(0x10) + [0x00, addr >> 7, addr & 0x7F])
        for _ in range(self.retries):
            # a late reply to an earlier request looks exactly like a fresh one: drop what is waiting first
            self.events.extend(self.port.recv(0))
            self.port.send(self._pc_head(0x30) + [0x00, addr >> 7, addr & 0x7F, n, 0xF7])
            end = time.time() + self.timeout
            while time.time() < end:
                for m in self.port.recv(0.05):
                    if m[:8] == want and len(m) == 9 + 2 * n:
                        d = m[8:-1]
                        return [d[2 * i] << 4 | d[2 * i + 1] for i in range(n)]
                    self.events.append(m)
        raise AWError('no reply reading %d+%d (check MIDI cable, Rx/Tx channel, PARAMETER CHANGE RX/TX)' % (addr, n))

    def write(self, addr, values, verify=False):
        """Write bytes in ONE message (2-byte effect params must not be split). verify -> read back."""
        values = [int(v) & 0xFF for v in values]
        if addr < 0 or addr + len(values) > EDIT_SIZE: raise AWError('write outside the edit buffer')
        if self._cache is not None:
            same = self._cache[addr:addr + len(values)] == values
            for i, v in enumerate(values): self._cache[addr + i] = v; self._expect[addr + i] = v
            if same: return                                                 # already so: nothing to send, still checked
            verify = False                                                  # end_batch checks it
        msg = self._pc_head(0x10) + [0x00, addr >> 7, addr & 0x7F]
        for v in values: msg += [v >> 4, v & 15]
        self.send(msg + [0xF7])
        if verify:
            got = self.read(addr, len(values))
            if got != values:
                raise AWError('AW2816 refused the value at %d: wrote %s, reads %s' % (addr, values, got))
        if self.on_write: self.on_write(addr, values)

    def get_bit(self, addr, bit):
        return bool(self.read(addr, 1)[0] >> bit & 1)

    def set_bit(self, addr, bit, on, verify=True):
        v = self.read(addr, 1)[0]
        nv = v | (1 << bit) if on else v & ~(1 << bit)
        if nv != v: self.write(addr, [nv], verify=verify)

    def snapshot(self):
        return self._read_real(0, EDIT_SIZE)

    def restore(self, snap, verify=True):
        """Write back only the bytes that differ, in even-aligned 32-byte blocks."""
        if len(snap) != EDIT_SIZE: raise AWError('snapshot must have %d bytes' % EDIT_SIZE)
        now = self.snapshot(); written = 0
        for fx in (1, 2):                    # an effect's type only changes by library recall
            t = 1179 + 64 * (fx - 1)
            if now[t] != snap[t]:
                self.function(3, snap[t], 23 + fx); written += 1
        for i in range(8):                   # so does a channel's dynamics type: recall a factory preset of that type
            t = 922 + 8 * i + 1
            if now[t] != snap[t] and snap[t] in DYN_TYPE_PRESET:
                self.function(2, DYN_TYPE_PRESET[snap[t]] - 1, i); written += 1
        if now[PAIRS] != snap[PAIRS]:        # pairing copies one strip onto its partner: pairs first, the rest after
            self.write(PAIRS, [snap[PAIRS]]); written += 1; time.sleep(0.3)
        if written: now = self.snapshot()
        for start in range(0, EDIT_SIZE, 32):
            end = min(start + 32, EDIT_SIZE)
            if now[start:end] != list(snap[start:end]):
                self.write(start, snap[start:end]); written += end - start
        if verify:
            after = self.snapshot()
            bad = [a for a in range(EDIT_SIZE) if after[a] != snap[a]]
            if bad: raise AWError('restore incomplete at %s' % bad[:10])
        return written

    # --- setup memory (read only: it also holds the MIDI port settings)
    def setup_dump(self):
        self.port.send([0xF0, 0x43, 0x20 | self.ch, 0x7E, 0x4C, 0x4D, 0x20, 0x20, 0x38, 0x43, 0x33, 0x36, 0x53, 0x20,
                        0xF7])
        end = time.time() + 3
        while time.time() < end:
            for m in self.port.recv(0.1):
                if len(m) == 530 and m[14:16] == b'S ':
                    if (-sum(m[6:-2])) & 0x7F != m[-2]: raise AWError('setup dump checksum')
                    b = m[16:-2]
                    return [b[2 * i] << 4 | b[2 * i + 1] for i in range(SETUP_SIZE)]
                self.events.append(m)
        raise AWError('no setup memory dump (BULK TX on?)')

    # --- keys, function calls, program change
    # Measured 2026-12-23: presses of 5 ms with 5 ms gaps all arrive (ON keys, layer keys, page changes). These leave
    # room; before, a key took 330 ms. ENTER can open or close a box, so it gets longer.
    KEY_HOLD, KEY_GAP, ENTER_GAP = 0.015, 0.03, 0.15

    def _key_msg(self, name, down):
        k, b = KEYS[name.upper()]
        self.port.send(self._pc_head(0x10) + [0x43, 0x00, k, (8 if down else 0) | b, 0xF7])

    def key(self, name, hold=None, gap=None):
        if name.upper() not in KEYS: raise AWError('unknown key %s' % name)
        if gap is None: gap = self.ENTER_GAP if name.upper() == 'ENTER' else self.KEY_GAP
        if not self.pace: hold = gap = 0                     # the simulated AW
        self._key_msg(name, True); time.sleep(self.KEY_HOLD if hold is None else hold)
        self._key_msg(name, False); time.sleep(gap)

    def chord(self, held, name):
        """Hold one key and press another: SET + IN stores the In point, SET + A the A point, ..."""
        for n in (held, name):
            if n.upper() not in KEYS: raise AWError('unknown key %s' % n)
        self._key_msg(held, True)
        try:
            time.sleep(0.05 if self.pace else 0); self.key(name)
        finally:
            self._key_msg(held, False)
        time.sleep(self.KEY_GAP if self.pace else 0)

    def function(self, fn, number, ch):
        """A library or scene recall/store. A dynamics or effect recall is complete in memory within 16 ms (measured
        2026-12-23); scenes keep the old 300 ms."""
        self.send(self._pc_head(0x10) + [0x02, fn, number, ch, 0xF7])
        if self.pace: time.sleep(0.03 if fn in (2, 3) else 0.3)
        self.recalled = True
        if fn == 2: self._refresh([(922 + 8 * (ch & ~1), 16), (917, 3)])      # a pair loads both channels
        elif fn == 3: self._refresh([(1122 + 64 * (ch - 24), 64)])
        else: self._refresh()

    def _refresh(self, spans=((0, EDIT_SIZE),)):
        """in a batch, after the AW changed its own memory (a function, a scene recall): read those bytes again"""
        if self._cache is None: return
        for a, n in spans:
            self._cache[a:a + n] = self._read_real(a, n)
            for x in range(a, a + n):
                if x in self._expect and self._cache[x] != self._expect[x]: del self._expect[x]

    def program_change(self, n):
        self.send([0xC0 | self.ch, n]); self.recalled = True; self._refresh()


# ---------------------------------------------------------------- named controls
def take_clock(msgs, on_realtime):
    """Hand the clock (realtime bytes and song position) to on_realtime at once, in order; return the rest.
    MTC quarter frames are dropped then too. Done where the port is read, so the clock keeps its timing even
    while a reader waits for a reply from the AW."""
    if on_realtime is None: return msgs
    rest = []
    for m in msgs:
        if m[0] >= 0xF8 or m[0] == 0xF2: on_realtime(m)
        elif m[0] != 0xF1: rest.append(m)
    return rest


def position_relay(send):
    """An on_realtime that also remembers the AW's song position and sends it again in front of every Continue.
    The AW2816 sends Song Position when it locates or stops, never with Continue (checked 2026-12-22: locate, play
    -> Continue alone; Stop -> SPP). A follower started after the locate missed it and landed on a stale position:
    silence or a different offset on every start."""
    last = [None]
    def relay(m):
        m = bytes(m)
        if m[0] == 0xF2: last[0] = m
        elif m[0] == 0xFA: last[0] = bytes([0xF2, 0, 0])        # Start = the top
        elif m[0] == 0xFB and last[0] is not None: send(last[0])
        send(m)
    return relay


# 06 record strobe: from stop it records from here, while playing it punches in; 07 record exit: punches out, the song
# plays on (both checked 2026-12-23 on an empty track, with the camera)
MMC_CODES = {'stop': 0x01, 'play': 0x02, 'ff': 0x04, 'rew': 0x05, 'record': 0x06, 'rec': 0x06, 'punchin': 0x06,
             'punchout': 0x07, 'pause': 0x09}
MMC_FPS = 30


def mmc_message(cmd, arg=None):
    """MIDI Machine Control to all devices (7F). play / stop / record (strobe: from stop it records from the
    current position) / punchin / punchout / ff / rew / pause; locate SECONDS; arm TRACKS ('1-8', '1,3', '' or 'none' = disarm all).
    Checked on the AW2816 2026-12-22 (camera, and a click recorded to track 1 and played back)."""
    c = str(cmd).lower()
    if c in MMC_CODES: return bytes([0xF0, 0x7F, 0x7F, 0x06, MMC_CODES[c], 0xF7])
    if c == 'locate':
        s = float(arg or 0)
        if s < 0: raise AWError('locate is 0 or more seconds')
        f = int(round(s * MMC_FPS))
        hh, mm, ss, ff = f // MMC_FPS // 3600, f // MMC_FPS // 60 % 60, f // MMC_FPS % 60, f % MMC_FPS
        hh |= 0x60                                           # 30 fps non-drop: other types show DIFFERENT FRAME TYPE
        return bytes([0xF0, 0x7F, 0x7F, 0x06, 0x44, 0x06, 0x01, hh, mm, ss, ff, 0x00, 0xF7])
    if c == 'arm':
        tracks = set()
        for part in str(arg or '').replace(' ', '').split(','):
            if part in ('', 'none'): continue
            a, _, b = part.partition('-')
            tracks.update(range(int(a), int(b or a) + 1))
        if any(not 1 <= k <= 16 for k in tracks): raise AWError('tracks are 1-16')
        r = [0, 0, 0]                                        # Track Record Ready bitmap: r0 bit 5 = track 1,
        for k in tracks:                                     # bit 6 = track 2, then 7 tracks a byte
            i = k + 4
            r[i // 7] |= 1 << (i % 7)
        return bytes([0xF0, 0x7F, 0x7F, 0x06, 0x40, 0x05, 0x4F, 0x03] + r + [0xF7])
    raise AWError('mmc is play, stop, record, punchin, punchout, ff, rew, pause, locate SECONDS or arm TRACKS')


class Transport:
    """The recorder over MMC, waiting for what the AW reports instead of sleeping (all measured 2026-12-23): locate ->
    Song Position after ~40 ms; play and record -> Start/Continue within ~10 ms; stop -> Stop within ~10 ms, then Song
    Position after ~80 ms, or ~850 ms after recording. The AW ignores an arm message until that Song Position has come
    (and in the first moment after a locate): that was why takes started unarmed and disarms were lost.
    Needs MIDI CLK on at the AW. pump=False: another thread reads the port (awbridge) and calls feed()."""
    SETTLE = 0.1             # after a locate: arm was accepted from 30 ms on
    PUNCH_SETTLE = 0.4               # after the AUTO PUNCH key: at 0.1 s REC + PLAY was ignored, at 0.3 s it counted

    def __init__(self, aw, pump=True):
        self.aw, self.pump = aw, pump
        self.running = None              # None = not known yet
        self.starts = self.stops = self.positions = self.ticks = 0
        self.spp = None                  # sixteenths
        self.started_at = 0.0            # monotonic time of the last Start/Continue
        self.lock = threading.RLock()    # one transport command at a time
        self.cancel = False              # set by another thread: the running command stops the AW and gives up
        if pump:
            before = aw.port.on_realtime
            def rt(m):
                self.feed(m)
                if before: before(m)
            aw.port.on_realtime = rt

    def feed(self, m):
        b = m[0]
        if b == 0xF8:
            self.ticks += 1; self.running = True
        elif b == 0xF2: self.spp = m[1] | m[2] << 7; self.positions += 1
        elif b in (0xFA, 0xFB):
            self.started_at = time.monotonic(); self.ticks = 0; self.running = True; self.starts += 1
        elif b == 0xFC: self.running = False; self.stops += 1

    def _wait(self, done, timeout):
        end = time.monotonic() + timeout
        while not done():
            if self.cancel: self.cancel = False; raise AWError('cancelled by a stop')
            left = end - time.monotonic()
            if left <= 0: return False
            if self.pump: self.aw.poll(min(left, 0.01))
            else: time.sleep(min(left, 0.002))
        return True

    def sleep(self, secs):
        """Wait while still reading the port, so the clock is followed."""
        self._wait(lambda: False, secs)

    def sleep_until(self, t):
        self._wait(lambda: False, max(0.0, t - time.monotonic()))

    def _send(self, cmd, arg=None):
        self.aw.port.send(mmc_message(cmd, arg))

    def is_running(self):
        """True while the clock ticks (listens for a moment when nothing is known)."""
        n = self.ticks
        if self._wait(lambda: self.ticks > n, 0.12): return True      # 24 ticks a beat: < 0.09 s at 30 BPM and up
        self.running = False
        return False

    def stop(self):
        if not self.lock.acquire(blocking=False):                     # a punch is running in another thread
            self.cancel = True; self.lock.acquire()
        self.lock.release()
        with self.lock:
            self.cancel = False
            was = self.is_running()
            stops, pos = self.stops, self.positions
            self._send('stop')
            if was:
                if not self._wait(lambda: self.stops > stops, 1.0):
                    raise AWError('the AW did not stop (MMC SLAVE and MIDI CLK on? on the Song List page it ignores MMC)')
                self._wait(lambda: self.positions > pos, 3.0)         # ~0.85 s after recording: it is writing the take
                self.sleep(0.05)
            return 'stopped'

    def locate(self, secs):
        """Go to a time in seconds (1/30 s steps); returns the time actually set."""
        msg = mmc_message('locate', secs)
        with self.lock:
            if self.is_running(): self.stop()
            pos = self.positions
            self.aw.port.send(msg)
            if not self._wait(lambda: self.positions > pos, 1.5):
                raise AWError('the AW did not locate (AUTO PUNCH lit? on the Song List page? MMC SLAVE and MIDI CLK on?)')
            self.sleep(self.SETTLE)
            return round(float(secs or 0) * MMC_FPS) / MMC_FPS

    def arm(self, tracks):
        """Arm exactly these tracks ('1-8', '9,12', 'none'). The AW doesn't confirm it: METER shows READY."""
        with self.lock:
            self._send('arm', tracks); self.sleep(0.05)
            return str(tracks)

    def _go(self, cmd):
        with self.lock:
            if self.is_running():
                if cmd == 'play': return 'already playing'
                raise AWError('the AW is already running: stop first, or punch in')
            for _ in range(3):
                n = self.starts
                self._send(cmd)
                if self._wait(lambda: self.starts > n, 1.5): return 'recording' if cmd == 'record' else 'playing'
                self.sleep(0.2)
            raise AWError('the AW did not start (%s, 3 tries): %s' % (cmd, 'no track armed?' if cmd == 'record' else 'MMC SLAVE and MIDI CLK on?'))

    def play(self): return self._go('play')
    def record(self): return self._go('record')

    def punch_in(self):
        """Record from here on the armed tracks while the song plays."""
        with self.lock:
            if not self.is_running(): raise AWError('punch in needs a playing song (record starts one from stop)')
            self._send('punchin'); return 'punched in'

    def punch_out(self):
        """Back to playback; the song goes on."""
        with self.lock:
            self._send('punchout'); return 'punched out'

    def _take(self, tracks):
        if not str(tracks or '').strip() or str(tracks).lower() == 'none': raise AWError('punch: name the tracks to record')
        mmc_message('arm', tracks)                                   # refuses bad track numbers before anything moves

    def punch(self, start, end, tracks, pre=2.0, post=1.0, play=False):
        """Record tracks from start to end (seconds) inside a running song: plays from `pre` s before, punches in and
        out over MMC, stops `post` s after and disarms. play=True: only plays it (a rehearsal). Accuracy is that of MIDI
        and this program (see the README); auto_punch lets the AW place the edges."""
        self._take(tracks); start, end = float(start), float(end)
        if not 0 <= start < end: raise AWError('punch: start before end, in seconds')
        with self.lock:
            at = self.locate(max(0.0, start - float(pre)))
            try:
                if not play: self.arm(tracks)
                if start - at < 0.05 and not play: self.record()
                else:
                    self.play(); t0 = self.started_at
                    self.sleep_until(t0 + start - at)
                    if not play: self._send('punchin')
                t0 = self.started_at
                self.sleep_until(t0 + end - at)
                if not play: self._send('punchout')
                self.sleep(float(post))
            finally:
                self.stop(); self.arm('none')
            return {'from': start, 'to': end, 'tracks': str(tracks), 'recorded': not play}

    def auto_punch(self, start, end, tracks, rehearse=False):
        """The AW's own auto punch (manual p.64): stores the In and Out points (SET + IN / OUT), switches AUTO PUNCH on, and
        records between them, with the pre- and post-roll set on the AW (factory
        5 s; 0 in the scratch song on 2026-12-23). rehearse=True: the same without
        recording. Overwrites the song's In/Out points."""
        self._take(tracks); start, end = float(start), float(end)
        if not 0 <= start or end - start < 0.1: raise AWError('auto punch: the points must be 0.1 s or more apart')
        with self.lock:
            self.locate(start); self.aw.chord('SET', 'IN'); self.sleep(0.05)
            self.locate(end); self.aw.chord('SET', 'OUT'); self.sleep(0.05)
            self.arm(tracks)
            pos = self.positions
            self.aw.key('PUNCH')                                     # it jumps to the pre-roll point: that is the proof
            if not self._wait(lambda: self.positions > pos, 1.5):
                self.aw.key('PUNCH'); self.arm('none')
                raise AWError('AUTO PUNCH did not switch on (was it on already? look at its light)')
            self.sleep(self.PUNCH_SETTLE)
            try:
                stops = self.stops
                if rehearse: self.play()
                else:                                                # MMC record is ignored while AUTO PUNCH is on
                    n = self.starts
                    for _ in range(3):
                        self.aw.chord('REC', 'PLAY')
                        if self._wait(lambda: self.starts > n, 1.0): break
                    else: raise AWError('auto punch did not start (REC + PLAY)')
                if not self._wait(lambda: self.stops > stops, end - start + 70): raise AWError('auto punch did not end')
                pos = self.positions
                self._wait(lambda: self.positions > pos, 3.0); self.sleep(self.SETTLE)
            finally:
                if self.is_running(): self.stop()
                self._punch_off(start); self.arm('none')
            return {'from': start, 'to': end, 'tracks': str(tracks), 'recorded': not rehearse}

    def _punch_off(self, secs):
        """AUTO PUNCH off, proven: while it is on the AW refuses to locate. Right after a take it ignores the key
        (still writing, 2026-12-23), so press until a locate goes through."""
        for _ in range(8):
            for _ in range(2):                               # twice: a late position of the take's end is no proof
                pos = self.positions
                self._send('locate', secs)
                if not self._wait(lambda: self.positions > pos, 0.3): break
                self.sleep(self.SETTLE)
            else: return
            self.aw.key('PUNCH'); self.sleep(0.2)
        raise AWError('AUTO PUNCH is still on: press its key on the AW')

    def undo_take(self):
        """UNDO of the recorder: the last recording or track edit, whatever it was: call it only when a take was
        really made, or an older one goes. (The bridge's `undo` is for panel moves.)"""
        with self.lock:
            if self.is_running(): raise AWError('stop first: UNDO works on a stopped recorder')
            self.aw.key('UNDO'); self.sleep(0.5); return 'undone (UNDO pressed)'

    def redo_take(self):
        with self.lock:
            if self.is_running(): raise AWError('stop first: REDO works on a stopped recorder')
            self.aw.key('REDO'); self.sleep(0.5); return 'redone (REDO pressed)'

    def mark(self):
        """A marker at the current position (up to 99; playing or stopped)."""
        self.aw.key('MARK'); return 'marker set'


class Mixer:
    """Named, unit-aware controls on top of AW. All setters verify by reading back."""

    def __init__(self, aw):
        self.aw = aw

    # faders / levels (0-127 raw, dB via the measured fader curve)
    def _fader_addr(self, name):
        n = str(name).lower()
        if n.startswith('aux') and n[3:].isdigit() and 1 <= int(n[3:]) <= 6: return 60 + int(n[3:]) - 1
        if n.startswith('bus') and n[3:].isdigit() and 1 <= int(n[3:]) <= 8: return 66 + int(n[3:]) - 1
        kind, k, _ = channel(name)
        return {'in': 33, 'mon': 41, 'rtn': 57, 'st': 59}[kind] + k - 1

    def fader(self, name, db=None, raw=None):
        """Fader in dB of real gain. Masters (st, aux1-6, bus1-8) use the measured master curve (top 0 dB)."""
        a = self._fader_addr(name)
        master = a >= 59                      # 59 st, 60-65 aux masters, 66-73 bus masters
        to_raw, to_db = (db_to_master, master_to_db) if master else (db_to_fader, fader_to_db)
        if db is not None or raw is not None:
            self.aw.write(a, [raw if raw is not None else to_raw(db)], verify=True)
        r = self.aw.read(a, 1)[0]
        return {'raw': r, 'db': to_db(r)}

    def on(self, name, state=None):
        kind, k, _ = channel(name)
        if kind == 'mon':                    # monitors 1-8 at 265, 9-16 at 264 (found with the ON keys)
            addr, bit = (265, k - 1) if k <= 8 else (264, k - 9)
        else:
            addr, bit = {'in': (263, k - 1), 'rtn': (267, 3 + k), 'st': (267, 6)}.get(kind, (None, None))
        if addr is None: raise AWError('ON is mapped for in1-8, mon1-16, rtn1-2 and st only')
        if state is not None: self.aw.set_bit(addr, bit, bool(state))
        return self.aw.get_bit(addr, bit)

    def pan(self, name, value=None):
        """-16 (L16) .. 0 (centre) .. +16 (R16). Inputs 1-8 and monitors 1-16 (356 + the 26-channel index; a
        stereo pair sits at L16/R16); 'st' sets the stereo balance."""
        kind, k, i = channel(name)
        addr = 356 + i if kind in ('in', 'mon') else 384 if kind == 'st' else None
        if addr is None: raise AWError('pan is mapped for in1-8, mon1-16 and st (balance)')
        if value is not None:
            v = int(value)
            if not -16 <= v <= 16: raise AWError('pan is -16..16')
            self.aw.write(addr, [v + 16], verify=True)
        return self.aw.read(addr, 1)[0] - 16

    def send(self, name, aux, db=None, raw=None, on=None, post=None):
        """AUX send of a channel (in/mon/rtn): level, ON switch, POST switch."""
        _, _, i = channel(name)
        if i > 25 or not 1 <= int(aux) <= 6: raise AWError('send: channel in/mon/rtn, aux 1-6')
        a = 74 + 6 * i + int(aux) - 1
        if db is not None or raw is not None:
            self.aw.write(a, [raw if raw is not None else db_to_fader(db)], verify=True)
        if on is not None: self.aw.set_bit(298 + i, int(aux) - 1, on)
        if post is not None: self.aw.set_bit(272 + i, int(aux) - 1, not post)    # the bit means PRE (measured)
        r = self.aw.read(a, 1)[0]
        return {'raw': r, 'db': fader_to_db(r), 'on': self.aw.get_bit(298 + i, int(aux) - 1),
                'post': not self.aw.get_bit(272 + i, int(aux) - 1)}

    def route(self, name, dest, state=None):
        """Input, track (monitor) channel or effect return to BUS 1-8 ('bus3') or stereo ('st'). The panel switches a bus PAIR
        ('3 4' sets bus3 and bus4); the channel's pan then places it between them. Return bytes 348/349 were mapped
        with the panel log (2026-12-22), track bytes 332-347 on the PAN page by camera (2026-12-25);
        to stereo: tracks 9-16 = 352, 1-8 = 353, returns = 355 bits 4-5, by measuring the stereo bus (2026-12-26)."""
        kind, k, _ = channel(name)
        if kind not in ('in', 'mon', 'rtn'): raise AWError('routing is mapped for in1-8, mon1-16 and rtn1-2')
        d = str(dest).lower()
        if d == 'st': addr, bit = {'in': (351, k - 1), 'mon': (353, k - 1) if k <= 8 else (352, k - 9), 'rtn': (355, 3 + k)}[kind]
        elif d.startswith('bus') and d[3:].isdigit() and 1 <= int(d[3:]) <= 8:
            addr, bit = {'in': 324, 'mon': 332, 'rtn': 348}[kind] + k - 1, int(d[3:]) - 1
        else: raise AWError('destination is bus1-8 or st')
        if state is not None: self.aw.set_bit(addr, bit, state)
        return self.aw.get_bit(addr, bit)

    def phase(self, name, state=None):
        kind, k, _ = channel(name)
        if kind != 'in': raise AWError('phase is mapped for in1-8')
        if state is not None: self.aw.set_bit(387, k - 1, state)
        return self.aw.get_bit(387, k - 1)

    def _onbit(self, addr, name, state, monitors=False):
        """An ON switch with one bit per channel: inputs at addr; with monitors, mon9-16 at addr+1 and mon1-8 at
        addr+2 (EQ ON and DYN ON, found 2026-12-22 by camera on the EQ/Dynamics pages and a memory diff)."""
        kind, k, _ = channel(name)
        if kind == 'mon' and monitors: addr, bit = (addr + 2, k - 1) if k <= 8 else (addr + 1, k - 9)
        elif kind == 'in': bit = k - 1
        else: raise AWError('mapped for in1-8%s only' % (' and mon1-16' if monitors else ''))
        if state is not None: self.aw.set_bit(addr, bit, state)
        return self.aw.get_bit(addr, bit)

    def eq_on(self, name, state=None): return self._onbit(479, name, state, monitors=True)
    def dyn_on(self, name, state=None): return self._onbit(917, name, state, monitors=True)
    def delay_on(self, name, state=None): return self._onbit(421, name, state)

    def dyn_lib(self, name, preset):
        """Recall dynamics library program 1-128 (factory 1-40) onto an input or monitor (track) channel; the type
        changes only this way. The function takes the channel's index in the 26-channel order (mon1 = 8)."""
        kind, k, i = channel(name)
        if kind not in ('in', 'mon'): raise AWError('dynamics are mapped for in1-8 and mon1-16')
        self.aw.function(0x02, int(preset) - 1, i)
        return self.dyn(name)

    def dyn_type(self, name, kind):
        """Set the dynamics type (COMP, GATE, DUCKING, EXPAND, COMPANDER H, COMPANDER S) by recalling its factory
        program; does nothing when the type is already set, so the parameters stay. Returns the type."""
        codes = {v: c for c, v in DYN_TYPES.items()}
        want = str(kind).upper()
        if want not in codes: raise AWError('dynamics type: %s' % ', '.join(codes))
        if self.dyn(name)['type'] != want: self.dyn_lib(name, DYN_TYPE_PRESET[codes[want]])
        got = self.dyn(name)['type']
        if got != want: raise AWError('dynamics type is %s after the recall, not %s' % (got, want))
        return got

    def dyn(self, name, key=None, link=None, threshold=None, attack=None, gain=None, range=None,
            release=None, hold=None, decay=None, ratio=None, knee=None, width=None):
        """Dynamics of in1-8 and mon1-16 in real units. COMP/EXPAND: threshold, attack, gain (out gain dB, 0.5 steps),
        release (ms), ratio, knee (0 = hard, 1-5). COMPANDER H/S: as COMP, but gain is 0..-18 dB (byte +7) and
        width (dB, byte +4) replaces the knee (checked on the Dynamics Edit screen). GATE/DUCKING: threshold, attack, range (dB), hold (ms), decay (ms).
        key: SELF POST, SELF PRE, AUX1, AUX2, LEFT POST (the channel to the left), LEFT PRE. link: OFF/BOTH/L/R."""
        kind, k, i = channel(name)
        if kind not in ('in', 'mon'): raise AWError('dynamics are mapped for in1-8 and mon1-16')
        b = 922 + 8 * i                           # 8 bytes a channel in the 26-channel order (mon1 at 986)
        cur = self.aw.read(b, 8)
        gate = cur[1] in (1, 2)
        new = list(cur)
        if key is not None or link is not None:
            kk = cur[0] >> 4 if key is None else DYN_KEYIN.index(str(key).upper().replace('(', ' ').replace(')', '').replace(' EQ', '').strip())
            ll = cur[0] & 15 if link is None else {v: kv for kv, v in DYN_LINK.items()}[str(link).upper()]
            new[0] = kk << 4 | ll
        def sb(v): return int(v) & 0xFF
        if threshold is not None:
            if not -54 <= threshold <= 0: raise AWError('threshold -54..0 dB')
            new[2] = sb(threshold)
        if attack is not None:
            if not 0 <= attack <= 120: raise AWError('attack 0..120 ms')
            new[3] = int(attack)
        compander = cur[1] in (4, 5)
        if compander and gain is not None:
            if not -18 <= gain <= 0: raise AWError('compander out gain -18..0 dB')
            new[7] = int(round(-gain * 2)); gain = None
        if compander and width is not None:
            if not 1 <= width <= 90: raise AWError('compander width 1..90 dB')
            new[4] = int(width) - 1
        if gate:
            if range is not None:
                if not -70 <= range <= 0: raise AWError('range -70..0 dB')
                new[4] = sb(range)
            if hold is not None: new[5] = _nearest(GATE_HOLD_MS, hold)
            if decay is not None: new[6] = _nearest(GATE_DECAY_MS, decay)
        else:
            if gain is not None and not compander:
                if not 0 <= gain <= 18: raise AWError('out gain 0..18 dB')
                new[4] = int(round(gain * 2))
            if release is not None: new[5] = _nearest(GATE_DECAY_MS, release)
            if ratio is not None: new[6] = DYN_RATIOS.index(ratio) if ratio == 'inf' else _nearest(DYN_RATIOS[:-1], ratio)
            if knee is not None and not compander: new[7] = 0 if str(knee).lower() == 'hard' else int(knee)
        if new != cur: self.aw.write(b, new, verify=True)
        r = self.aw.read(b, 8)
        s = lambda x: x - 256 if x > 127 else x
        out = {'type': DYN_TYPES.get(r[1], r[1]), 'on': self.dyn_on(name), 'key': DYN_KEYIN[r[0] >> 4] if r[0] >> 4 < 6 else r[0] >> 4,
               'link': DYN_LINK.get(r[0] & 15, r[0] & 15), 'threshold': s(r[2]), 'attack': r[3]}
        if r[1] in (1, 2):
            out.update(range=s(r[4]), hold=GATE_HOLD_MS[r[5]] if r[5] < len(GATE_HOLD_MS) else r[5],
                       decay=GATE_DECAY_MS[r[6]] if r[6] < len(GATE_DECAY_MS) else r[6])
        elif r[1] in (4, 5):
            out.update(width=r[4] + 1, gain=-r[7] / 2, release=GATE_DECAY_MS[r[5]] if r[5] < len(GATE_DECAY_MS) else r[5],
                       ratio=DYN_RATIOS[r[6]] if r[6] < len(DYN_RATIOS) else r[6])
        else:
            out.update(gain=r[4] / 2, release=GATE_DECAY_MS[r[5]] if r[5] < len(GATE_DECAY_MS) else r[5],
                       ratio=DYN_RATIOS[r[6]] if r[6] < len(DYN_RATIOS) else r[6], knee='hard' if r[7] == 0 else r[7])
        return out

    EQ_BANDS = {'low': 0, 'lmid': 4, 'hmid': 8, 'high': 12}

    def eq(self, name, band, f=None, q=None, gain_db=None, type=None, filt=None):
        """Channel EQ band in real units (checked on the EQ Edit screen, 2026-12-21).
        f: Hz, 1/12-octave steps, 16 Hz-20.1 kHz. q: 10 .. 0.1 (41 steps). gain_db: -18..+18, 0.5 dB steps.
        type: low PEAK/L.SHELF/HPF, high PEAK/H.SHELF/LPF (mids are always PEAK). filt: HPF/LPF on (True) or off."""
        _, _, i = channel(name)
        b = band.lower()
        base = 484 + 16 * i
        o = self.EQ_BANDS[b]
        cur = self.aw.read(base, 16)
        new = list(cur)
        if f is not None: new[o + 1] = eq_f_raw(f)
        if q is not None: new[o] = _nearest(EQ_Q, q)
        if gain_db is not None:
            g = int(round(float(gain_db) * 2))
            if not -36 <= g <= 36: raise AWError('gain is -18..+18 dB')
            new[o + 2] = g & 0xFF
        if type is not None:
            if b not in ('low', 'high'): raise AWError('only the low and high bands have a type')
            codes = EQ_LOW_TYPES if b == 'low' else EQ_HIGH_TYPES
            if str(type).upper() not in codes: raise AWError('%s type: %s' % (b, ', '.join(codes)))
            new[3 if b == 'low' else 15] = codes[str(type).upper()]
        if filt is not None: new[o + 2] = 0 if filt else 0xFF
        if new != cur: self.aw.write(base, new, verify=True)
        return eq_band_decode(self.aw.read(base, 16), b)

    def fade(self, name, seconds=None):
        _, _, i = channel(name)
        a = 1307 + i
        if seconds is not None:
            v = int(round(float(seconds) * 10))
            if not 0 <= v <= 250: raise AWError('fade time is 0.0-25.0 s')
            self.aw.write(a, [v], verify=True)
        return self.aw.read(a, 1)[0] / 10

    def group(self, name, kind, letter=None):
        """kind 'fader' (A-D) or 'mute' (E-H); letter '' or 'none' to clear."""
        _, _, i = channel(name)
        if i > 25: raise AWError('groups are per channel (not st)')
        addr, first = (1250, 'A') if kind == 'fader' else (1277, 'E')
        if letter is not None:
            if str(letter).lower() in ('', 'none', '-'): v = 0
            else:
                n = ord(str(letter).upper()) - ord(first)
                if not 0 <= n <= 3: raise AWError('%s group is %s-%s' % (kind, first, chr(ord(first) + 3)))
                v = 1 << n
            self.aw.write(addr + i, [v], verify=True)
        v = self.aw.read(addr + i, 1)[0]
        return None if v == 0 else chr(ord(first) + v.bit_length() - 1)

    # patching
    def input_source(self, n, src=None):
        a = 1334 + int(n) - 1
        if src is not None:
            s = str(src).upper().replace(' ', '')
            if s not in INPUT_SOURCES: raise AWError('source is AD1-8 or SLOT1-8')
            self.aw.write(a, [INPUT_SOURCES[s]], verify=True)
        v = self.aw.read(a, 1)[0]
        return {c: n_ for n_, c in INPUT_SOURCES.items()}.get(v, v)

    def _code(self, addr, src):
        if src is not None:
            s = str(src).upper().replace(' ', '')
            if s not in OUTPUT_CODES: raise AWError('unknown source %r' % src)
            self.aw.write(addr, [OUTPUT_CODES[s]], verify=True)
        v = self.aw.read(addr, 1)[0]
        return CODE_NAMES.get(v, v)

    def slot_out(self, n, src=None): return self._code(1366 + int(n) - 1, src)
    def omni_out(self, n, src=None): return self._code(1362 + int(n) - 1, src)
    def rec_input(self, track, src=None): return self._code(1346 + int(track) - 1, src)

    def mmc(self, cmd, arg=None):
        """The recorder's transport over MMC (see mmc_message). The AW answers nothing; check by ear or camera."""
        self.aw.send(mmc_message(cmd, arg))      # raw; Transport waits for the AW to confirm
        if self.aw.pace: time.sleep(0.05)        # locate + play 50 ms apart both arrive (measured 2026-12-23)
        return str(cmd).lower()

    # external effects: an AUX to an OMNI OUT jack, the box, and back on an input strip
    def ext_fx(self, aux, omni=None, returns=(), level=0, master=0, pan=None):
        """AUX 1-4 (5 and 6 feed the internal effects) as the send to an outboard effect: AUX master to `master` dB, OMNI
        OUT `omni` = that AUX, and each return jack n (input strip n takes analog jack n) flat onto the stereo bus at
        `level` dB, with its own send to this AUX off (a loop otherwise). Two returns are panned L16/R16.
        Returns what it replaced, for ext_fx_off."""
        aux, returns = int(aux), [int(n) for n in ([returns] if isinstance(returns, (int, str)) else returns)]
        omni = int(omni if omni is not None else aux)
        if not 1 <= aux <= 4: raise AWError('external effects use AUX 1-4 (AUX 5 and 6 feed the internal effects)')
        if not 1 <= omni <= 4: raise AWError('OMNI OUT is 1-4')
        if len(returns) > 2 or any(not 1 <= n <= 8 for n in returns) or len(set(returns)) != len(returns):
            raise AWError('returns: one or two input jacks, 1-8')
        pans = [int(pan)] * len(returns) if pan is not None else [-16, 16] if len(returns) == 2 else [0]
        before = {'aux': aux, 'omni': omni, 'omni_src': self.omni_out(omni), 'master': self.fader('aux%d' % aux)['raw'], 'inputs': {}}
        for n in returns:
            c = 'in%d' % n
            before['inputs'][str(n)] = {'src': self.input_source(n), 'raw': self.fader(c)['raw'], 'pan': self.pan(c), 'on': self.on(c),
                                        'send_on': self.send(c, aux)['on'], 'st': self.route(c, 'st'), 'eq': self.eq_on(c),
                                        'dyn': self.dyn_on(c)}
            self.fader(c, raw=0)                                      # quiet while it is repatched
        self.fader('aux%d' % aux, raw=0)
        self.omni_out(omni, 'AUX%d' % aux)
        for n, p in zip(returns, pans):
            c = 'in%d' % n
            self.send(c, aux, on=False)
            self.input_source(n, 'AD%d' % n); self.pan(c, p); self.eq_on(c, False); self.dyn_on(c, False)
            self.route(c, 'st', True); self.on(c, True); self.fader(c, db=level)
        self.fader('aux%d' % aux, db=master)
        return before

    def ext_fx_off(self, before):
        """Put back what ext_fx replaced."""
        aux = int(before['aux'])
        for n in before['inputs']: self.fader('in' + n, raw=0)
        self.omni_out(before['omni'], before['omni_src'])
        for n, d in before['inputs'].items():
            c = 'in' + n
            self.input_source(int(n), d['src']); self.pan(c, d['pan']); self.on(c, d['on']); self.route(c, 'st', d['st'])
            self.eq_on(c, d['eq']); self.dyn_on(c, d['dyn']); self.send(c, aux, on=d['send_on']); self.fader(c, raw=d['raw'])
        self.fader('aux%d' % aux, raw=before['master'])
        return before

    def effect_input(self, fx, src=None): return self._code(1344 + int(fx) - 1, src)

    # effects
    def _fx_base(self, fx):
        if int(fx) not in (1, 2): raise AWError('effect is 1 or 2')
        return 1122 + 64 * (int(fx) - 1)

    def fx_bypass(self, fx, on=None):
        """Effect bypass (byte 1182 + 64*(fx-1), 1 = ON; checked on the Effect Edit screen). A bypassed effect returns
        its input dry on the return channel. The test song keeps effect 1 bypassed."""
        if fx not in (1, 2): raise AWError('effect is 1 or 2')
        a = 1182 + 64 * (fx - 1)
        if on is not None: self.aw.write(a, [1 if on else 0], verify=True)
        return bool(self.aw.read(a, 1)[0])

    def fx_load(self, fx, program):
        """Recall an effect library program (1-128; 1-41 are the factory types) into effect 1 or 2."""
        prog = effect_type(program) + 1 if not str(program).isdigit() else int(program)
        if not 1 <= prog <= 128: raise AWError('library program is 1-128')
        if prog - 1 == HQ_PITCH and int(fx) == 1: raise AWError('HQ.Pitch loads into effect 2 only')
        self.aw.function(3, prog - 1, 23 + int(fx))
        return self.fx_info(fx)

    def fx_info(self, fx):
        b = self._fx_base(fx)
        raw = self.aw.read(b, 58)
        t = raw[57]
        slots = [raw[16 + 2 * i] << 8 | raw[17 + 2 * i] for i in range(17)]
        if t >= len(EFFECT_TYPES):
            return {'fx': int(fx), 'type': t, 'type_name': 'type %d' % t, 'mix': raw[56], 'params': {}, 'raw_slots': slots}
        params, used = {}, 0
        for name, slot, w in layout(t):
            v = slots[slot] << 16 | slots[slot + 1] if w == 2 else slots[slot]
            params[name] = param_codec(t, name)[0](v); used = slot + w
        return {'fx': int(fx), 'title': bytes(raw[0:16]).decode('ascii', 'replace').rstrip(), 'type': t,
                'type_name': EFFECT_TYPES[t][0], 'verified_layout': EFFECT_TYPES[t][0] in VERIFIED_TYPES,
                'mix': raw[56], 'params': params, 'raw_slots': slots[:max(used, 1)]}

    def _param(self, t, param):
        """(name, first slot, width) by name, or by slot number for raw access."""
        if isinstance(param, int) or str(param).isdigit():
            i = int(param)
            if not 0 <= i <= 16: raise AWError('slot is 0-16')
            for name, slot, w in layout(t):
                if slot == i: return name, slot, w
            return None, i, 1
        want = _norm(str(param))
        for name, slot, w in layout(t):
            if _norm(name) == want: return name, slot, w
        raise AWError('%s has no parameter %r (has: %s)' % (EFFECT_TYPES[t][0], param,
                                                            ', '.join(n for n, _, _ in layout(t))))

    def fx_param(self, fx, param, value=None, raw=None):
        b = self._fx_base(fx)
        t = self.aw.read(b + 57, 1)[0]
        if str(param).upper().replace(' ', '') in ('MIX', 'MIXBAL', 'MIXBAL.'):
            if value is not None or raw is not None: self.aw.write(b + 56, [int(raw if raw is not None else value)], verify=True)
            return self.aw.read(b + 56, 1)[0]
        name, slot, w = self._param(t, param)
        to_user, to_raw = param_codec(t, name) if name else ((lambda r: r), int)
        a = b + 16 + 2 * slot
        if value is not None or raw is not None:
            r = int(raw) if raw is not None else to_raw(value)
            if r < 0 or r >= 1 << (16 * w): raise AWError('%s: value out of range' % (name or slot))
            data = [r >> 24 & 0xFF, r >> 16 & 0xFF, r >> 8 & 0xFF, r & 0xFF] if w == 2 else [r >> 8, r & 0xFF]
            self.aw.write(a, data, verify=True)        # one message: the AW ignores partial writes
        d = self.aw.read(a, 2 * w)
        v = 0
        for x in d: v = v << 8 | x
        return to_user(v)

    # scenes
    def scene_recall(self, n):
        if not 0 <= int(n) <= 96: raise AWError('scene is 0-96')
        self.aw.function(0x00, int(n), 0)

    def scene_store(self, n):
        if not 1 <= int(n) <= 96: raise AWError('scene store is 1-96')
        self.aw.function(0x10, int(n), 0)

    def title(self):
        return bytes(self.aw.read(0, 16)).decode('ascii', 'replace').rstrip()

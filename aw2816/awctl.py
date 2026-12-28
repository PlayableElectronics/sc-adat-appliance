#!/usr/bin/env python3
"""awctl: control a Yamaha AW2816 over MIDI.

Examples:
  awctl.py status
  awctl.py fader in1 -10          awctl.py fader st 0         awctl.py fader in3 off
  awctl.py on in2 off             awctl.py pan in1 -8         awctl.py route in1 bus1 on
  awctl.py send in1 aux5 -6 --on  awctl.py fade in1 2.5       awctl.py group in1 fader A
  awctl.py slot 1 bus1            awctl.py insrc 1 slot1      awctl.py omni 3 aux3
  awctl.py fx 1                   awctl.py fx 1 load "reverb hall"
  awctl.py fx 1 set "rev time" 2.5                            awctl.py fx 2 set mix 60
  awctl.py scene recall 3         awctl.py key HOME           awctl.py key AUX5 F2
  awctl.py snapshot before.json   awctl.py restore before.json
  awctl.py read 1334 8            awctl.py types
Recorder (also while a score's bridge runs; each waits until the AW has done it):
  awctl.py play [SECS]   stop   locate SECS   arm 1-8|none   record 9,10 [SECS]   punchin   punchout   mark
  awctl.py punch 12.5 16 9 [--mmc] [--rehearse]     re-record track 9 from 12.5 s to 16 s
  awctl.py undotake      redotake
External effects, screen, anything else:
  awctl.py extfx 3 --returns 7,8 [--omni 3] [--level 0]
  awctl.py screen [NAME]          awctl.py overview           awctl.py do '["/aw/recin", 9, "BUS8"]' ...
Device: --dev or $AW_MIDI (default: the MidiLink, found by name); MIDI channel: --channel (default 1).
"""
import argparse, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import awcam, awcmd, awlib
from awlib import AW, AWError, Mixer, RawMidi


def onoff(s):
    if s is None: return None
    v = str(s).lower()
    if v in ('on', '1', 'true', 'yes'): return True
    if v in ('off', '0', 'false', 'no'): return False
    raise AWError('expected on/off, got %r' % s)


def level(s):
    """'-10' / '-10db' -> dB; 'off'/'-inf' -> None (fader 0); 'raw:90' -> raw."""
    if s is None: return {}
    v = str(s).lower().replace('db', '')
    if v.startswith('raw:'): return {'raw': int(v[4:])}
    if v in ('off', '-inf'): return {'raw': 0}
    return {'db': float(v)}


def run(m, a):
    c = a.cmd
    if c == 'status':
        out = {'title': m.title(), 'inputs': {}, 'fx': [m.fx_info(1), m.fx_info(2)]}
        for i in range(1, 9):
            ch = 'in%d' % i
            out['inputs'][ch] = {'fader_db': m.fader(ch)['db'], 'on': m.on(ch), 'pan': m.pan(ch),
                                 'source': m.input_source(i)}
        out['stereo_db'] = m.fader('st')['db']
        out['slot_out'] = [m.slot_out(i) for i in range(1, 9)]
        return out
    if c == 'fader': return m.fader(a.ch, **level(a.value))
    if c == 'on': return m.on(a.ch, onoff(a.state))
    if c == 'pan': return m.pan(a.ch, a.value)
    if c == 'send':
        aux = int(str(a.aux).lower().replace('aux', ''))
        return m.send(a.ch, aux, **level(a.value), on=a.on, post=a.post)
    if c == 'route': return m.route(a.ch, a.dest, onoff(a.state))
    if c in ('phase', 'eqon', 'dynon', 'delayon'):
        f = {'phase': m.phase, 'eqon': m.eq_on, 'dynon': m.dyn_on, 'delayon': m.delay_on}[c]
        return f(a.ch, onoff(a.state))
    if c == 'eq': return m.eq(a.ch, a.band, f=a.f, q=a.q, gain_db=a.gain, type=a.type, filt=a.filt)
    if c == 'fade': return m.fade(a.ch, a.seconds)
    if c == 'group': return m.group(a.ch, a.kind, a.letter)
    if c == 'insrc': return m.input_source(a.n, a.src)
    if c == 'slot': return m.slot_out(a.n, a.src)
    if c == 'omni': return m.omni_out(a.n, a.src)
    if c == 'recin': return m.rec_input(a.n, a.src)
    if c == 'fxin': return m.effect_input(a.n, a.src)
    if c == 'fx':
        if a.action is None: return m.fx_info(a.fx)
        if a.action == 'load': return m.fx_load(a.fx, a.args[0])
        if a.action == 'get': return m.fx_param(a.fx, a.args[0])
        if a.action == 'set':
            v = a.args[1]
            if str(v).lower().startswith('raw:'): return m.fx_param(a.fx, a.args[0], raw=int(v[4:]))
            try: v = float(v)
            except ValueError: pass
            return m.fx_param(a.fx, a.args[0], v)
        raise AWError('fx action is load, get or set')
    if c == 'scene':
        if a.action == 'recall': m.scene_recall(a.n); return 'recalled %d' % a.n
        if a.action == 'store':
            if not a.yes: raise AWError('scene store overwrites scene memory: add --yes')
            m.scene_store(a.n); return 'stored %d' % a.n
    if c == 'key':
        for k in a.keys:
            if k.upper() not in awlib.KEYS: raise AWError('unknown key %s (see: awctl.py keys)' % k)
        for k in a.keys: m.aw.key(k)
        return 'pressed ' + ' '.join(a.keys)
    if c == 'keys': return sorted(awlib.KEYS)
    if c == 'types': return ['%2d %-13s %s%s' % (i + 1, n, ', '.join(x[0] for x in awlib.layout(i)),
                                                 '  (effect 2 only)' if i == awlib.HQ_PITCH else '')
                             for i, (n, _) in enumerate(awlib.EFFECT_TYPES)]
    if c == 'snapshot':
        if os.path.exists(a.file): raise AWError('%s exists; not overwriting' % a.file)
        snap = m.aw.snapshot()
        with open(a.file, 'x') as f: json.dump({'edit_buffer': snap}, f)
        return 'saved %d bytes to %s' % (len(snap), a.file)
    if c == 'restore':
        with open(a.file) as f: snap = json.load(f)['edit_buffer']
        n = m.aw.restore(snap)
        return 'restored (%d bytes rewritten, verified)' % n
    if c == 'read': return m.aw.read(a.addr, a.n)
    if c == 'write':
        m.aw.write(a.addr, a.values, verify=True); return m.aw.read(a.addr, len(a.values))
    if c == 'setup': return m.aw.setup_dump()
    raise AWError('unknown command')


def session_commands(a):
    """The commands of an awcmd subcommand, or None for the older ones, which need the MIDI port themselves."""
    c = a.cmd
    at = [['/aw/locate', a.secs]] if getattr(a, 'secs', None) is not None else []
    simple = {'stop': [['/aw/stop'], ['/aw/arm', 'none']], 'punchin': [['/aw/punch/in']], 'punchout': [['/aw/punch/out']],
              'undotake': [['/aw/take/undo']], 'redotake': [['/aw/take/redo']], 'mark': [['/aw/mark']],
              'overview': [['/aw/status']], 'position': [['/aw/position']]}
    if c in simple: return simple[c]
    if c == 'play': return at + [['/aw/play']]
    if c == 'locate': return at
    if c == 'arm': return [['/aw/arm', a.tracks]]
    if c == 'record': return at + [['/aw/arm', a.tracks], ['/aw/record']]
    if c == 'punch':
        return [['/aw/punch', a.start, a.end, a.tracks, {'play': a.rehearse}] if a.mmc else
                ['/aw/autopunch', a.start, a.end, a.tracks, {'rehearse': a.rehearse}]]
    if c == 'extfx':
        opt = {'returns': [int(x) for x in a.returns.split(',') if x], 'level': a.level, **({'omni': a.omni} if a.omni else {})}
        return [['/aw/extfx', a.aux, opt]]
    if c == 'do': return [json.loads(x) for x in a.commands]
    return None


def parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--dev', default=None)
    p.add_argument('--channel', type=int, default=1)
    p.add_argument('--json', action='store_true', help='print JSON')
    s = p.add_subparsers(dest='cmd', required=True)
    s.add_parser('status')
    for name, extra in (('fader', 'value'), ('pan', 'value')):
        q = s.add_parser(name); q.add_argument('ch'); q.add_argument(extra, nargs='?')
    q = s.add_parser('on'); q.add_argument('ch'); q.add_argument('state', nargs='?')
    q = s.add_parser('send'); q.add_argument('ch'); q.add_argument('aux'); q.add_argument('value', nargs='?')
    g = q.add_mutually_exclusive_group(); g.add_argument('--on', dest='on', action='store_true', default=None)
    g.add_argument('--off', dest='on', action='store_false')
    g = q.add_mutually_exclusive_group(); g.add_argument('--post', dest='post', action='store_true', default=None)
    g.add_argument('--pre', dest='post', action='store_false')
    q = s.add_parser('route'); q.add_argument('ch'); q.add_argument('dest'); q.add_argument('state', nargs='?')
    for name in ('phase', 'eqon', 'dynon', 'delayon'):
        q = s.add_parser(name); q.add_argument('ch'); q.add_argument('state', nargs='?')
    q = s.add_parser('eq'); q.add_argument('ch'); q.add_argument('band', choices=['low', 'lmid', 'hmid', 'high'])
    q.add_argument('--q', type=float, help='10 .. 0.1'); q.add_argument('--f', type=float, help='Hz')
    q.add_argument('--gain', type=float, help='dB'); q.add_argument('--type', help='low: PEAK/L.SHELF/HPF, high: PEAK/H.SHELF/LPF')
    q.add_argument('--on', dest='filt', action='store_true', default=None); q.add_argument('--off', dest='filt', action='store_false')
    q = s.add_parser('fade'); q.add_argument('ch'); q.add_argument('seconds', nargs='?', type=float)
    q = s.add_parser('group'); q.add_argument('ch'); q.add_argument('kind', choices=['fader', 'mute'])
    q.add_argument('letter', nargs='?')
    for name in ('insrc', 'slot', 'omni', 'recin', 'fxin'):
        q = s.add_parser(name); q.add_argument('n', type=int); q.add_argument('src', nargs='?')
    q = s.add_parser('fx'); q.add_argument('fx', type=int, choices=[1, 2])
    q.add_argument('action', nargs='?', choices=['load', 'get', 'set']); q.add_argument('args', nargs='*')
    q = s.add_parser('scene'); q.add_argument('action', choices=['recall', 'store']); q.add_argument('n', type=int)
    q.add_argument('--yes', action='store_true')
    q = s.add_parser('key'); q.add_argument('keys', nargs='+')
    for name in ('stop', 'punchin', 'punchout', 'undotake', 'redotake', 'mark', 'overview', 'position'): s.add_parser(name)
    q = s.add_parser('play'); q.add_argument('secs', nargs='?', type=float)
    q = s.add_parser('locate'); q.add_argument('secs', type=float)
    q = s.add_parser('arm'); q.add_argument('tracks')
    q = s.add_parser('record'); q.add_argument('tracks'); q.add_argument('secs', nargs='?', type=float)
    q = s.add_parser('punch'); q.add_argument('start', type=float); q.add_argument('end', type=float); q.add_argument('tracks')
    q.add_argument('--mmc', action='store_true', help='timed from here instead of the AW\'s auto punch'); q.add_argument('--rehearse', action='store_true')
    q = s.add_parser('extfx'); q.add_argument('aux', type=int); q.add_argument('--returns', default='')
    q.add_argument('--omni', type=int); q.add_argument('--level', type=float, default=0)
    q = s.add_parser('screen'); q.add_argument('name', nargs='?', default='screen')
    q = s.add_parser('do'); q.add_argument('commands', nargs='+', help='JSON lists (awcmd.py)')
    s.add_parser('keys'); s.add_parser('types'); s.add_parser('setup')
    for name in ('snapshot', 'restore'):
        q = s.add_parser(name); q.add_argument('file')
    q = s.add_parser('read'); q.add_argument('addr', type=int); q.add_argument('n', type=int)
    q = s.add_parser('write'); q.add_argument('addr', type=int); q.add_argument('values', type=int, nargs='+')
    return p


def main(argv=None, port=None):
    a = parser().parse_args(argv)
    try:
        if a.cmd in ('keys', 'types'):
            out = run(None, a)
        elif a.cmd == 'screen':
            out = awcam.shot(a.name, 'held')
        elif session_commands(a) is not None:
            if port: raise AWError('needs a session')
            with awcmd.Session(a.dev) as ses:
                out = ses.do(session_commands(a), timeout=600)
            out = out[0] if len(out) == 1 else [json.dumps(x) if isinstance(x, (dict, list)) else x for x in out]
        else:
            m = Mixer(AW(port or RawMidi(a.dev), channel=a.channel))
            out = run(m, a)
    except (AWError, awcam.CamError) as e:
        print('awctl: %s' % e, file=sys.stderr); return 1
    if a.json or not isinstance(out, (str, list)):
        print(json.dumps(out, indent=None if a.json else 1))
    elif isinstance(out, list):
        print('\n'.join(map(str, out)))
    else:
        print(out)
    return 0


if __name__ == '__main__':
    sys.exit(main())

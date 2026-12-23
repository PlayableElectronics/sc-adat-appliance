#!/usr/bin/env python3
"""awmcp: an MCP server for the Yamaha AW2816 (stdio, standard library only). Start it with `./lab aw mcp`.

Register it for Claude Code:   claude mcp add --scope user aw2816 -- <repo>/lab aw mcp
Each call opens the AW's MIDI port, works and closes it, or goes through a running awbridge.py. Nothing is held between
calls, so scores and scripts can run at any time."""
import base64, json, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import awcam, awcmd, awlib, awosc
from awlib import AWError

STATE = os.path.join(os.environ.get('XDG_STATE_HOME', os.path.expanduser('~/.local/state')), 'aw2816')
CH = 'in1-8, mon1-16 (the recorder tracks), rtn1-2 (effect returns), st, aux1-6, bus1-8'
num, text, flag = {'type': 'number'}, {'type': 'string'}, {'type': 'boolean'}
obj = lambda d=None: {'type': 'object', **({'description': d} if d else {})}
def arr(items, d=None): return {'type': 'array', 'items': items, **({'description': d} if d else {})}
def say(t, d): return {**t, 'description': d}


def do(*cmds, timeout=60):
    with awcmd.Session() as s: return s.do([list(c) for c in cmds], timeout)


def photo():
    with open(awcam.shot('mcp', 'held'), 'rb') as f:
        return {'type': 'image', 'data': base64.b64encode(f.read()).decode(), 'mimeType': 'image/jpeg'}


def t_status(a):
    st, pos = do(['/aw/status'], ['/aw/position'])
    with awcmd.Session() as s: via = s.via
    if a.get('section'): st = {a['section']: st[a['section']]}
    return {'connection': via, 'transport': pos, **st}


def t_channel(a):
    c = a.pop('channel')
    if c.lower()[:3] in ('aux', 'bus', 'rtn') or c.lower() == 'st':
        if set(a) - {'db', 'on', 'route', 'sends'}: raise AWError('%s takes db, on, route and sends' % c)
    return do(['/aw/channel', c, a])[0]


def t_fx(a):
    n, cmds = int(a['fx']), []
    if 'load' in a: cmds.append(['/aw/fx/load', n, a['load']])
    cmds += [['/aw/fx/param', n, k, v] for k, v in a.get('params', {}).items()]
    if 'mix' in a: cmds.append(['/aw/fx/param', n, 'mix', a['mix']])
    if 'bypass' in a: cmds.append(['/aw/fx/bypass', n, int(a['bypass'])])
    return json.loads(do(*cmds, ['/aw/fx', n])[-1])


def quiet():
    """No camera work beside a take: it uses most of a CPU core on the machine that plays the audio."""
    if awcam.running(): awcam.stop()


def t_transport(a):
    act = a['action']; cmds = []
    if act in ('record', 'punch_in'): quiet()
    if act in ('play', 'record') and 'seconds' in a: cmds.append(['/aw/locate', a['seconds']])
    if act == 'record':
        if not a.get('tracks'): raise AWError('record: name the tracks')
        cmds.append(['/aw/arm', a['tracks']])
    if act == 'locate': cmds.append(['/aw/locate', a.get('seconds', 0)])
    elif act == 'arm': cmds.append(['/aw/arm', a.get('tracks', 'none')])
    elif act == 'position': cmds.append(['/aw/position'])
    elif act == 'stop': cmds += [['/aw/stop'], ['/aw/arm', 'none']] if a.get('disarm', True) else [['/aw/stop']]
    else: cmds.append([{'play': '/aw/play', 'record': '/aw/record', 'punch_in': '/aw/punch/in', 'punch_out': '/aw/punch/out',
                        'mark': '/aw/mark', 'undo_take': '/aw/take/undo', 'redo_take': '/aw/take/redo'}[act]])
    return do(*cmds)


def t_punch(a):
    opt = {k: a[k] for k in ('pre', 'post') if k in a}
    secs = float(a['end']) - float(a['start']); quiet()
    if a.get('mode', 'auto') == 'auto': c = ['/aw/autopunch', a['start'], a['end'], a['tracks'], {'rehearse': bool(a.get('rehearse'))}]
    else: c = ['/aw/punch', a['start'], a['end'], a['tracks'], {**opt, 'play': bool(a.get('rehearse'))}]
    return do(c, timeout=secs + 120)[0]


def t_ext(a):
    os.makedirs(STATE, exist_ok=True)
    aux = int(a['aux']); keep = os.path.join(STATE, 'extfx-%d.json' % aux)
    if a.get('off'):
        if not os.path.exists(keep): raise AWError('AUX %d has no external effect set up from here' % aux)
        with open(keep) as f: before = json.load(f)
        do(['/aw/extfx/off', before]); os.remove(keep)
        return 'AUX %d: what was there before is back' % aux
    if os.path.exists(keep): raise AWError('AUX %d already has an external effect: call with off=true first' % aux)
    opt = {k: a[k] for k in ('omni', 'returns', 'level', 'master', 'pan') if k in a}
    before = do(['/aw/extfx', aux, opt])[0]
    with open(keep, 'w') as f: json.dump(before, f)
    if a.get('sends'): do(*[['/aw/channel', c, {'sends': {str(aux): db}}] for c, db in a['sends'].items()])
    return {'aux': aux, 'omni_out': before['omni'], 'returns': ['in' + n for n in before['inputs']], 'replaced': before,
            'next': 'open sends with aw_channel: sends {"%d": dB}' % aux}


def t_keys(a):
    do(*([['/aw/chord', a['hold'], k] for k in a['keys']] if a.get('hold') else [['/aw/key'] + a['keys']]))
    if a.get('wait'): time.sleep(min(30, float(a['wait'])))
    return photo() if a.get('photo', True) else 'pressed ' + ' '.join(a['keys'])


def t_save(a):
    """Two steps with a look in between: the box must say Will Save Current Song."""
    if a['step'] == 'open':
        do(['/aw/stop'], ['/aw/key', 'METER'], ['/aw/chord', 'SHIFT', 'SONG'])      # opens the list with the cursor on SAVE
        time.sleep(5.5)                                                            # leaving the mixer takes 4.5 s
        try: do(['/aw/locate', 0])                       # the Song List page ignores MMC: an answer means it isn't open
        except AWError: pass
        else: raise AWError('the Song List page did not open; ENTER not pressed (on METER it would arm track 1). Try again')
        do(['/aw/key', 'ENTER']); time.sleep(.5)
        return [photo(), {'type': 'text', 'text': 'If the box says "Will Save Current Song", call step=confirm. Else step=cancel.'}]
    if a['step'] == 'confirm':
        do(['/aw/key', 'RIGHT', 'ENTER']); time.sleep(10); p = photo()
        do(['/aw/key', 'METER'])                                    # the Song List page ignores MMC: leave it
        return [p, {'type': 'text', 'text': 'Check the new time in SAVED AT. The AW is back on METER.'}]
    do(['/aw/key', 'CANCEL', 'METER']); return photo()


def t_snapshot(a):
    path = os.path.expanduser(a['file'])
    if a['action'] == 'save':
        if os.path.exists(path): raise AWError('%s exists; not overwriting' % path)
        snap = do(['/aw/snapshot'])[0]
        with open(path, 'x') as f: json.dump({'edit_buffer': snap}, f)
        return 'saved the mix (%d bytes) to %s' % (len(snap), path)
    with open(path) as f: snap = json.load(f)['edit_buffer']
    return do(['/aw/restore', snap])[0]


def t_command(a): return do(*a['commands'], timeout=float(a.get('timeout', 60)))


def t_undo(a):
    import io, awpanel
    from contextlib import redirect_stdout
    out = io.StringIO()
    with redirect_stdout(out): awpanel.main([str(a.get('what', '1'))] + (['--list'] if a.get('list') else []))
    return out.getvalue().strip()


TOOLS = [
    ('aw_status', 'The whole mix in real units: every channel, sends, masters, both effects, patching, transport.', t_status,
     {'section': {**text, 'enum': ['inputs', 'tracks', 'returns', 'masters', 'fx', 'omni_out', 'slot_out'], 'description': 'only this part'}}, [], 'read'),
    ('aw_channel', 'Set one channel; every value is read back. Channels: %s.' % CH, t_channel,
     {'channel': text, 'db': {'type': ['number', 'null'], 'description': 'fader dB, null = off (masters top out at 0)'}, 'on': flag,
      'pan': say(num, '-16..16'), 'sends': obj('AUX 1-6 -> dB (null = send off), e.g. {"3": -10}'),
      'route': obj('"st" or "bus1".."bus8" -> true/false (inputs; returns to buses)'),
      'eq': obj('band low|lmid|hmid|high -> {f, q, gain_db, type, filt}; low: PEAK/L.SHELF/HPF, high: PEAK/H.SHELF/LPF; switches EQ on'),
      'dyn': obj('{type: COMP|GATE|DUCKING|EXPAND, threshold, ratio, attack, release, knee, gain, range, hold, decay, key}; switches it on'),
      'eq_on': flag, 'dyn_on': flag}, ['channel'], 'write'),
    ('aw_fx', 'The internal effects 1 (AUX 5) and 2 (AUX 6): read, load a type, set parameters in real units.', t_fx,
     {'fx': {'type': 'integer', 'enum': [1, 2]}, 'load': say(text, 'e.g. "Reverb Hall", "Stereo Delay"'),
      'params': obj('e.g. {"rev time": 2.5}'), 'mix': num, 'bypass': flag}, ['fx'], 'write'),
    ('aw_ext_fx', 'Hook up an outboard effect: AUX 1-4 -> OMNI OUT jack -> box -> one or two analog inputs, returned to the '
     'stereo mix. off=true puts back what it replaced. The return inputs stop taking their ADAT source meanwhile.', t_ext,
     {'aux': {'type': 'integer', 'minimum': 1, 'maximum': 4}, 'omni': say(num, 'OMNI OUT 1-4 (default: same number; 1-2 normally carry the stereo mix)'),
      'returns': arr(num, 'input jacks 1-8'), 'level': say(num, 'return fader dB'), 'master': say(num, 'AUX master dB'),
      'pan': num, 'sends': obj('channel -> dB, e.g. {"mon3": -10}'), 'off': flag}, ['aux'], 'write'),
    ('aw_transport', 'The recorder. Every action waits for the AW to confirm. record arms `tracks` first and replaces what is on '
     'them. stop also disarms. undo_take/redo_take: the last recording.', t_transport,
     {'action': {**text, 'enum': ['play', 'stop', 'record', 'locate', 'arm', 'punch_in', 'punch_out', 'mark', 'undo_take', 'redo_take', 'position']},
      'seconds': say(num, 'locate here first'), 'tracks': say(text, '"1-8", "9,12", "none"'), 'disarm': flag}, ['action'], 'record'),
    ('aw_punch', 'Re-record a passage: start and end in seconds. mode auto = the AW places the edges (its In/Out points are '
     'overwritten); mmc = timed from here, with pre/post seconds. rehearse=true records nothing.', t_punch,
     {'start': num, 'end': num, 'tracks': text, 'mode': {**text, 'enum': ['auto', 'mmc']}, 'rehearse': flag, 'pre': num, 'post': num},
     ['start', 'end', 'tracks'], 'record'),
    ('aw_screen', 'A photo of the AW screen (webcam). The blinking cursor is always visible (thick outline).', lambda a: photo(), {}, [], 'read'),
    ('aw_keys', 'Press panel keys in order, then photograph the screen. Look before pressing ENTER on anything you have not '
     'seen. Never change the MIDI pages. Keys: ' + ' '.join(sorted(awlib.KEYS)), t_keys,
     {'keys': arr(text), 'hold': say(text, 'hold this key meanwhile, e.g. SET'), 'photo': flag, 'wait': say(num, 'seconds before the photo')}, ['keys'], 'write'),
    ('aw_save_song', 'Save the current song: step open shows the box, confirm saves, cancel leaves. Save after every take.', t_save,
     {'step': {**text, 'enum': ['open', 'confirm', 'cancel']}}, ['step'], 'write'),
    ('aw_scene_recall', 'Recall scene 0-96 (replaces the current mix).', lambda a: do(['/aw/scene/recall', int(a['scene'])])[0],
     {'scene': {'type': 'integer'}}, ['scene'], 'record'),
    ('aw_snapshot', 'Save the current mix to a file, or restore one exactly.', t_snapshot,
     {'action': {**text, 'enum': ['save', 'restore']}, 'file': text}, ['action', 'file'], 'write'),
    ('aw_undo_panel', 'Take back moves made by hand on the panel (logged while a score bridge ran): "3" = last three, "play" = the '
     'last play. list=true only shows them.', t_undo, {'what': text, 'list': flag}, [], 'write'),
    ('aw_command', 'Raw commands, for what the other tools lack, e.g. ["/aw/recin", 9, "BUS8"], ["/aw/insrc", 1, "AD1"], ["/aw/omni", 3, "BUS1"], '
     '["/aw/slot", 3, "RDR3"], ["/aw/fade", "in1", 2.5], ["/aw/phase", "in1", 1]. Slot outs can cause feedback: an AW path back '
     'to RME input 1 loops. Known: ' + ' '.join(sorted(set(awosc.HANDLERS) | set(awcmd.TRANSPORT) | set(awcmd.MEMORY))), t_command,
     {'commands': arr({'type': 'array'}), 'timeout': num}, ['commands'], 'record'),
]
BY_NAME = {t[0]: t for t in TOOLS}
HINTS = {'read': {'readOnlyHint': True}, 'write': {'readOnlyHint': False, 'destructiveHint': False}, 'record': {'readOnlyHint': False, 'destructiveHint': True}}
ABOUT = ('Drives a Yamaha AW2816 mixer/recorder. Levels in dB, times in seconds. Rules: record only on tracks the user named; '
         'save the song after a take; no memory changes while recording (each delays the AW\'s MIDI clock ~20 ms); never '
         'change its MIDI setup pages; the user\'s ears decide levels.')


def tool_list():
    return [{'name': n, 'description': d, 'annotations': HINTS[k],
             'inputSchema': {'type': 'object', 'properties': p, 'required': req, 'additionalProperties': False}}
            for n, d, _, p, req, k in TOOLS]


def call(name, args):
    if name not in BY_NAME: raise KeyError(name)
    _, _, fn, props, req, _ = BY_NAME[name]
    try:
        bad, missing = set(args) - set(props), set(req) - set(args)
        if bad or missing: raise AWError('; '.join(filter(None, [bad and 'unknown: ' + ', '.join(sorted(bad)), missing and 'missing: ' + ', '.join(sorted(missing))])))
        r = fn(dict(args))
        if isinstance(r, dict) and r.get('type') == 'image': r = [r]
        if not (isinstance(r, list) and r and isinstance(r[0], dict) and r[0].get('type') == 'image'):
            r = [{'type': 'text', 'text': r if isinstance(r, str) else json.dumps(r)}]
        return {'content': r}
    except (AWError, awcam.CamError, OSError, ValueError, KeyError, TypeError) as e:
        return {'content': [{'type': 'text', 'text': '%s: %s' % (type(e).__name__, e)}], 'isError': True}


def handle(m):
    """One JSON-RPC message -> the reply, or None."""
    i, method, p = m.get('id'), m.get('method'), m.get('params') or {}
    if i is None: return None                                                  # notifications
    ok = lambda r: {'jsonrpc': '2.0', 'id': i, 'result': r}
    if method == 'initialize':
        return ok({'protocolVersion': p.get('protocolVersion', '2025-06-18'), 'capabilities': {'tools': {}},
                   'serverInfo': {'name': 'aw2816', 'version': '1.0'}, 'instructions': ABOUT})
    if method == 'ping': return ok({})
    if method == 'tools/list': return ok({'tools': tool_list()})
    if method == 'tools/call':
        try: return ok(call(p.get('name'), p.get('arguments') or {}))
        except KeyError: return {'jsonrpc': '2.0', 'id': i, 'error': {'code': -32602, 'message': 'unknown tool %s' % p.get('name')}}
    return {'jsonrpc': '2.0', 'id': i, 'error': {'code': -32601, 'message': 'unknown method %s' % method}}


def main():
    out, sys.stdout = sys.stdout, sys.stderr                                   # stdout carries the protocol only
    for line in sys.stdin:
        if not line.strip(): continue
        try: r = handle(json.loads(line))
        except ValueError: r = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'not JSON'}}
        if r: out.write(json.dumps(r) + '\n'); out.flush()


if __name__ == '__main__':
    main()

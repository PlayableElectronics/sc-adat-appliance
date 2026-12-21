"""awsurface.py: the AW2816's REMOTE B layer as a control surface (faders 1-8 and their ON keys).

The AW sends REMOTE B moves on MIDI channels 9-16 (awlib.decode_tx turns them into ('remote', strip, kind, value)).
A Surface passes them on to any of:

- the appliance mixer (OSC /mixer/set to mixerctl, default 127.0.0.1:57120):
  fader N -> groupLevel{N-1} as amplitude on the AW's channel-fader curve (raw 101 = 0 dB = 1.0, top = +6 dB = 2.0),
  ON N    -> group{N-1}Mute;
- a score (the ALSA port "AW Surface", read in Rustel with midin('AW Surface')):
  fader N -> CC N on channel 1 (0-127), ON N -> CC 10+N on channel 1 (0 or 127).

The ON keys were programmed with LEARN to send CC 80 on the strip's channel, value 127 on every press (the value
byte is fixed unless it's set to SW with the data wheel). So every message is a press and toggles the key: before
the first press a key is off, the first press mutes the group or turns the score's awOn(n) to 1. The keys are set
to LATCH, so their lights match as long as they're all off when the bridge starts.
"""
import socket
import awlib, awosc

SCORE_ON_CC = 10


def fader_amp(raw):
    db = awlib.fader_to_db(int(raw))
    return 0.0 if db is None else round(min(2.0, 10 ** (db / 20)), 4)


class Surface:
    def __init__(self, mixer=None, seq=None, log=None):
        """mixer: (host, port) of mixerctl or None. seq: an alsaseq.SeqPort (or anything with send(bytes)) or None."""
        self.mixer, self.seq, self.log = mixer, seq, log
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM) if mixer else None
        self.state = {}                                  # (strip, kind) -> last value; ON keys: toggled state

    def handle(self, strip, kind, value):
        if not 1 <= strip <= 8: return
        if kind == 'on': value = int(not self.state.get((strip, 'on'), 0))      # a press toggles
        self.state[(strip, kind)] = value
        if self.sock:
            key, v = (('groupLevel%d' % (strip - 1), fader_amp(value)) if kind == 'fader'
                      else ('group%dMute' % (strip - 1), float(value)))
            self.sock.sendto(awosc.osc_encode('/mixer/set', key, float(v)), self.mixer)
            if self.log: self.log('mixer %s = %s' % (key, v))
        if self.seq:
            cc, v = (strip, int(value)) if kind == 'fader' else (SCORE_ON_CC + strip, 127 if value else 0)
            self.seq.send(bytes([0xB0, cc, v]))

    def feed(self, changes):
        """The output of awlib.decode_tx; returns the changes that weren't remote moves."""
        rest = []
        for c in changes or ():
            if c[0] == 'remote': self.handle(*c[1:])
            else: rest.append(c)
        return rest


def parse_hostport(text, default_port=57120):
    host, _, port = text.rpartition(':') if ':' in text else (text, '', default_port)
    return host or '127.0.0.1', int(port)

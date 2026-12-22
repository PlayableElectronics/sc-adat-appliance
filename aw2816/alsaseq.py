"""alsaseq.py: a named ALSA sequencer output port, through libasound with ctypes (no extra packages).

Other programs (Rustel's midin('AW Surface'), aseqdump -p 'AW Surface') subscribe to it like to any MIDI device.
"""
import ctypes, ctypes.util, threading

_EV = 28                    # sizeof(snd_seq_event_t)
_QUEUE_DIRECT, _SUBSCRIBERS, _UNKNOWN = 253, 254, 253


class SeqPort:
    def __init__(self, name='AW Surface'):
        lib = ctypes.CDLL(ctypes.util.find_library('asound') or 'libasound.so.2'); self.lib = lib
        self.seq = ctypes.c_void_p()
        if lib.snd_seq_open(ctypes.byref(self.seq), b'default', 1, 0) < 0:        # SND_SEQ_OPEN_OUTPUT
            raise OSError('cannot open the ALSA sequencer')
        lib.snd_seq_set_client_name(self.seq, name.encode())
        caps = 1 | 32                                    # CAP_READ | CAP_SUBS_READ
        kind = 2 | (1 << 20)                             # TYPE_MIDI_GENERIC | TYPE_APPLICATION
        self.port = lib.snd_seq_create_simple_port(self.seq, name.encode(), caps, kind)
        if self.port < 0: raise OSError('cannot create ALSA port %r' % name)
        self.client = lib.snd_seq_client_id(self.seq)
        self.enc = ctypes.c_void_p()
        if lib.snd_midi_event_new(64, ctypes.byref(self.enc)) < 0: raise OSError('cannot make a MIDI encoder')
        self.ev = ctypes.create_string_buffer(_EV)
        self.lock = threading.Lock()                     # the clock and the surface send from different threads

    def send(self, data):
        """Raw MIDI bytes (complete channel messages) to every subscriber, at once."""
        with self.lock: self._send(data)

    def _send(self, data):
        lib, ev = self.lib, self.ev
        lib.snd_midi_event_reset_encode(self.enc)
        for b in bytes(data):
            if lib.snd_midi_event_encode_byte(self.enc, b, ev) == 1:
                ev[3] = bytes([_QUEUE_DIRECT])
                ev[12] = bytes([self.client & 255]); ev[13] = bytes([self.port & 255])     # source
                ev[14] = bytes([_SUBSCRIBERS]); ev[15] = bytes([_UNKNOWN])                  # dest
                lib.snd_seq_event_output_direct(self.seq, ev)
                ctypes.memset(ev, 0, _EV)

    def close(self):
        self.lib.snd_midi_event_free(self.enc); self.lib.snd_seq_close(self.seq)

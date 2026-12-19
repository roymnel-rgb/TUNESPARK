"""Plug-and-play MIDI keyboards on Linux.

Talks to ALSA's sequencer through ctypes (libasound is on every desktop Linux
system), so nothing extra has to be installed. USB keyboards such as Yamaha's
appear automatically; PipeWire and PulseAudio setups expose them the same way.

`AlsaSeq` does the raw I/O.  `MidiManager` is the friendly Qt layer: it finds
your keyboard, reconnects after you unplug it, and emits simple signals.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import time
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal

# ALSA constants
_OPEN_INPUT, _NONBLOCK = 2, 1
_CAP_READ, _CAP_WRITE, _CAP_SUBS_READ, _CAP_SUBS_WRITE, _CAP_NO_EXPORT = 1, 2, 32, 64, 128
_TYPE_MIDI_GENERIC, _TYPE_APPLICATION = 2, 1 << 20
_EV_NOTEON, _EV_NOTEOFF, _EV_CONTROLLER = 6, 7, 10
_ENOSPC = -28

# Keyboards send the "main voice" on channels 1-8. Channels 9-16 carry drums and
# auto-accompaniment on many Yamaha models, so we ignore those.
LAST_CHANNEL = 7


@dataclass(frozen=True)
class PortInfo:
    client: int
    port: int
    client_name: str
    port_name: str

    @property
    def id(self) -> str:
        return f"{self.client}:{self.port}"

    @property
    def label(self) -> str:
        if self.port_name and self.port_name != self.client_name:
            return f"{self.client_name} – {self.port_name}"
        return self.client_name


@dataclass(frozen=True)
class MidiMsg:
    kind: str          # "on" | "off" | "pedal"
    channel: int
    note: int = 0
    velocity: int = 0
    value: int = 0     # pedal: 0..127
    t: float = 0.0     # time.monotonic() when we read it


class _Event(ctypes.Structure):
    """snd_seq_event_t (28 bytes)."""
    _fields_ = [("type", ctypes.c_ubyte), ("flags", ctypes.c_ubyte), ("tag", ctypes.c_ubyte),
                ("queue", ctypes.c_ubyte), ("time_a", ctypes.c_uint), ("time_b", ctypes.c_uint),
                ("src_client", ctypes.c_ubyte), ("src_port", ctypes.c_ubyte),
                ("dst_client", ctypes.c_ubyte), ("dst_port", ctypes.c_ubyte),
                ("data", ctypes.c_ubyte * 12)]


def decode_event(ev: _Event, t: float) -> MidiMsg | None:
    d = ev.data
    if ev.type in (_EV_NOTEON, _EV_NOTEOFF):
        ch, note, vel = d[0], d[1], d[2]
        if ev.type == _EV_NOTEOFF or vel == 0:
            return MidiMsg("off", ch, note, 0, 0, t)
        return MidiMsg("on", ch, note, vel, 0, t)
    if ev.type == _EV_CONTROLLER:
        param = int.from_bytes(bytes(d[4:8]), "little")
        value = int.from_bytes(bytes(d[8:12]), "little", signed=True)
        if param == 64:
            return MidiMsg("pedal", d[0], 0, 0, max(0, min(127, value)), t)
    return None


class AlsaSeq:
    """Minimal ALSA sequencer input client."""

    def __init__(self, lib=None):
        if lib is None:
            name = ctypes.util.find_library("asound") or "libasound.so.2"
            lib = ctypes.CDLL(name)          # OSError if ALSA isn't installed
        self.lib = lib
        self._declare()
        self.seq = ctypes.c_void_p()
        rc = lib.snd_seq_open(ctypes.byref(self.seq), b"default", _OPEN_INPUT, _NONBLOCK)
        if rc < 0:
            raise OSError(self._err(rc))
        lib.snd_seq_set_client_name(self.seq, b"TuneSpark")
        self.me = lib.snd_seq_client_id(self.seq)
        self.port = lib.snd_seq_create_simple_port(
            self.seq, b"Keyboard in", _CAP_WRITE | _CAP_SUBS_WRITE, _TYPE_MIDI_GENERIC | _TYPE_APPLICATION)
        if self.port < 0:
            raise OSError(self._err(self.port))
        self.connected: PortInfo | None = None

    def _declare(self):
        L, vp, ci, cp = self.lib, ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p
        sig = {
            "snd_seq_open": (ci, [ctypes.POINTER(vp), cp, ci, ci]),
            "snd_seq_close": (ci, [vp]),
            "snd_seq_set_client_name": (ci, [vp, cp]),
            "snd_seq_client_id": (ci, [vp]),
            "snd_seq_create_simple_port": (ci, [vp, cp, ctypes.c_uint, ctypes.c_uint]),
            "snd_seq_connect_from": (ci, [vp, ci, ci, ci]),
            "snd_seq_disconnect_from": (ci, [vp, ci, ci, ci]),
            "snd_seq_client_info_sizeof": (ctypes.c_size_t, []),
            "snd_seq_port_info_sizeof": (ctypes.c_size_t, []),
            "snd_seq_client_info_set_client": (None, [vp, ci]),
            "snd_seq_client_info_get_client": (ci, [vp]),
            "snd_seq_client_info_get_name": (cp, [vp]),
            "snd_seq_query_next_client": (ci, [vp, vp]),
            "snd_seq_port_info_set_client": (None, [vp, ci]),
            "snd_seq_port_info_set_port": (None, [vp, ci]),
            "snd_seq_port_info_get_port": (ci, [vp]),
            "snd_seq_port_info_get_name": (cp, [vp]),
            "snd_seq_port_info_get_capability": (ctypes.c_uint, [vp]),
            "snd_seq_query_next_port": (ci, [vp, vp]),
            "snd_seq_event_input": (ci, [vp, ctypes.POINTER(ctypes.POINTER(_Event))]),
            "snd_strerror": (cp, [ci]),
        }
        for name, (res, args) in sig.items():
            fn = getattr(L, name)
            fn.restype, fn.argtypes = res, args

    def _err(self, rc: int) -> str:
        try:
            return (self.lib.snd_strerror(rc) or b"").decode(errors="replace")
        except Exception:
            return f"ALSA error {rc}"

    # ------------------------------------------------------------- ports
    def ports(self) -> list[PortInfo]:
        L = self.lib
        ci = ctypes.create_string_buffer(L.snd_seq_client_info_sizeof())
        pi = ctypes.create_string_buffer(L.snd_seq_port_info_sizeof())
        out: list[PortInfo] = []
        L.snd_seq_client_info_set_client(ci, -1)
        while L.snd_seq_query_next_client(self.seq, ci) >= 0:
            c = L.snd_seq_client_info_get_client(ci)
            cname = (L.snd_seq_client_info_get_name(ci) or b"").decode(errors="replace")
            if c in (0, self.me) or cname.startswith("Midi Through"):
                continue
            L.snd_seq_port_info_set_client(pi, c)
            L.snd_seq_port_info_set_port(pi, -1)
            while L.snd_seq_query_next_port(self.seq, pi) >= 0:
                caps = L.snd_seq_port_info_get_capability(pi)
                if (caps & (_CAP_READ | _CAP_SUBS_READ)) != (_CAP_READ | _CAP_SUBS_READ) or caps & _CAP_NO_EXPORT:
                    continue
                pname = (L.snd_seq_port_info_get_name(pi) or b"").decode(errors="replace")
                out.append(PortInfo(c, L.snd_seq_port_info_get_port(pi), cname, pname))
        return out

    def connect(self, p: PortInfo) -> bool:
        self.disconnect()
        if self.lib.snd_seq_connect_from(self.seq, self.port, p.client, p.port) < 0:
            return False
        self.connected = p
        return True

    def disconnect(self):
        if self.connected:
            self.lib.snd_seq_disconnect_from(self.seq, self.port, self.connected.client, self.connected.port)
            self.connected = None

    # ------------------------------------------------------------- events
    def read(self) -> list[MidiMsg]:
        out: list[MidiMsg] = []
        now = time.monotonic()
        for _ in range(512):
            ev = ctypes.POINTER(_Event)()
            n = self.lib.snd_seq_event_input(self.seq, ctypes.byref(ev))
            if n == _ENOSPC:                 # input overrun: carry on with what's left
                continue
            if n < 0:                        # -EAGAIN: nothing waiting
                break
            msg = decode_event(ev.contents, now)
            if msg is not None:
                out.append(msg)
        return out

    def close(self):
        try:
            self.disconnect()
            self.lib.snd_seq_close(self.seq)
        except Exception:
            pass


class MidiManager(QObject):
    """Finds the keyboard, keeps it connected, and turns raw MIDI into Qt signals."""
    portsChanged = Signal(list)            # list[PortInfo]
    connectionChanged = Signal(object)     # PortInfo | None
    noteOn = Signal(int, int, float)       # pitch, velocity, time.monotonic()
    noteOff = Signal(int, float)
    pedal = Signal(bool, float)            # sustain pedal down?, time

    def __init__(self, parent=None, backend_factory=AlsaSeq):
        super().__init__(parent)
        self.backend = None
        self.problem = ""
        try:
            self.backend = backend_factory()
        except Exception as ex:
            self.problem = (f"I can't reach Linux's MIDI system ({ex}). "
                            "Install ALSA (sudo apt install libasound2) and restart TuneSpark.")
        self.ports: list[PortInfo] = []
        self.current: PortInfo | None = None
        self.auto = True                   # connect by myself
        self.preferred = ""                # label of the keyboard used last time
        self._pedal = False
        self.held: set[int] = set()
        self._poll = QTimer(self, interval=4)
        self._poll.timeout.connect(self._read)
        self._scan_timer = QTimer(self, interval=1500)
        self._scan_timer.timeout.connect(self.scan)

    @property
    def available(self) -> bool:
        return self.backend is not None

    def start(self):
        if not self.available:
            return
        self.scan()
        self._poll.start()
        self._scan_timer.start()

    def stop(self):
        self._poll.stop()
        self._scan_timer.stop()
        if self.backend:
            self.backend.close()
            self.backend = None

    # ------------------------------------------------------------ ports
    @staticmethod
    def _pick(ports: list[PortInfo], preferred: str) -> PortInfo | None:
        if preferred:
            for p in ports:
                if p.label == preferred:
                    return p
        hint = [p for p in ports if any(w in p.label.lower() for w in ("yamaha", "keyboard", "piano", "midi"))]
        if len(hint) == 1:
            return hint[0]
        if len(ports) == 1:
            return ports[0]
        return None

    def scan(self):
        if not self.backend:
            return
        try:
            ports = self.backend.ports()
        except Exception:
            ports = []
        if [p.id for p in ports] != [p.id for p in self.ports]:
            self.ports = ports
            self.portsChanged.emit(ports)
        if self.current and self.current.id not in [p.id for p in ports]:
            self._drop()
        if self.current is None and self.auto:
            p = self._pick(ports, self.preferred)
            if p:
                self.connect_port(p)

    def connect_port(self, p: PortInfo | None):
        if not self.backend:
            return
        self._drop(announce=False)
        if p is not None and self.backend.connect(p):
            self.current = p
            self.preferred = p.label
        else:
            self.current = None
        self.connectionChanged.emit(self.current)

    def choose(self, p: PortInfo | None, auto: bool):
        """The user picked something in the menu."""
        self.auto = auto
        self.connect_port(p)

    def _drop(self, announce: bool = True):
        if self.backend:
            self.backend.disconnect()
        self._release_all()
        had = self.current is not None
        self.current = None
        if announce and had:
            self.connectionChanged.emit(None)

    def _release_all(self):
        t = time.monotonic()
        for n in sorted(self.held):
            self.noteOff.emit(n, t)
        self.held.clear()
        if self._pedal:
            self._pedal = False
            self.pedal.emit(False, t)

    # ----------------------------------------------------------- events
    def _read(self):
        if not self.backend:
            return
        for m in self.backend.read():
            self.handle(m)

    def handle(self, m: MidiMsg):
        if m.channel > LAST_CHANNEL:
            return
        if m.kind == "on":
            self.held.add(m.note)
            self.noteOn.emit(m.note, m.velocity, m.t)
        elif m.kind == "off":
            self.held.discard(m.note)
            self.noteOff.emit(m.note, m.t)
        elif m.kind == "pedal":
            down = m.value >= 64
            if down != self._pedal:
                self._pedal = down
                self.pedal.emit(down, m.t)

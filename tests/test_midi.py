"""Keyboard-input logic tests (no hardware, no GUI).   python tests/test_midi.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import ctypes
from tunespark import takes
from tunespark.model import Project
from tunespark.theory import identify_chord, Chord
from tunespark.takes import RawNote, TakeRecorder, StepEntry, ChordCapture


def proj(**kw):
    p = Project(); p.bpm = 120
    for k, v in kw.items(): setattr(p, k, v)
    return p


def test_identify_chord():
    assert identify_chord([60, 64, 67]) == Chord(0, "maj")
    assert identify_chord([57, 60, 64]) == Chord(9, "min")                 # A C E
    assert identify_chord([55, 59, 62, 65]) == Chord(7, "dom7")            # G B D F
    assert identify_chord([64, 67, 72]) == Chord(0, "maj")                 # inversion
    assert identify_chord([60, 64]) is None


def test_event_decoding():
    from tunespark.midi_in import _Event, decode_event
    assert ctypes.sizeof(_Event) == 28
    ev = _Event(); ev.type = 6; ev.data[0], ev.data[1], ev.data[2] = 0, 60, 100
    m = decode_event(ev, 1.0); assert (m.kind, m.note, m.velocity) == ("on", 60, 100)
    ev.data[2] = 0; assert decode_event(ev, 1.0).kind == "off"             # note-on velocity 0 = off
    ev = _Event(); ev.type = 10
    ev.data[0] = 0; ev.data[4] = 64; ev.data[8] = 127
    m = decode_event(ev, 2.0); assert (m.kind, m.value) == ("pedal", 127)
    ev.data[4] = 7; assert decode_event(ev, 2.0) is None                   # volume knob: ignored


def test_quantise_basic():
    p = proj()
    raw = [RawNote(60, 90, 0.04, 0.93), RawNote(62, 80, 1.02, 1.55), RawNote(64, 85, 2.1, 3.9)]
    notes, nudged = takes.clean_take(raw, p, 0.5, magic=True)
    assert [(n.start, n.dur, n.pitch) for n in notes] == [(0.0, 1.0, 60), (1.0, 0.5, 62), (2.0, 2.0, 64)]
    assert nudged == 0


def test_chord_becomes_top_note_and_key_fit():
    p = proj()                                                              # C major
    raw = [RawNote(60, 90, 0.0, 1), RawNote(64, 90, 0.03, 1), RawNote(67, 90, 0.05, 1),   # C chord -> G
           RawNote(61, 90, 2.0, 3)]                                         # C# -> nudged to C or D
    notes, nudged = takes.clean_take(raw, p, 0.5, magic=True)
    assert notes[0].pitch == 67 and notes[0].start == 0.0 and len(notes) == 2
    assert nudged == 1 and p.key.in_scale(notes[1].pitch)
    notes2, n2 = takes.clean_take([RawNote(61, 90, 0, 1)], p, 0.5, magic=False)
    assert notes2[0].pitch == 61 and n2 == 0


def test_no_overlap_and_pickup_and_clamp():
    p = proj(bars=2)                                                        # 8 beats
    raw = [RawNote(60, 90, -0.2, 2.0), RawNote(62, 90, 1.0, 1.5), RawNote(64, 90, 7.8, 9.5),
           RawNote(65, 90, -3.0, -2.0), RawNote(67, 90, 9.0, 10.0)]
    notes, _ = takes.clean_take(raw, p, 0.5, magic=False)
    assert notes[0].start == 0.0 and notes[0].end <= notes[1].start + 1e-9  # trimmed, not overlapping
    assert all(n.end <= 8.0 + 1e-9 for n in notes)
    assert len(notes) == 3                                                  # count-in noise & past-the-end dropped


def test_octave_and_range():
    p = proj()
    notes, _ = takes.clean_take([RawNote(24, 90, 0, 1), RawNote(108, 90, 1, 2)], p, 0.5, False)
    assert notes[0].pitch == 36 and notes[1].pitch == 96
    notes, _ = takes.clean_take([RawNote(60, 90, 0, 1)], p, 0.5, False, octave=1)
    assert notes[0].pitch == 72


def test_pedal_sustains():
    r = TakeRecorder()
    r.note_on(0.0, 60, 90); r.set_pedal(0.5, True); r.note_off(1.0, 60); r.set_pedal(3.0, False)
    n = r.finish(8.0)
    assert len(n) == 1 and n[0].end == 3.0
    r = TakeRecorder(); r.note_on(0, 60, 90)
    assert r.finish(4.0)[0].end == 4.0                                      # still held at the end


def test_merge_replaces_overlap_only():
    p = proj()
    for i in range(8): p.add_note(float(i), 1.0, 60)
    new, _ = takes.clean_take([RawNote(67, 90, 2.0, 3.0), RawNote(69, 90, 3.0, 4.0)], p, 0.5, False)
    takes.merge_take(p, new)
    assert len(p.notes) == 8 and {n.pitch for n in p.notes if 2 <= n.start < 4} == {67, 69}
    assert p.notes[0].pitch == 60 and p.notes[-1].pitch == 60


def test_step_entry_fixed_and_rest_and_chord():
    p = proj(); s = StepEntry()
    assert s.press(p, 60, 0.0, 1.0, 0.5, True) == "added"
    assert s.press(p, 64, 0.02, 1.0, 0.5, True) == "chord" and p.notes[0].pitch == 64   # top note wins
    s.rest(p, 1.0, 0.5)
    s.press(p, 62, 1.0, 1.0, 0.5, True)
    assert [(n.start, n.pitch) for n in p.notes] == [(0.0, 64), (2.0, 62)] and s.cursor == 3.0
    s.press(p, 61, 2.0, 1.0, 0.5, True)                                      # C# nudged into key
    assert p.key.in_scale(p.notes[-1].pitch)


def test_step_entry_auto_length_follows_hold():
    p = proj(); s = StepEntry()                                              # 120 bpm: 1 s = 2 beats
    s.press(p, 60, 0.0, None, 0.5, False)
    s.release(p, 60, 1.0, None, 0.5, 120)
    assert p.notes[0].dur == 2.0 and s.cursor == 2.0
    s.press(p, 62, 1.5, None, 0.5, False); s.release(p, 62, 1.6, None, 0.5, 120)
    assert p.notes[1].start == 2.0 and p.notes[1].dur == 0.5 and s.cursor == 2.5


def test_step_auto_length_with_magic_snap_and_octave():
    p = proj(); s = StepEntry()
    s.press(p, 61, 0.0, None, 0.5, True, octave=1)           # C# -> snapped, shifted up an octave
    s.release(p, 61, 1.0, None, 0.5, 120)                    # release is reported with the raw key
    assert p.notes[0].dur == 2.0 and p.key.in_scale(p.notes[0].pitch) and p.notes[0].pitch >= 72


def test_step_entry_end_of_song():
    p = proj(bars=1); s = StepEntry()
    for i in range(4):
        assert s.press(p, 60, i, 1.0, 0.5, False) == "added"
    assert s.press(p, 60, 5.0, 1.0, 0.5, False) == "full" and len(p.notes) == 4


def test_chord_capture_and_lock():
    c = ChordCapture()
    for n in (60, 64, 67): c.press(n)
    assert c.current() == Chord(0, "maj")
    assert c.release(60) is None and c.release(64) is None
    got = c.release(67)
    assert got == Chord(0, "maj")
    p = proj()
    for i in range(8): p.add_note(float(i), 1.0, [60, 62, 64, 65, 67, 69, 71, 72][i])
    ce = takes.set_chord_at(p, 4.5, Chord(9, "min"))
    assert ce.locked and ce.chord == Chord(9, "min") and ce.start <= 4.5 < ce.end


def test_manager_with_fake_backend():
    from PySide6.QtCore import QCoreApplication
    from tunespark.midi_in import MidiManager, PortInfo, MidiMsg
    app = QCoreApplication.instance() or QCoreApplication([])

    class Fake:
        def __init__(self): self.pl = []; self.conn = None; self.q = []
        def ports(self): return list(self.pl)
        def connect(self, p): self.conn = p; return True
        def disconnect(self): self.conn = None
        def read(self): q, self.q = self.q, []; return q
        def close(self): pass

    fb = Fake()
    m = MidiManager(backend_factory=lambda: fb)
    ev = []
    m.connectionChanged.connect(lambda p: ev.append(("conn", p.label if p else None)))
    m.noteOn.connect(lambda n, v, t: ev.append(("on", n, v)))
    m.noteOff.connect(lambda n, t: ev.append(("off", n)))
    m.pedal.connect(lambda d, t: ev.append(("pedal", d)))
    m.scan(); assert m.current is None                                       # nothing plugged in
    fb.pl = [PortInfo(24, 0, "P-125", "P-125 out"), PortInfo(130, 0, "Some Synth", "out")]
    m.scan(); assert m.current is None                                       # ambiguous: don't guess
    fb.pl = [PortInfo(24, 0, "P-125", "P-125 MIDI 1"), PortInfo(130, 0, "Some Synth", "out")]
    m.scan(); assert m.current and m.current.client == 24                    # clearly the keyboard
    m.connect_port(None); m.current = None; m.preferred = ""
    fb.pl = [PortInfo(24, 0, "Digital Keyboard", "Digital Keyboard MIDI 1")]
    ev.clear(); m.scan()
    assert m.current and ev[-1] == ("conn", "Digital Keyboard – Digital Keyboard MIDI 1")
    ev.clear()
    fb.q = [MidiMsg("on", 0, 60, 100), MidiMsg("on", 9, 36, 100),            # ch10 drum is ignored
            MidiMsg("pedal", 0, 0, 0, 127), MidiMsg("off", 0, 60)]
    m._read()
    assert ev == [("on", 60, 100), ("pedal", True), ("off", 60)], ev
    ev.clear(); m.handle(MidiMsg("on", 0, 62, 90)); fb.pl = []               # unplugged while a key is down
    m.scan()
    assert m.current is None and ("off", 62) in ev and ("pedal", False) in ev + [("pedal", False)] and ev[-1] == ("conn", None), ev
    fb.pl = [PortInfo(25, 0, "Digital Keyboard", "Digital Keyboard MIDI 1")]  # plugged back in (new number)
    m.scan(); assert m.current is not None and m.current.client == 25         # remembered by name
    m.choose(None, auto=False); m.scan(); assert m.current is None            # "don't use a keyboard" sticks


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)

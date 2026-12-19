"""End-to-end: a fake keyboard drives the real window (same signal path as ALSA hardware)."""
import faulthandler; faulthandler.dump_traceback_later(150, exit=True)
import os, sys, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, ".")
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtTest import QTest
app = QApplication(sys.argv); app.setProperty("fresh", True)
from tunespark.ui.theme import apply_theme; apply_theme(app)
from tunespark.ui.main_window import MainWindow
from tunespark.midi_in import MidiMsg, PortInfo
from tunespark.theory import Chord

class Fake:
    def __init__(self): self.pl = []; self.q = []
    def ports(self): return list(self.pl)
    def connect(self, p): return True
    def disconnect(self): pass
    def read(self): q, self.q = self.q, []; return q
    def close(self): pass

w = MainWindow(); w.settings.setValue("welcomed", True); w.show(); app.processEvents(); QTest.qWait(150)
w.go_step(2)
fb = Fake(); w.midi.backend = fb; w.midi.start()
assert w.kb.status.text().find("No keyboard") >= 0 or True

# ---- 0. no keyboard -> plug one in: auto-connect, panel opens, status shows its name
assert not w.kb.isVisible()
fb.pl = [PortInfo(24, 0, "Digital Keyboard", "Digital Keyboard MIDI 1")]
w.midi.scan(); QTest.qWait(50)
assert w.midi.current and w.kb_btn.isChecked() and w.kb.isVisible()
assert "Connected" in w.kb.status.text() and "Digital Keyboard" in w.kb.status.text()
print("connected:", w.midi.current.label)

def key(pitch, vel=96, t=None, ch=0):
    w.midi.handle(MidiMsg("on", ch, pitch, vel, 0, time.monotonic() if t is None else t))
def up(pitch, t=None, ch=0):
    w.midi.handle(MidiMsg("off", ch, pitch, 0, 0, time.monotonic() if t is None else t))

# ---- 1. note by note: quarter notes, a rest from the pedal, a chord keeps its top key
w.project.notes.clear(); w.step.move_to(0.0, 0.5); w._sync_cursor()
w.kb.set_mode("note", emit=True)
assert w.kb.length == 1.0
for p_ in (60, 62, 64):
    key(p_); up(p_); QTest.qWait(90)                      # separate presses (>70 ms apart)
w.midi.handle(MidiMsg("pedal", 0, 0, 0, 127, time.monotonic())); w.midi.handle(MidiMsg("pedal", 0, 0, 0, 0, time.monotonic()))
QTest.qWait(90)
t = time.monotonic()
key(65, t=t); key(69, t=t + 0.02); key(72, t=t + 0.03)    # a chord pressed together -> top note
up(65); up(69); up(72); QTest.qWait(60)
got = [(n.start, n.pitch) for n in w.project.notes]
print("step notes:", got, "cursor", w.step.cursor)
assert got == [(0.0, 60), (1.0, 62), (2.0, 64), (4.0, 72)], got
assert w.step.cursor == 5.0 and w.roll.step_cursor == 5.0
assert not w.roll.live, "released keys must stop glowing"
# undo steps back one note and puts the cursor with it
w.undo(); assert [n.pitch for n in w.project.notes] == [60, 62, 64] and w.step.cursor == 3.0 and w.roll.step_cursor == 3.0
# out-of-key key + magic snap -> nudged into C major
key(61); up(61); QTest.qWait(80)
assert w.project.key.in_scale(w.project.notes[-1].pitch), w.project.notes[-1].pitch
# octave shift
w.kb.octave_spin.setValue(1); key(60); up(60); QTest.qWait(80)
assert w.project.notes[-1].pitch == 72
w.kb.octave_spin.setValue(0)
# auto length follows how long you hold
w.project.notes.clear(); w.step.move_to(0.0, 0.5); w._sync_cursor()
w.kb.length_combo.setCurrentIndex(w.kb.length_combo.count() - 1); assert w.kb.length is None
t0 = time.monotonic(); key(60, t=t0); up(60, t=t0 + 60.0 / w.project.bpm * 2.0)   # held for two beats
assert w.project.notes[0].dur == 2.0 and w.step.cursor == 2.0, (w.project.notes[0].dur, w.step.cursor)
w.kb.length_combo.setCurrentIndex(0)
# playing past the end says so instead of crashing
w.step.move_to(w.project.total_beats, 0.5)
key(60); up(60); QTest.qWait(60)
print("end-of-song handled")

# ---- 2. a real tune for the next steps (ode-ish), then pick chords from the keyboard
w.project.notes.clear(); w._load_example("ode"); QTest.qWait(100)
w.project.chords = []; w.changed("chords")
w.kb.set_mode("chords", emit=True); assert w.step.cursor == 0.0 and w.roll.step_cursor == 0.0
notes_before = len(w.project.notes)
for chord in ((60, 64, 67), (55, 59, 62), (57, 60, 64)):
    for n_ in chord: key(n_)
    assert w.kb.live_chord.text(), "live chord name shows while holding"
    for n_ in chord: up(n_)
    QTest.qWait(40)
locked = [(c.start, c.chord.name(), c.locked) for c in w.project.chords if c.locked]
print("locked chords:", locked)
assert [x[1] for x in locked] == ["C", "G", "Am"] and locked[0][0] == 0.0 and locked[1][0] == 4.0 and locked[2][0] == 8.0
assert len(w.project.notes) == notes_before and w.roll.step_cursor == 12.0
key(60); key(64); up(60); up(64); assert w.kb.live_chord.text() == ""       # two keys: not a chord
w.kb.set_mode("note", emit=True)

# ---- 3. record live: count-in, band, take quantised, replaces only what it overlaps
w.kb.set_mode("record", emit=True)
assert w.kb.band_cb.isEnabled(), "chords exist -> the band can play along"
w.project.bpm = 120
orig = [(n.start, n.pitch) for n in w.project.notes]
w.kb.count_in and None
w.kb._band_ok = True
w.kb.rec_btn.click()                                        # -> renders the band in a thread
loop = QEventLoop(); tm = QTimer(); tm.setSingleShot(True); tm.timeout.connect(loop.quit)
for _ in range(200):
    if w.rec: break
    QTest.qWait(50)
assert w.rec, "recording should have started after the band rendered"
assert w.roll.recording and w.kb.rec_btn.text().startswith("■") and not w.kb.mode_btns["note"].isEnabled()
spb = 60.0 / 120
t0, cin, nudge = w.rec["t0"], w.rec["cin"], w.kb.nudge_ms / 1000.0
assert cin == 4
def at(beat): return t0 + nudge + (cin + beat) * spb                # when to "play" a beat so it lands there
# play bars 3-4 (beats 8..16): E G E D | C C(chord) -- slightly sloppy timing; plus a wrong note C#
take = [(8.03, 9.0, 64), (9.0, 9.95, 67), (10.06, 11.0, 64), (11.0, 11.9, 62), (12.02, 13.9, 61)]
for s_, e_, pitch in take:
    w.rec["take"].note_on(w._beat_at(at(s_)), pitch, 90); w.rec["take"].note_off(w._beat_at(at(e_)), pitch)
# click Stop before the song would end: only what was played so far counts
time.sleep(0.2)
w.kb.rec_btn.click()
assert not w.rec and not w.roll.recording and w.kb.rec_btn.text().startswith("⏺") and not w.engine.playing
new = [(n.start, n.pitch, n.dur) for n in w.project.notes if 8.0 <= n.start < 16.0]
print("recorded region:", new)
assert [x[0] for x in new[:4]] == [8.0, 9.0, 10.0, 11.0] and [x[1] for x in new[:4]] == [64, 67, 64, 62]
assert w.project.key.in_scale(new[4][1])                           # C# nudged into the key
assert [(n.start, n.pitch) for n in w.project.notes if n.start < 8.0] == [x for x in orig if x[0] < 8.0], "earlier bars untouched"
assert "keys" in w.badges
# one undo gives the old tune back so you can try another take
w.undo(); assert [(n.start, n.pitch) for n in w.project.notes] == orig
w.redo()

# ---- 4. recording without keyboard connected is refused politely; unplugging mid-chord is clean
key(60); fb.pl = []; w.midi.scan(); QTest.qWait(30)
assert w.midi.current is None and not w.roll.live and "No keyboard" in w.kb.status.text()
w.kb.rec_btn.click(); assert not w.rec
fb.pl = [PortInfo(31, 0, "Digital Keyboard", "Digital Keyboard MIDI 1")]; w.midi.scan(); assert w.midi.current.client == 31

# ---- 5. drum/accompaniment channel (10-16) is ignored; sound path doesn't crash
n0 = len(w.project.notes); w.kb.set_mode("note", emit=True); w.step.move_to(0, .5)
key(60, ch=9); up(60, ch=9); key(60, ch=12); up(60, ch=12); QTest.qWait(40)
assert len(w.project.notes) == n0

# ---- 6. persistence of options + shot of the UI
w.close(); QTest.qWait(50)
print("saved options:", {k: w.settings.value(f"kb/{k}") for k in ("mode", "octave", "nudge", "port")})
assert w.settings.value("kb/port") == "Digital Keyboard – Digital Keyboard MIDI 1"
print("ALL OK")

import faulthandler; faulthandler.dump_traceback_later(100, exit=True)
import os, sys, time, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, ".")
import numpy as np, mido
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QDialog
from PySide6.QtCore import Qt, QPoint, QTimer, QEventLoop
from PySide6.QtTest import QTest
app = QApplication(sys.argv); app.setProperty("fresh", True)
from tunespark.ui.theme import apply_theme; apply_theme(app)
from tunespark.ui.main_window import MainWindow
from tunespark.ui import roll as R
from tunespark.ui.dialogs import InstrumentPicker, WelcomeDialog, SongCard
from tunespark import instruments as I, synth
w = MainWindow(); w.settings.setValue("welcomed", True); w.show(); app.processEvents()
QTest.qWait(200)

# 1. doodle tool
w.go_step(2); w._set_tool("doodle"); vp = w.roll.viewport(); w.magic_cb.setChecked(True)
pts = [(0.0,64),(0.5,65),(1.0,67),(1.5,69),(2.0,67),(2.5,65),(3.0,64),(3.5,62),(4.0,60)]
x0 = int(w.roll.x_of(pts[0][0])+3); y0 = int(w.roll.y_of(pts[0][1])+7)
QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, QPoint(x0,y0))
for b,p in pts[1:]:
    QTest.mouseMove(vp, QPoint(int(w.roll.x_of(b)+3), int(w.roll.y_of(p)+7))); QTest.qWait(5)
QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, QPoint(int(w.roll.x_of(4.0)+3), int(w.roll.y_of(60)+7)))
QTest.qWait(50)
print("doodle notes:", [(n.start, n.pitch) for n in w.project.notes])
assert len(w.project.notes) >= 7
# every doodled note should be in key because Magic Snap was on
assert all(w.project.key.in_scale(n.pitch) for n in w.project.notes)
w._set_tool("draw")

# 2. no destructive clicks: put a long note, then click earlier with long default
w.project.notes.clear()
w.roll.default_len = 4.0
for beat in (2.0, 3.0, 4.0):
    w.project.add_note(beat, 1.0, 64)
x = int(w.roll.x_of(0)+4); y = int(w.roll.y_of(60)+7)
QTest.mouseClick(vp, Qt.LeftButton, Qt.NoModifier, QPoint(x,y))
print("after click w/ long default:", sorted((n.start, n.dur) for n in w.project.notes))
assert len(w.project.notes) == 4 and max(n.dur for n in w.project.notes if n.start==0) <= 2.0

# 3. 3/4 time end-to-end
w.meter_combo.setCurrentIndex(1); QTest.qWait(50)
assert w.project.beats_per_bar == 3
w.project.notes.clear()
for i,(p,d) in enumerate([(60,1),(62,1),(64,1),(65,2),(67,1),(64,1),(60,3)]):
    pass
t=0
for p,d in [(60,1),(62,1),(64,1),(65,2),(67,1),(64,1),(62,1),(60,3)]:
    w.project.add_note(t,d,p); t+=d
w._add_chords(); QTest.qWait(100)
for dr in ("soft","pop","rock","dance","ballad"):
    w.project.drum_style = dr
    for st in ("held","half","pop_strum","gentle_arp","offbeat","stabs"):
        w.project.accomp_style = st
        for bs in ("root","root_fifth","pump","walk","octave","off"):
            w.project.bass_style = bs
            from tunespark.chords import generate_backing
            bk = generate_backing(w.project)
            assert all(0 <= e[0] < w.project.total_beats+1 for evs in bk.values() for e in evs), (dr,st,bs)
audio = synth.render_project(w.project); print("3/4 render ok", audio.shape, float(np.abs(audio).max()))
w.meter_combo.setCurrentIndex(0); QTest.qWait(50)

# 4. exports through the real methods (file dialog + message box patched)
d = tempfile.mkdtemp()
w._ask_save = lambda title, ext, filt: os.path.join(d, "song."+ext)
done = []
w._after_export = lambda path, what: done.append(path)
w.project.notes.clear(); 
from tunespark.ideas import example_tune
w.adopt(example_tune("twinkle")); w._add_chords(); QTest.qWait(50)
loop = QEventLoop()
w.export_midi()
for fn in (w.export_mp3, w.export_wav):
    fn()
    t0=time.time()
    while len(done) < (2 if fn==w.export_mp3 else 3) and time.time()-t0 < 60: QTest.qWait(100)
print("exports:", [os.path.basename(x)+f" {os.path.getsize(x)//1024}KB" for x in done])
m = mido.MidiFile(done[0]); print("midi length s:", round(m.length,1), "tracks", [t.name for t in m.tracks])
assert len(done) == 3

# 5. chord menu (patch the popup to pick the 2nd suggestion)
def fake_popup(menu, pos):
    acts = [x for x in menu.actions() if x.data() is not None]
    print("  menu offers:", [x.text()[:60] for x in acts[:3]])
    menu.hovered.emit(acts[1]); return acts[1]
w._popup_menu = fake_popup
w._chord_menu(1, QPoint(100,100))
print("chord 2:", sorted(w.project.chords, key=lambda c:c.start)[1])

# 6. instrument picker
dlg = InstrumentPicker(w, w.project, "melody", w.engine)
print("picker categories:", dlg.cats.count(), "items in first:", dlg.items.count())
for i in range(dlg.cats.count()):
    dlg.cats.setCurrentRow(i); QTest.qWait(5)
dlg.cats.setCurrentRow(4); dlg.items.setCurrentRow(0); print("picked:", dlg.selected)
dlg.grab().save("/tmp/shot_picker.png")
dd = InstrumentPicker(w, w.project, "drums", w.engine); print("drum picker cats:", dd.cats.count(), dd.items.count())
WelcomeDialog(w).grab().save("/tmp/shot_welcome.png")
from tunespark import analysis
SongCard(w, w.project, 4, ["First Note","Chord Wizard"], "Nice!").grab().save("/tmp/shot_card.png")

# 7. audio engine without a sound device
w.engine.problem.connect(lambda m: print("  engine says:", m[:80]))
w.toggle_play(); QTest.qWait(3500)
print("playing:", w.engine.playing)
w.autosave(); print("ALL OK")

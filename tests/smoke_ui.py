import os, sys, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, ".")
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer, Qt, QPoint, QEventLoop
from PySide6.QtTest import QTest
app = QApplication(sys.argv)
app.setProperty("fresh", True)
from tunespark.ui.theme import apply_theme
apply_theme(app)
from tunespark.ui.main_window import MainWindow
from tunespark.ui import roll as R
w = MainWindow()
w.settings.setValue("welcomed", True)
w.show(); app.processEvents()

def wait(ms=300):
    QTest.qWait(ms)

# ---- draw notes with real mouse events on the roll
vp = w.roll.viewport()
def click_cell(beat, pitch, drag_beats=0):
    x = int(w.roll.x_of(beat) + 4); y = int(w.roll.y_of(pitch) + R.ROW_H/2)
    QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, QPoint(x, y))
    if drag_beats:
        QTest.mouseMove(vp, QPoint(int(x + drag_beats*w.roll.ppb), y)); 
    QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, QPoint(int(x + drag_beats*w.roll.ppb), y))

w.go_step(2); wait(100)
# a wobbly little tune in C major including a few mistakes (C#, F#), jumpy note, wrong ending
melody = [(0,67,1),(1,64,1),(2,66,1),(3,60,1),(4,62,1),(5,64,0.5),(5.5,61,0.5),(6,79,2),(8,69,1),(9,67,1),(10,65,1),(11,64,1),(12,62,1),(13,62,1),(14,62,1),(15,62,1),(16,64,1)]
w.magic_cb.setChecked(False)
for beat, pitch, d in melody:
    click_cell(beat, pitch, 0 if d==1 else d-1)
wait(1000)
print("notes drawn:", len(w.project.notes), "undo depth", len(w.undo_stack))
for n in w.project.notes[:5]: print("  ", n.start, n.dur, n.pitch)
print("score", w.report.score, [t.title for t in w.report.warns])
w.grab().save("/tmp/shot_tune.png")
# apply every fix button through the UI function
for t in list(w.report.tips):
    if t.fix and t.level in ('warn',):
        w._apply_tip(t)
wait(900)
print("after fixes:", w.report.score, [t.title for t in w.report.warns])
w.go_step(3); wait(100)
w._add_chords(); wait(900)
print("chords:", w.chords_text.text().split('\n')[0])
w.go_step(4); wait(100)
w._apply_vibe([v for v in __import__('tunespark.instruments',fromlist=['x']).VIBES if v['id']=='dreamy'][0]); wait(100)
w.roll.horizontalScrollBar().setValue(0)
w.grab().save("/tmp/shot_sounds.png")
w.go_step(3); wait(100); w.grab().save("/tmp/shot_chords.png")

# render in background thread and wait
loop = QEventLoop(); got = {}
def cb(a): got['a']=a; loop.quit()
t0=time.time(); w.ensure_audio(cb)
QTimer.singleShot(60000, loop.quit); loop.exec()
print("rendered via thread:", got['a'].shape, round(time.time()-t0,1),"s")
# undo/redo
n_before = len(w.project.notes); w.undo(); w.undo(); print("undo ok", len(w.undo_stack), "redo", len(w.redo_stack)); w.redo(); w.redo()
w.go_step(5); wait(100); w.grab().save("/tmp/shot_share.png")
w.go_step(2); wait(100)
w.overlay.confetti(200); w.overlay.banner("You wrote a song!", "“x” – made from scratch, by you.", stars=4); wait(700)
w.grab().save("/tmp/shot_celebrate.png")
print("badges:", sorted(w.badges))
w.autosave()
print("DONE")

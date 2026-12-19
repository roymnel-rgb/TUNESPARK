"""Touch gestures on the piano roll and the multi-touch on-screen piano (simulated touch events)."""
import os, sys, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])
from tunespark.model import Project
from tunespark.ui import roll as R
from tunespark.ui.piano_keys import PianoKeys

DEV = QTest.createTouchDevice()


def wait(ms):
    t = time.time()
    while time.time() - t < ms / 1000:
        app.processEvents(); time.sleep(0.005)


@pytest.fixture
def roll():
    R.set_touch_metrics(True)
    r = R.PianoRoll(Project()); r.resize(900, 600); r.show(); wait(50)
    yield r
    R.set_touch_metrics(False)
    r.close()


def touch(r, *steps):
    """steps: list of ('press'|'move'|'release', id, QPoint)"""
    ev = QTest.touchEvent(r.viewport(), DEV)
    for kind, i, p in steps:
        getattr(ev, kind)(i, p)
    ev.commit()


def pt(r, beat, pitch):
    return QPoint(int(r.x_of(beat) + 4), int(r.y_of(pitch) + R.ROW_H / 2))


def test_tap_adds_note(roll):
    p = pt(roll, 2.0, 64)
    touch(roll, ("press", 1, p)); wait(30)
    touch(roll, ("release", 1, p)); wait(30)
    assert len(roll.project.notes) == 1 and roll.project.notes[0].start == 2.0


def test_drag_makes_note_longer(roll):
    a = pt(roll, 1.0, 64); b = pt(roll, 3.0, 64)
    touch(roll, ("press", 1, a)); wait(120)
    touch(roll, ("move", 1, b)); wait(10)
    touch(roll, ("release", 1, b)); wait(30)
    n = roll.project.notes[0]
    assert n.dur >= 2.0 - 1e-6


def test_two_finger_pinch_zooms_and_adds_nothing(roll):
    z0 = roll.ppb
    a, b = QPoint(300, 300), QPoint(400, 300)
    touch(roll, ("press", 1, a), ("press", 2, b)); wait(10)
    touch(roll, ("move", 1, QPoint(250, 300)), ("move", 2, QPoint(450, 300))); wait(10)
    touch(roll, ("release", 1, QPoint(250, 300)), ("release", 2, QPoint(450, 300))); wait(150)
    assert roll.ppb > z0 * 1.5
    assert roll.project.notes == []


def test_second_finger_after_first_cancels_the_half_made_note(roll):
    cancelled = []
    roll.gestureCancelled.connect(lambda: cancelled.append(1))
    a = pt(roll, 1.0, 62)
    touch(roll, ("press", 1, a)); wait(150)           # note was created by the first finger
    assert len(roll.project.notes) == 1
    touch(roll, ("move", 1, a), ("press", 2, QPoint(500, 400))); wait(20)
    assert roll.project.notes == [] and cancelled
    touch(roll, ("release", 1, a), ("release", 2, QPoint(500, 400))); wait(30)


def test_long_press_deletes_a_note(roll):
    roll.project.add_note(2.0, 1.0, 64)
    p = pt(roll, 2.2, 64)
    touch(roll, ("press", 1, p)); wait(900)
    touch(roll, ("release", 1, p)); wait(30)
    assert roll.project.notes == []


def test_pan_tool_scrolls_without_editing(roll):
    roll.tool = "pan"
    v0 = roll.verticalScrollBar().value()
    a = QPoint(400, 300)
    touch(roll, ("press", 1, a)); wait(120)
    touch(roll, ("move", 1, QPoint(400, 380))); wait(10)
    touch(roll, ("release", 1, QPoint(400, 380))); wait(30)
    assert roll.project.notes == [] and roll.verticalScrollBar().value() < v0 or v0 == 0


def test_on_screen_piano_is_multitouch():
    k = PianoKeys(48, 83); k.resize(900, 200); k.show(); wait(30)
    ev = []
    k.noteOn.connect(lambda p, v: ev.append(("on", p))); k.noteOff.connect(lambda p: ev.append(("off", p)))
    w = k.width() / 21
    e = QTest.touchEvent(k, DEV); e.press(1, QPoint(int(w * 0.5), 150)); e.press(2, QPoint(int(w * 2.5), 150)); e.press(3, QPoint(int(w * 4.5), 150)); e.commit()
    assert [x for x in ev if x[0] == "on"] == [("on", 48), ("on", 52), ("on", 55)]
    assert set(k.down) == {48, 52, 55}
    e = QTest.touchEvent(k, DEV); e.release(1, QPoint(int(w * 0.5), 150)); e.stationary(2); e.stationary(3); e.commit()
    assert set(k.down) == {52, 55}
    e = QTest.touchEvent(k, DEV); e.release(2, QPoint(int(w * 2.5), 150)); e.release(3, QPoint(int(w * 4.5), 150)); e.commit()
    assert not k.down


def test_finger_glides_across_keys():
    k = PianoKeys(48, 83); k.resize(900, 200); k.show(); wait(30)
    ev = []
    k.noteOn.connect(lambda p, v: ev.append(p))
    w = k.width() / 21
    e = QTest.touchEvent(k, DEV); e.press(1, QPoint(int(w * 0.5), 150)); e.commit()
    e = QTest.touchEvent(k, DEV); e.move(1, QPoint(int(w * 1.5), 150)); e.commit()
    e = QTest.touchEvent(k, DEV); e.move(1, QPoint(int(w * 2.5), 150)); e.commit()
    e = QTest.touchEvent(k, DEV); e.release(1, QPoint(int(w * 2.5), 150)); e.commit()
    assert ev == [48, 50, 52] and not k.down

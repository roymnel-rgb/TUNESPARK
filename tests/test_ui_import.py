"""Main-window import flows: MIDI / MusicXML -> play-along page -> edit as a tune; chord sheet -> project; touch modes."""
import os, sys, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import pytest
from PySide6.QtWidgets import QApplication, QMessageBox
app = QApplication.instance() or QApplication([])
from test_import import CHART, MXL, make_song
from tunespark.ui.main_window import MainWindow


def spin(s=0.2):
    t = time.time()
    while time.time() - t < s: app.processEvents()


@pytest.fixture
def win(tmp_path, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: QMessageBox.Ok))
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: QMessageBox.Ok))
    monkeypatch.setenv('XDG_DATA_HOME', str(tmp_path / 'data')); monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'cfg'))
    monkeypatch.setattr(MainWindow, 'show_welcome', lambda self: self.settings.setValue('welcomed', True))
    w = MainWindow(); w.show(); spin()
    w.new_project(); spin()
    yield w
    w.close()


def test_open_midi_then_edit_as_tune(win, tmp_path):
    p = tmp_path / "song.mid"; make_song().save_midi(str(p))
    win.load_song_path(str(p)); spin()
    assert win.mode_stack.currentIndex() == 1 and win.learn.song.note_count == 28
    win._learn_to_project(); spin()
    assert win.mode_stack.currentIndex() == 0 and len(win.project.notes) == 16 and win.project.beats_per_bar == 3


def test_open_musicxml(win, tmp_path):
    p = tmp_path / "x.musicxml"; p.write_bytes(MXL)
    win.load_song_path(str(p)); spin()
    assert win.mode_stack.currentIndex() == 1 and win.learn.song.note_count >= 4


def test_bad_file_does_not_crash(win, tmp_path):
    p = tmp_path / "bad.mid"; p.write_bytes(b"junk")
    win.load_song_path(str(p)); spin()
    assert win.mode_stack.currentIndex() == 0


def test_chord_sheet_to_project_and_learn(win):
    from tunespark.scan import chordsheet as cs, chordsong
    sh = cs.build_sheet(cs.rows_from_text(CHART))
    song, _ = chordsong.sheet_to_song(sh)
    win._after_import(song, "learn"); spin()
    assert win.mode_stack.currentIndex() == 1 and win.learn.song.note_count > 20


def test_touch_toggle_and_layouts(win):
    win.set_touch(True)
    for sz in ((820, 1240), (1280, 800), (1400, 860)):
        win.resize(*sz); spin(0.15)
        assert win.roll.height() >= 200
    win.screen_btn.setChecked(True); spin()
    assert win.screen_keys.isVisible() and win.kb.simple
    win.resize(1280, 800); spin()
    assert win.roll.height() >= 200
    win.set_touch(False); spin()


def test_on_screen_keys_enter_notes(win):
    win.screen_btn.setChecked(True); spin()
    for pitch in (60, 62, 64):
        win._screen_on(pitch, 90); win._screen_off(pitch); spin(0.15)
    spin()
    assert [n.pitch for n in win.project.notes] == [60, 62, 64]

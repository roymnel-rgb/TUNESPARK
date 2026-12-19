"""Fast, GUI-free tests.   Run:  python -m pytest tests/test_core.py   (or just python tests/test_core.py)"""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from tunespark import analysis, audio_export, chords, ideas, instruments as I, midi_export, synth
from tunespark.model import Project
from tunespark.theory import Key, detect_key


def test_key_detection():
    assert detect_key(ideas.example_tune("ode").notes)[0] == Key(0, "major")


def test_scale_snapping():
    k = Key(0, "major")
    assert k.nearest_in_scale(61) in (60, 62) and k.in_scale(k.nearest_in_scale(61))
    assert k.scale_step(60, 2) == 64


def test_chords_fit_examples():
    p = ideas.example_tune("twinkle"); ev = chords.auto_chords(p)
    assert ev[0].chord.name() == "C" and ev[-1].chord.name() == "C"
    assert len(ev) == p.bars


def test_analysis_flags_and_fixes():
    p = Project()
    for i, pt in enumerate([60, 61, 66, 79, 60, 60, 60, 60, 62, 63, 64, 40, 67, 68]):
        p.add_note(float(i), 1.0, pt)
    r = analysis.analyse(p)
    ids = {t.id for t in r.tips}
    assert {"out_of_key", "big_leaps", "ending", "repeats"} <= ids
    for t in r.tips:
        if t.fix:
            analysis.apply_fix(p, t)
    r2 = analysis.analyse(p)
    assert r2.score > r.score and not any(t.id in ("out_of_key", "ending") for t in r2.tips)


def test_good_tune_gets_praise():
    p = ideas.example_tune("ode"); p.chords = chords.auto_chords(p)
    r = analysis.analyse(p)
    assert r.stars >= 4 and not r.warns


def test_every_instrument_renders():
    for iid, ins in I.INSTRUMENTS.items():
        if ins["cat"] == "Drums":
            assert np.isfinite(synth.render_drum(iid, "snare", 100)).all()
        else:
            x = synth.render_note(iid, 60, 0.5, 100)
            assert np.isfinite(x).all() and np.abs(x).max() > 0.05, iid


def test_exports():
    p = ideas.example_tune("ode"); p.chords = chords.auto_chords(p)
    audio = synth.render_project(p)
    assert audio.ndim == 2 and audio.shape[1] == 2 and np.abs(audio).max() <= 0.9
    d = tempfile.mkdtemp()
    audio_export.write_mp3(audio, d + "/a.mp3"); assert os.path.getsize(d + "/a.mp3") > 10_000
    mid = midi_export.project_to_midi(p); assert mid[:4] == b"MThd"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)

"""MIDI/MusicXML import, play-along logic, chord-sheet parsing, audio->MIDI sanity."""
import os, sys, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np, pytest
from tunespark.song import MidiImportError, Song, SongNote, SongTrack, song_from_midi, song_to_project
from tunespark.musicxml import MusicXmlError, song_from_musicxml
from tunespark.scan import chordsheet as cs, chordsong
from tunespark.scan.chordparse import guess_key, parse_chord, repair_token
from tunespark import songsynth


def make_song():
    s = Song(title="T", tempo_map=[(0, 100), (8, 140)], ts_num=3, key_root=7, key_mode="major")
    m = SongTrack("Piano", program=0); b = SongTrack("Bass", program=33, channel=1); d = SongTrack("Drums", is_drum=True, channel=9)
    for i in range(16): m.notes.append(SongNote(i * 0.5, 0.5, 60 + i % 8, 90))
    for i in range(4): b.notes.append(SongNote(i * 2, 2, 40, 80))
    for i in range(8): d.notes.append(SongNote(i, 0.1, 36 if i % 2 == 0 else 38, 100))
    s.tracks = [m, b, d]
    return s


def test_midi_round_trip():
    s = song_from_midi(make_song().to_midi_bytes(), "x")
    assert [len(t.notes) for t in s.tracks] == [16, 4, 8]
    assert s.tracks[2].is_drum and s.tracks[1].program == 33
    assert s.ts_num == 3 and s.key_label() == "G major"
    assert abs(s.tempo_map[1][1] - 140) < 0.01 and abs(s.beat_to_sec(8) - 8 * 0.6) < 1e-6
    assert abs(s.sec_to_beat(s.beat_to_sec(11.3)) - 11.3) < 1e-9


def test_midi_garbage_is_a_friendly_error():
    with pytest.raises(MidiImportError):
        song_from_midi(b"this is not midi at all")


MXL = b"""<?xml version="1.0"?><score-partwise><part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list>
<part id="P1"><measure number="1"><attributes><divisions>2</divisions><key><fifths>1</fifths></key><time><beats>3</beats><beat-type>4</beat-type></time><staves>2</staves></attributes>
<direction><sound tempo="96"/></direction>
<note><pitch><step>G</step><octave>4</octave></pitch><duration>2</duration><staff>1</staff><tie type="start"/></note>
<note><chord/><pitch><step>B</step><octave>4</octave></pitch><duration>2</duration><staff>1</staff></note>
<note><pitch><step>F</step><alter>1</alter><octave>4</octave></pitch><duration>4</duration><staff>1</staff></note>
<backup><duration>6</duration></backup><note><pitch><step>G</step><octave>2</octave></pitch><duration>6</duration><staff>2</staff></note></measure>
<measure number="2"><note><pitch><step>G</step><octave>4</octave></pitch><duration>2</duration><staff>1</staff><tie type="stop"/></note><note><rest/><duration>4</duration></note>
<barline><repeat direction="backward"/></barline></measure></part></score-partwise>"""


def test_musicxml():
    s = song_from_musicxml(MXL)
    assert s.bpm == 96 and s.ts_num == 3 and s.key_label() == "G major"
    rh, lh = s.tracks
    assert (rh.notes[0].pitch, rh.notes[0].dur) == (67, 4.0)           # tie merged G4 across the barline
    assert {n.pitch for n in rh.notes if n.start == 0} == {67, 71}      # chord
    assert lh.notes[0].pitch == 43 and len(lh.notes) == 2               # backup + repeat
    with pytest.raises(MusicXmlError):
        song_from_musicxml(b"nope")
    with pytest.raises(MusicXmlError):
        song_from_musicxml(b'<!DOCTYPE x [<!ENTITY a "b">]><score-partwise/>')


def test_song_to_project():
    p, info = song_to_project(make_song())
    assert info["notes"] == 16 and p.beats_per_bar == 3 and p.key_root == 7
    assert all(36 <= n.pitch <= 96 for n in p.notes)


def test_render_song_is_audible_and_respects_mute():
    s = make_song()
    a = songsynth.render_song(s)
    assert a.ndim == 2 and np.abs(a).max() > 0.1 and a.shape[0] > 44100
    for t in s.tracks: t.muted = True
    assert np.abs(songsynth.render_song(s)).max() < 1e-6


def test_chord_parsing():
    cases = {"C": ("C", "maj"), "Am7": ("Am7", "min7"), "F#m7b5": ("F#m7b5", "hdim"), "Cmaj7": ("Cmaj7", "maj7"),
             "CΔ": ("Cmaj7", "maj7"), "Dsus": ("Dsus4", "sus4"), "Gadd9": ("Gadd9", "add9"), "E7sus4": ("E7sus4", "7sus4"),
             "Ebmaj7": ("Ebmaj7", "maj7"), "C9": ("C9", "dom9"), "A+": ("Aaug", "aug"), "Bdim7": ("Bdim7", "dim7")}
    for sym, (text, q) in cases.items():
        p = parse_chord(sym); assert p and (p.text, p.quality) == (text, q), sym
    assert parse_chord("D/F#").bass == 6 and parse_chord("G/B").bass == 11
    for bad in ("Hello", "the", "N.C.", "4", "A/"): assert parse_chord(bad) is None, bad
    assert repair_token("Arn") == ["Am"] and repair_token("DsuG4") == ["Dsus4"] and repair_token("EIG#") == ["E/G#"]


CHART = """Morning Light
Key of G   Tempo 80 BPM

Verse 1
G        D/F#      Em7
Every morning brings a brand new day
Cadd9      G/B   Dsus4
Your mercy meets me where I stand

Chorus
| C   G/B | Am7 D7 | G |
"""


def test_chordsheet_text_to_project_and_song():
    sh = cs.build_sheet(cs.rows_from_text(CHART))
    assert sh.title == "Morning Light" and sh.key == "G" and sh.bpm == 80
    assert [s.name for s in sh.sections] == ["Verse 1", "Chorus"]
    first = sh.sections[0].lines[0]
    assert first.lyric.startswith("Every") and [c for _i, c in first.chords] == ["G", "D/F#", "Em7"]
    assert abs(first.chords[1][0] - CHART.splitlines()[4].index("D/F#")) <= 2          # chord stays over the right letter
    again = cs.from_chordpro(cs.to_chordpro(sh))                              # ChordPro round trip keeps bar lines
    p, info = chordsong.sheet_to_project(again)
    assert p.bpm == 80 and p.key_root == 7 and p.bars == 9
    assert p.chords[-1].start == 32.0 - 4.0 or len(p.chords) >= 9
    from tunespark import synth
    assert np.abs(synth.render_project(p)).max() > 0.05                       # chord-only project plays
    s, _ = chordsong.sheet_to_song(again)
    assert s.tracks[0].hand == "R" and s.note_count > 20


def test_lyric_lines_are_not_mistaken_for_chords():
    sh = cs.build_sheet(cs.rows_from_text("Verse\nA\nAnd Be a Dad\nAm D\nBack to you\n"))
    lines = [l for s in sh.sections for l in s.lines]
    assert [l.lyric for l in lines] == ["And Be a Dad", "Back to you"]       # words like "And", "Be", "a", "Dad" stay lyrics
    assert [[c for _i, c in l.chords] for l in lines] == [["A"], ["Am", "D"]]


def test_guess_key():
    ch = [parse_chord(x) for x in "G D Em C G D C G".split()]
    assert guess_key(ch) == (7, "major")


@pytest.fixture(scope="module")
def tone_audio():
    sr = 22050
    t = np.arange(int(sr * 5)) / sr
    a = np.zeros_like(t)
    def tone(f, t0, t1):
        m = (t >= t0) & (t < t1); env = np.minimum(1, (t[m] - t0) * 40) * np.minimum(1, (t1 - t[m]) * 20)
        return m, sum(np.sin(2 * np.pi * f * k * t[m]) / k for k in (1, 2, 3)) * env * 0.3
    for f, a0, a1 in ((261.63, 0.5, 2.0), (329.63, 0.5, 2.0), (392.0, 0.5, 2.0), (523.25, 3.0, 4.5)):
        m, y = tone(f, a0, a1); a[m] += y
    return a.astype(np.float32)


def test_transcribe_chord_and_melody(tone_audio):
    from tunespark.transcribe import Options, transcribe_audio
    r = transcribe_audio(tone_audio, Options(detect_tempo=False))
    got = sorted((round(n.start, 1), n.pitch) for n in r.notes)
    assert got == [(0.5, 60), (0.5, 64), (0.5, 67), (3.0, 72)]


def test_learn_page_wait_mode():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from tunespark.player import AudioEngine
    from tunespark.ui.learn import LearnPage
    e = AudioEngine(); w = LearnPage(e); w.resize(900, 800); w.show(); w.load(make_song())
    try:
        w.set_mode("wait"); w.play()
        t = time.time()
        while not w._waiting and time.time() - t < 3: app.processEvents(); time.sleep(0.01)
        assert w._waiting
        need = set(w._groups[w._wi][1]); before = w._wi
        w.external_key(next(iter(need)) + 1 if False else 1, True)               # wrong key: counted, doesn't advance
        assert w.misses == 1 and w._wi == before
        for p in need: w.external_key(p, True)
        assert w._wi == before + 1 and w.hits == len(need)
        lit = w.keys.targets
        assert isinstance(lit, dict)
    finally:
        w.pause(); e.shutdown()

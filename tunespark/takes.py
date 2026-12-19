"""Turning what you play on a keyboard into tidy notes (pure logic, no GUI).

* `TakeRecorder`  – collects note on/off (and the sustain pedal) while recording
* `clean_take`    – quantises timing, keeps a single melody line, fits the key
* `merge_take`    – drops the take into the song, replacing what it overlaps
* `StepEntry`     – "play note by note": each key press lands at the cursor
* `ChordCapture`  – hold a chord, let go, and it is named
"""
from __future__ import annotations

from dataclasses import dataclass

from .model import ChordEvent, Note, Project
from .theory import Chord, identify_chord

LOW, HIGH = 36, 96
CHORD_WINDOW = 0.07        # seconds: keys pressed this close together count as one chord


@dataclass
class RawNote:
    pitch: int
    vel: int
    start: float           # beats
    end: float


class TakeRecorder:
    """Collects played notes; times are in beats from the start of the song."""

    def __init__(self):
        self.open: dict[int, tuple[float, int]] = {}
        self.done: list[RawNote] = []
        self.pedal = False
        self._sustained: set[int] = set()

    def note_on(self, beat: float, pitch: int, vel: int):
        if pitch in self.open:                       # re-struck while pedal held
            self._close(pitch, beat)
        self._sustained.discard(pitch)
        self.open[pitch] = (beat, vel)

    def note_off(self, beat: float, pitch: int):
        if pitch not in self.open:
            return
        if self.pedal:
            self._sustained.add(pitch)
        else:
            self._close(pitch, beat)

    def set_pedal(self, beat: float, down: bool):
        self.pedal = down
        if not down:
            for p in list(self._sustained):
                self._close(p, beat)
            self._sustained.clear()

    def _close(self, pitch: int, beat: float):
        start, vel = self.open.pop(pitch)
        self.done.append(RawNote(pitch, vel, start, max(beat, start + 0.02)))

    def finish(self, end_beat: float) -> list[RawNote]:
        for p in list(self.open):
            self._close(p, end_beat)
        self._sustained.clear()
        return sorted(self.done, key=lambda n: (n.start, n.pitch))


def _fold(pitch: int, lo: int = LOW, hi: int = HIGH) -> int:
    while pitch < lo:
        pitch += 12
    while pitch > hi:
        pitch -= 12
    return pitch


def clean_take(raw: list[RawNote], project: Project, snap: float | None, magic: bool,
               octave: int = 0, bpm: float | None = None) -> tuple[list[Note], int]:
    """Quantise a take into a single melody line. Returns (notes, how many were nudged into the key)."""
    bpm = bpm or project.bpm
    total = project.total_beats
    win = CHORD_WINDOW * bpm / 60.0
    step = snap if snap else 0.0
    q = (lambda b: round(b / step) * step) if step else (lambda b: round(b * 48) / 48)
    minlen = step or 0.1

    # pick-up notes a hair early (before the song starts) land on beat 1; anything earlier is count-in noise
    items = [r for r in raw if r.start > -0.35]
    for r in items:
        r.start, r.end = max(0.0, r.start), max(0.0, r.end)

    # a chord, or a rolled chord, becomes its top note (the tune lives on top)
    items.sort(key=lambda r: r.start)
    groups: list[list[RawNote]] = []
    for r in items:
        if groups and r.start - groups[-1][0].start <= win:
            groups[-1].append(r)
        else:
            groups.append([r])
    picked = [max(g, key=lambda r: r.pitch) for g in groups]
    # (the earliest start in the group is the one that counts)
    for g, r in zip(groups, picked):
        r.start = g[0].start

    out: list[Note] = []
    for r in picked:
        s = q(r.start)
        e = q(r.end)
        d = max(minlen, e - s)
        if r.start >= total - 1e-6:
            continue                              # played after the song ended
        if s > total - minlen:
            s = max(0.0, total - minlen)          # rounded past the end: use the last slot
        d = min(d, total - s)
        out.append(Note(s, d, r.pitch, max(30, min(125, r.vel))))
    # one note per start; no overlaps
    out.sort(key=lambda n: (n.start, -n.pitch))
    uniq: list[Note] = []
    for n in out:
        if uniq and abs(uniq[-1].start - n.start) < 1e-6:
            continue
        uniq.append(n)
    for a, b in zip(uniq, uniq[1:]):
        if a.end > b.start:
            a.dur = max(0.05, b.start - a.start)
    # pitch fitting
    nudged = 0
    key = project.key
    for n in uniq:
        n.pitch = _fold(n.pitch + 12 * octave)
        if magic:
            fixed = _fold(key.nearest_in_scale(n.pitch))
            if fixed != n.pitch:
                nudged += 1
                n.pitch = fixed
    return uniq, nudged


def merge_take(project: Project, notes: list[Note]) -> int:
    """Put a take into the song; existing notes the take overlaps are replaced. Returns notes added."""
    if not notes:
        return 0
    lo = min(n.start for n in notes)
    hi = max(n.end for n in notes)
    for old in list(project.notes):
        if old.end > lo + 1e-6 and old.start < hi - 1e-6:
            project.notes.remove(old)
    for n in notes:
        project.add_note(n.start, n.dur, n.pitch, n.vel)
    return len(notes)


class StepEntry:
    """Type a tune one key at a time. The cursor moves along as you play.

    length=None means "auto": a note lasts as long as you hold the key.
    """

    def __init__(self):
        self.cursor = 0.0
        self._last: Note | None = None
        self._last_t = -1.0
        self._open: dict[int, tuple[Note, float]] = {}
        self.ended = False

    def press(self, project: Project, pitch: int, t: float, length: float | None, snap: float,
              magic: bool, octave: int = 0) -> str:
        """Returns 'added', 'chord' (merged into the previous key press), or 'full'."""
        raw = pitch
        pitch = _fold(pitch + 12 * octave)
        if magic:
            pitch = _fold(project.key.nearest_in_scale(pitch))
        # keys struck together: keep the highest one as the melody
        if self._last is not None and t - self._last_t <= CHORD_WINDOW and self._last in project.notes:
            if pitch > self._last.pitch:
                self._last.pitch = pitch
            self._last_t = t
            return "chord"
        if self.cursor >= project.total_beats - 1e-6:
            self.ended = True
            return "full"
        dur = length if length else snap
        dur = min(dur, project.total_beats - self.cursor)
        for old in list(project.notes):                   # typing over an old note replaces it
            if old.start < self.cursor + dur - 1e-6 and old.end > self.cursor + 1e-6:
                project.notes.remove(old)
        n = project.add_note(self.cursor, dur, pitch, 92)
        self._last, self._last_t = n, t
        self._open[raw] = (n, t)               # keyed by the key you pressed, not the snapped pitch
        self.cursor = min(project.total_beats, self.cursor + dur)
        return "added"

    def release(self, project: Project, pitch: int, t: float, length: float | None, snap: float,
                bpm: float):
        """In auto mode, the note becomes as long as the key was held."""
        if pitch not in self._open:
            return
        n, t0 = self._open.pop(pitch)
        if length is None and n in project.notes:
            held = (t - t0) * bpm / 60.0
            dur = max(snap, round(held / snap) * snap)
            dur = min(dur, project.total_beats - n.start)
            for old in list(project.notes):
                if old is not n and old.start > n.start and old.start < n.start + dur - 1e-6:
                    project.notes.remove(old)
            n.dur = dur
            self.cursor = n.end

    def rest(self, project: Project, length: float | None, snap: float):
        self.cursor = min(project.total_beats, self.cursor + (length or snap))

    def move_to(self, beat: float, snap: float):
        self.cursor = max(0.0, round(beat / snap) * snap)
        self._last = None
        self.ended = False

    def sync_to_end(self, project: Project):
        """After undo/redo: carry on after the last note."""
        self.cursor = max((n.end for n in project.notes), default=0.0)
        self._last = None
        self.ended = False


class ChordCapture:
    """Hold a chord, release: it is recognised. Remembers the best name seen while keys were down."""

    def __init__(self):
        self.down: set[int] = set()
        self.peak: set[int] = set()

    def press(self, pitch: int):
        if not self.down:
            self.peak = set()
        self.down.add(pitch)
        self.peak |= self.down

    def release(self, pitch: int) -> Chord | None:
        """Returns the chord once the last key comes up."""
        self.down.discard(pitch)
        if not self.down:
            c = identify_chord(self.peak)
            self.peak = set()
            return c
        return None

    def current(self) -> Chord | None:
        return identify_chord(self.down)


def set_chord_at(project: Project, beat: float, chord: Chord) -> ChordEvent | None:
    """Lock `chord` into the chord slot under `beat`; builds the chord lane first if it's empty."""
    from . import chords as chordlib
    if not project.chords:
        project.chords = chordlib.auto_chords(project, respect_locks=False)
    ce = project.chord_at(beat)
    if ce is None:
        return None
    ce.root, ce.quality, ce.locked = chord.root, chord.quality, True
    return ce

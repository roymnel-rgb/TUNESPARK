"""Music theory helpers: keys, scales, chords, key detection.

Everything here is plain Python (+numpy for key detection) so it can be
unit-tested without a GUI.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

NOTE_SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
NOTE_FLAT = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]

SCALES = {
    "major": [0, 2, 4, 5, 7, 9, 11],
    "minor": [0, 2, 3, 5, 7, 8, 10],
}

# keys that are conventionally written with flats
_FLAT_MAJOR = {5, 10, 3, 8, 1, 6}
_FLAT_MINOR = {2, 7, 0, 5, 10, 3}

QUALITY = {
    "maj": (0, 4, 7),
    "min": (0, 3, 7),
    "dim": (0, 3, 6),
    "maj7": (0, 4, 7, 11),
    "min7": (0, 3, 7, 10),
    "dom7": (0, 4, 7, 10),
    "hdim": (0, 3, 6, 10),
}
SUFFIX = {"maj": "", "min": "m", "dim": "dim", "maj7": "maj7",
          "min7": "m7", "dom7": "7", "hdim": "m7b5"}

_INTERVALS_TO_QUALITY = {v: k for k, v in QUALITY.items()}      # (chord *recognition* only knows the basic seven)

# Extra colours that come from chord charts (not used by the automatic chord finder).
EXTRA_QUALITY = {
    "sus2": (0, 2, 7), "sus4": (0, 5, 7), "add9": (0, 4, 7, 14), "6": (0, 4, 7, 9), "min6": (0, 3, 7, 9),
    "aug": (0, 4, 8), "dom9": (0, 4, 7, 10, 14), "maj9": (0, 4, 7, 11, 14), "min9": (0, 3, 7, 10, 14),
    "7sus4": (0, 5, 7, 10), "dom11": (0, 4, 7, 10, 14, 17), "dom13": (0, 4, 7, 10, 14, 21),
    "madd9": (0, 3, 7, 14), "dim7": (0, 3, 6, 9), "maj6_9": (0, 4, 7, 9, 14), "aug7": (0, 4, 8, 10),
    "min11": (0, 3, 7, 10, 14, 17), "5": (0, 7),
}
EXTRA_SUFFIX = {"sus2": "sus2", "sus4": "sus4", "add9": "add9", "6": "6", "min6": "m6", "aug": "aug", "dom9": "9",
                "maj9": "maj9", "min9": "m9", "7sus4": "7sus4", "dom11": "11", "dom13": "13", "madd9": "madd9",
                "dim7": "dim7", "maj6_9": "6/9", "aug7": "aug7", "min11": "m11", "5": "5"}
EXTRA_BASIC = {"sus2": "maj", "sus4": "maj", "add9": "maj", "6": "maj", "min6": "min", "aug": "maj", "dom9": "dom7",
               "maj9": "maj7", "min9": "min7", "7sus4": "dom7", "dom11": "dom7", "dom13": "dom7", "madd9": "min",
               "dim7": "dim", "maj6_9": "maj", "aug7": "dom7", "min11": "min7", "5": "maj"}
QUALITY.update(EXTRA_QUALITY)
SUFFIX.update(EXTRA_SUFFIX)


def note_name(pc: int, flats: bool = False) -> str:
    return (NOTE_FLAT if flats else NOTE_SHARP)[pc % 12]


def pitch_name(midi: int, flats: bool = False) -> str:
    return f"{note_name(midi, flats)}{midi // 12 - 1}"


@dataclass(frozen=True)
class Chord:
    root: int
    quality: str = "maj"

    @property
    def intervals(self):
        return QUALITY[self.quality]

    @property
    def pcs(self) -> tuple[int, ...]:
        return tuple((self.root + i) % 12 for i in self.intervals)

    def name(self, flats: bool = False) -> str:
        return note_name(self.root, flats) + SUFFIX[self.quality]

    def spoken(self, flats: bool = False) -> str:
        words = {"maj": "major", "min": "minor", "dim": "diminished",
                 "maj7": "major 7th", "min7": "minor 7th", "dom7": "dominant 7th",
                 "hdim": "half-diminished"}
        w = words.get(self.quality) or SUFFIX.get(self.quality, "")
        return f"{note_name(self.root, flats)} {w}".strip()

    def tone_names(self, flats: bool = False) -> list[str]:
        return [note_name(p, flats) for p in self.pcs]

    def triad(self) -> "Chord":
        q = {"maj7": "maj", "dom7": "maj", "min7": "min", "hdim": "dim"}.get(self.quality, self.quality)
        if q in EXTRA_BASIC:
            q = EXTRA_BASIC[q]
            q = {"maj7": "maj", "dom7": "maj", "min7": "min"}.get(q, q)
        return Chord(self.root, q)


@dataclass(frozen=True)
class Key:
    root: int = 0
    mode: str = "major"

    @property
    def scale(self) -> list[int]:
        return [(self.root + i) % 12 for i in SCALES[self.mode]]

    @property
    def flats(self) -> bool:
        return self.root in (_FLAT_MAJOR if self.mode == "major" else _FLAT_MINOR)

    @property
    def label(self) -> str:
        return f"{note_name(self.root, self.flats)} {self.mode}"

    def in_scale(self, pitch: int) -> bool:
        return (pitch % 12) in self.scale

    def degree(self, pc: int) -> int | None:
        """1..7 scale degree of a pitch class, or None."""
        pc %= 12
        sc = self.scale
        return sc.index(pc) + 1 if pc in sc else None

    def allowed_pcs(self) -> set[int]:
        """Pitch classes that sound 'normal' in this key (minor allows the raised 7th)."""
        s = set(self.scale)
        if self.mode == "minor":
            s.add((self.root + 11) % 12)
        return s

    def nearest_in_scale(self, pitch: int, prefer: int | None = None) -> int:
        """Closest pitch that is in the scale. `prefer` is a pitch to stay near on ties."""
        if self.in_scale(pitch):
            return pitch
        best = None
        for d in (1, 2):
            for cand in (pitch - d, pitch + d):
                if self.in_scale(cand):
                    if best is None:
                        best = cand
                    elif prefer is not None and abs(cand - prefer) < abs(best - prefer):
                        best = cand
            if best is not None:
                return best
        return pitch

    def scale_step(self, pitch: int, steps: int) -> int:
        """Move `steps` scale degrees up/down from a pitch (snapping into scale first)."""
        p = self.nearest_in_scale(pitch)
        direction = 1 if steps > 0 else -1
        for _ in range(abs(steps)):
            p += direction
            while not self.in_scale(p):
                p += direction
        return p

    def diatonic_chords(self, rich: bool = False) -> list[tuple[int, Chord]]:
        """Chords that live naturally in the key as (degree, Chord)."""
        sc = self.scale
        out: list[tuple[int, Chord]] = []
        for i in range(7):
            r = sc[i]
            third = (sc[(i + 2) % 7] - r) % 12
            fifth = (sc[(i + 4) % 7] - r) % 12
            seventh = (sc[(i + 6) % 7] - r) % 12
            tri = _INTERVALS_TO_QUALITY.get((0, third, fifth))
            if tri is None:
                continue
            if rich:
                q7 = _INTERVALS_TO_QUALITY.get((0, third, fifth, seventh))
                out.append((i + 1, Chord(r, q7 or tri)))
            else:
                out.append((i + 1, Chord(r, tri)))
        if self.mode == "minor":
            # the major V (harmonic minor) is the classic strong ending
            v = Chord(sc[4], "dom7" if rich else "maj")
            out = [(d, c) for d, c in out if d != 5] + [(5, v)]
            # keep the natural minor v as an extra colour
            out.append((5, Chord(sc[4], "min7" if rich else "min")))
        return out

    def numeral(self, chord: Chord) -> str:
        d = self.degree(chord.root)
        romans = ["I", "II", "III", "IV", "V", "VI", "VII"]
        if d is None:
            return "?"
        base = romans[d - 1]
        if chord.quality in ("min", "min7", "dim", "hdim"):
            base = base.lower()
        if chord.quality in ("dim", "hdim"):
            base += "°"
        if chord.quality in ("maj7",):
            base += "maj7"
        elif chord.quality in ("dom7", "min7"):
            base += "7"
        return base

    def chord_feeling(self, chord: Chord) -> str:
        """A beginner-friendly one-liner about what the chord does."""
        d = self.degree(chord.root)
        major = self.mode == "major"
        quality_minor = chord.quality in ("min", "min7", "dim", "hdim")
        if d == 1:
            return "Home base: feels settled and finished." if major else "Home base: moody, but settled."
        if d == 2:
            return "Gentle and flowing; it likes to lead onward."
        if d == 3:
            return "Dreamy and floating, a soft colour change." if major else "A bright lift out of the gloom."
        if d == 4:
            return "Open and hopeful, like a deep breath." if major else "Wistful and a little sad."
        if d == 5:
            if quality_minor:
                return "Smooth and subtle, a gentler way to travel."
            return "Tension! It really wants to go home."
        if d == 6:
            return "Emotional and bittersweet." if major else "Warm and hopeful, a big open feeling."
        if d == 7:
            return "Tense and unstable; use it sparingly." if major else "Heroic push; great before the home chord."
        return "A colourful guest chord."


KEY_CHOICES: list[Key] = [Key(r, m) for m in ("major", "minor") for r in range(12)]


# --- key detection (Krumhansl-Schmuckler) ---------------------------------
_MAJ_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MIN_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def detect_key(notes) -> tuple[Key, float]:
    """Best-fitting key for the melody and a 0..1 confidence."""
    hist = np.zeros(12)
    for n in notes:
        hist[n.pitch % 12] += n.dur
    if hist.sum() <= 0:
        return Key(0, "major"), 0.0
    scores = []
    for mode, prof in (("major", _MAJ_PROFILE), ("minor", _MIN_PROFILE)):
        for r in range(12):
            rolled = np.roll(prof, r)
            c = np.corrcoef(hist, rolled)[0, 1]
            scores.append((0.0 if np.isnan(c) else c, Key(r, mode)))
    scores.sort(key=lambda t: -t[0])
    best, second = scores[0], scores[1]
    conf = float(max(0.0, min(1.0, 0.5 + (best[0] - second[0]) * 4 + (best[0] - 0.5) * 0.5)))
    return best[1], conf


def identify_chord(pitches) -> "Chord | None":
    """Name the chord a set of held MIDI notes spells (3+ different notes), or None."""
    pitches = sorted(set(int(p) for p in pitches))
    pcs = {p % 12 for p in pitches}
    if len(pcs) < 3:
        return None
    bass = pitches[0] % 12
    roots = sorted(pcs, key=lambda r: (r != bass, r))        # prefer the lowest note as the root
    for root in roots:
        rel = tuple(sorted((pc - root) % 12 for pc in pcs))
        q = _INTERVALS_TO_QUALITY.get(rel)
        if q:
            return Chord(root, q)
    return None

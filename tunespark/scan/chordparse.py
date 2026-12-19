"""Chord symbols as printed on worship / lead sheets  ->  something TuneSpark can play."""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..theory import EXTRA_QUALITY, NOTE_FLAT, NOTE_SHARP, QUALITY, Chord

_ROOT = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_ACC = {"#": 1, "♯": 1, "b": -1, "♭": -1}
BAR_TOKENS = {"|", "||", "|:", ":|", "/", "//", "%", "‖", "｜", "I", "l"}   # I and l are handled separately


@dataclass(frozen=True)
class Parsed:
    root: int
    quality: str                 # key of theory.QUALITY
    bass: int | None = None      # slash-chord bass pitch class
    text: str = ""               # normalised display text, e.g. "Dm7/G"
    approx: bool = False         # we had to simplify something (e.g. a #11 alteration)

    @property
    def chord(self) -> Chord:
        return Chord(self.root, self.quality)


def _pc(letter: str, acc: str) -> int:
    return (_ROOT[letter.upper()] + _ACC.get(acc, 0)) % 12


_SLASH = re.compile(r"/([A-Ga-g])([#b♯♭]?)$")


def parse_chord(tok: str) -> Parsed | None:
    """Parse one chord token. Returns None if it isn't a chord."""
    t = tok.strip().strip(",;")
    t = re.sub(r"[Δ∆](?!\d)", "maj7", t)
    t = t.replace("♯", "#").replace("♭", "b").replace("Δ", "maj").replace("∆", "maj").replace("°", "dim").replace("ø", "m7b5").replace("º", "dim")
    if not t:
        return None
    paren = ""
    if t.startswith("(") and t.endswith(")") and len(t) > 2:
        t = t[1:-1]
    if not re.match(r"^[A-G]", t):
        return None
    bass = None
    m = _SLASH.search(t)
    if m:
        bass = _pc(m.group(1), m.group(2))
        t = t[:m.start()]
    elif re.search(r"/[1-9]$", t):                     # "C/E" is typical; "G/B" fine; "C/4"? not a chord
        return None
    root = _pc(t[0], t[1] if len(t) > 1 and t[1] in "#b" else "")
    i = 2 if len(t) > 1 and t[1] in "#b" else 1
    # "Bb" vs "B" + "b5": a 'b' after B/E/A etc. is a flat when followed by end/other quality letter
    rest = t[i:]
    q = _parse_quality(rest)
    if q is None:
        return None
    qual, approx = q
    name = NOTE_SHARP[root] if "#" in t[:2] or "b" not in t[:2] else NOTE_FLAT[root]
    disp = name + _display_suffix(qual, rest) + (("/" + (NOTE_FLAT[bass] if "b" in tok[-2:] else NOTE_SHARP[bass])) if bass is not None else "")
    return Parsed(root, qual, bass, disp, approx)


def _display_suffix(qual: str, rest: str) -> str:
    from ..theory import SUFFIX
    return SUFFIX.get(qual, "")


def _parse_quality(s: str) -> tuple[str, bool] | None:
    """Rest-of-symbol after the root -> (quality key, approximated?)."""
    s = s.strip()
    approx = False
    if s == "":
        return "maj", False
    # strip parenthesised extras "(add9)" "(b5)" -> treated as plain text
    s = s.replace("(", "").replace(")", "")
    low = s
    minor = False
    maj = False
    dim = False
    aug = False
    hdim = False
    ext = 0
    sus = None
    add = set()
    alt = []
    m = re.match(r"^(m7b5|min7b5|-7b5)", low)
    if m:
        return "hdim", False
    i = 0
    # major / minor marker
    if re.match(r"^(maj|Maj|MAJ|M(?=\d))", low):
        maj = True
        low = re.sub(r"^(maj|Maj|MAJ|M)", "", low, count=1)
    elif re.match(r"^(min|mi|m(?!aj)|-)", low):
        minor = True
        low = re.sub(r"^(min|mi|m|-)", "", low, count=1)
    # the rest in any order
    rem = low
    guard = 0
    while rem and guard < 12:
        guard += 1
        mm = re.match(r"^(dim|aug|sus2|sus4|sus|add(?:2|4|9|11)|maj|M|\+|13|11|9|7|6|5|69|6/9|b5|#5|b9|#9|#11|b13|no3|2|4)", rem)
        if not mm:
            return None
        tok = mm.group(1)
        rem = rem[len(tok):]
        if tok == "dim":
            dim = True
        elif tok in ("aug", "+"):
            aug = True
        elif tok.startswith("sus"):
            sus = tok if tok != "sus" else "sus4"
        elif tok.startswith("add"):
            add.add(tok[3:])
        elif tok in ("maj", "M"):
            maj = True
        elif tok in ("13", "11", "9", "7"):
            ext = max(ext, int(tok))
        elif tok in ("6", "69", "6/9"):
            ext = ext or 0
            add.add("6" if tok == "6" else "69")
        elif tok == "5":
            add.add("power")
        elif tok in ("b5", "#5", "b9", "#9", "#11", "b13", "no3"):
            alt.append(tok)
            approx = True
        elif tok in ("2", "4"):
            add.add(tok)
    if "power" in add and not (minor or maj or ext or dim or aug or sus):
        return "5", False
    if dim:
        return ("dim7" if ext == 7 else "dim"), False
    if aug:
        return ("aug7" if ext == 7 else "aug"), approx
    if minor:
        if ext >= 11:
            return "min11", approx
        if ext == 9:
            return "min9", approx
        if ext == 7:
            return ("min7", approx) if not maj else ("min7", True)
        if "69" in add or "6" in add:
            return "min6", approx
        if "9" in add:
            return "madd9", approx
        return "min", approx or bool(add - {"9", "6", "69"})
    if sus:
        if ext >= 7:
            return "7sus4", approx or sus == "sus2"
        return ("sus2" if sus == "sus2" else "sus4"), approx
    if maj:
        if ext >= 9:
            return "maj9", approx
        if ext == 7 or ext == 0 and False:
            return "maj7", approx
        if ext == 0 and ("9" in add):
            return "add9", approx
        if ext == 0 and not add:                       # "Cmaj" == C
            return "maj", approx
        return "maj7", True
    if ext == 13:
        return "dom13", approx
    if ext == 11:
        return "dom11", approx
    if ext == 9:
        return "dom9", approx
    if ext == 7:
        return "dom7", approx
    if "69" in add:
        return "maj6_9", approx
    if "6" in add:
        return "6", approx
    if "9" in add or "2" in add:
        return "add9", approx or "2" in add
    if "4" in add or "11" in add:
        return "sus4", True
    return "maj", approx


# --------------------------------------------------------------- Nashville numbers
_NASH = re.compile(r"^([b#♭♯]?)([1-7])(m|min|-|maj7|M7|7|sus4|sus|sus2|add9|dim|aug|\+|m7|9|6)?(?:/([b#♭♯]?[1-7]))?$")
_MAJ_STEPS = [0, 2, 4, 5, 7, 9, 11]


def parse_nashville(tok: str, key_root: int) -> Parsed | None:
    m = _NASH.match(tok.strip())
    if not m:
        return None
    acc, deg, suf, bass = m.groups()
    r = (key_root + _MAJ_STEPS[int(deg) - 1] + _ACC.get(acc, 0)) % 12
    sym = NOTE_SHARP[r] + (suf or "")
    p = parse_chord(sym)
    if p and bass:
        b = (key_root + _MAJ_STEPS[int(bass[-1]) - 1] + _ACC.get(bass[0], 0 if bass[0].isdigit() else 0)) % 12
        p = Parsed(p.root, p.quality, b, p.text + "/" + NOTE_SHARP[b], p.approx)
    return p


# ------------------------------------------------------------ OCR repair
_ROOT_FIX = {"0": "D", "O": "D", "o": "D", "8": "B", "6": "G", "(": "C", "[": "C", "ß": "B", "€": "E", "£": "E",
             "4": "A", "Ä": "A", "H": "B", "I": "", "l": ""}
_SUFFIX_FIX = [("rn", "m"), ("rnaj", "maj"), ("5us", "sus"), ("su5", "sus"), ("sus_", "sus"), ("S", "5"), ("l", "1"),
               ("I", "1"), ("O", "0"), ("o", "0"), ("ff", "#"), ("tt", "#"), ("H", "#"), ("$", "#"), ("£", "#"), ("é", "e"),
               ("m aj", "maj"), ("mai", "maj"), ("maj1", "maj7"), ("miaj", "maj"), ("dirn", "dim"), ("sus 4", "sus4")]


_CONFUSE = {"G": "s", "5": "s", "S": "s", "l": "17", "I": "1", "O": "0", "o": "0", "Z": "2", "z": "2",
            "q": "9", "g": "9", "T": "7", "ß": "b", "B": "8", "i": "1"}


def repair_token(tok: str) -> list[str]:
    """Plausible corrections of a token that doesn't parse (most likely first)."""
    out: list[str] = []
    t = tok.strip()
    cands = {t}
    if t and t[0] in _ROOT_FIX and _ROOT_FIX[t[0]]:
        cands.add(_ROOT_FIX[t[0]] + t[1:])
    for a, b in _SUFFIX_FIX:
        for c in list(cands):
            if a in c:
                cands.add(c.replace(a, b))
    for c in list(cands):
        c2 = c.replace("—", "-").replace("–", "-").replace("’", "").replace("'", "").replace("`", "")
        cands.add(c2)
        if len(c2) > 1 and c2[1] in "hn" and c2[0] in "ABCDEFG":           # "Bh" ~ "Bb", "Cn"
            cands.add(c2[0] + "b" + c2[2:])
        if len(c2) > 1 and c2[1] in "4":
            cands.add(c2[0] + "#" + c2[2:])
        if len(c2) > 1 and c2[0] in "ABCDEFG" and c2[1].lower() == "m" and c2[1] != "m":
            cands.add(c2[0] + "m" + c2[2:])
    mm = re.match(r"^([A-G][#b]?[^/IlL|1]*)[IlL|1\\]([A-G][#b]?)$", t)
    if mm:                                               # the slash of a slash chord read as I / l / 1
        cands.add(mm.group(1) + "/" + mm.group(2))
    for c in list(cands):                              # one-character look-alikes
        if len(c) > 1:
            for i in range(1, len(c)):
                for rep in _CONFUSE.get(c[i], ()):
                    cands.add(c[:i] + rep + c[i + 1:])
        if c.endswith("su") and len(c) > 2:            # 'Dsu' = 'Dsus4' with letters lost
            cands.add(c + "s4")
        if c and c[0] in "abcdefg":                    # OCR can't tell 'c' from 'C'
            cands.add(c[0].upper() + c[1:])
    for c in cands:
        if c != t and parse_chord(c):
            out.append(c)
    return sorted(out, key=lambda c: (abs(len(c) - len(t)), c))


def diatonic_set(key_root: int, minor: bool) -> set[int]:
    steps = [0, 2, 3, 5, 7, 8, 10] if minor else _MAJ_STEPS
    return {(key_root + s) % 12 for s in steps}


def guess_key(chords: list[Parsed]) -> tuple[int, str] | None:
    """Key whose scale holds the most chord roots (+ bonus for the first/last chord, a decent tonic hint)."""
    if len(chords) < 2:
        return None
    best, score = None, -1.0
    for r in range(12):
        for mode in ("major", "minor"):
            dia = diatonic_set(r, mode == "minor")
            sc = 0.0
            for c in chords:
                tones = set(c.chord.pcs)
                sc += 1.0 if c.root in dia else -0.5
                if tones <= dia:
                    sc += 0.4
            first, last = chords[0], chords[-1]
            if first.root == r:
                sc += 1.5
            if last.root == r:
                sc += 1.5
            if mode == "minor" and chords[0].quality.startswith("min") and chords[0].root == r:
                sc += 0.5
            if sc > score:
                best, score = (r, mode), sc
    return best

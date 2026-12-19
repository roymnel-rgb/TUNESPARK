"""Worship / lead-sheet reading: picture, PDF or pasted text  ->  sections, lyrics and chords  ->  a song.

Pipeline:  OCR (word boxes)  ->  rows  ->  chord row / lyric row / heading / info  ->  chords lined up with
the words they sit above  ->  ChordPro text (editable)  ->  a TuneSpark Project or a play-along Song.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..theory import NOTE_FLAT, NOTE_SHARP, Chord
from .chordparse import Parsed, guess_key, parse_chord, parse_nashville, repair_token

SECTION_RE = re.compile(
    r"^\W*(?:\[|\()?\s*((?:pre[- ]?chorus|chorus|verse|bridge|intro|outro|ending|tag|turn(?:around)?|interlude|instrumental|"
    r"refrain|vamp|hook|coda|solo|post[- ]?chorus|channel|breakdown|build|v|c|b|pc)\s*\d*[a-z]?)"
    r"\s*(?:\]|\))?\s*(?:[:\-–—]\s*)?(?:\(?\s*(?:x\s*\d+|\d+\s*x|repeat.*)\s*\)?)?\s*$", re.I)
INFO_RE = re.compile(r"^\W*(key|capo|tempo|bpm|time|ccli|words|music|©|copyright|artist|by|written|arr)\b", re.I)
KEY_RE = re.compile(r"\bkey(?:\s+of)?\s*[:=]?\s*([A-G][#b♯♭]?m?)\b", re.I)
CAPO_RE = re.compile(r"\bcapo\s*[:=]?\s*(\d{1,2})", re.I)
BPM_RE = re.compile(r"(?:\b(?:bpm|tempo)\s*[:=]?\s*(\d{2,3})|(\d{2,3})\s*bpm)", re.I)
NC = {"N.C.", "NC", "N.C", "n.c.", "(N.C.)"}
BAR = re.compile(r"^[|:/\\\-–—_.•·*]+$")


@dataclass
class Tok:
    text: str
    xs: float
    xe: float

    @property
    def xc(self) -> float:
        return (self.xs + self.xe) / 2


@dataclass
class Row:
    toks: list[Tok]
    y: float
    h: float = 0.0

    @property
    def text(self) -> str:
        return " ".join(t.text for t in self.toks)


@dataclass
class Line:
    lyric: str = ""
    chords: list[tuple[int, str]] = field(default_factory=list)      # (character index in lyric, chord text)
    bars: list[int] = field(default_factory=list)                    # for chord-only lines: bar-line positions (token index)


@dataclass
class Section:
    name: str = ""
    lines: list[Line] = field(default_factory=list)


@dataclass
class ChordSheet:
    title: str = ""
    key: str = ""
    capo: int = 0
    bpm: int = 0
    sections: list[Section] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    stats: dict = field(default_factory=dict)


# -------------------------------------------------------------------------------------- rows from OCR
_W = {c: 0.5 for c in "iljtf.,;:'|!()[] I"}
_W.update({c: 1.55 for c in "mwMW@"})
_W.update({c: 1.15 for c in "ABCDEFGHJKLNOPQRSTUVXYZ"})


def _weights(s: str) -> list[float]:
    return [_W.get(c, 1.0) for c in s]


def tokens_from_box(text: str, x0: float, x1: float) -> list[Tok]:
    w = _weights(text)
    tot = sum(w) or 1.0
    out = []
    for m in re.finditer(r"\S+", text):
        a = sum(w[:m.start()]) / tot
        b = sum(w[:m.end()]) / tot
        out.append(Tok(m.group(0), x0 + a * (x1 - x0), x0 + b * (x1 - x0)))
    return out


def rows_from_boxes(boxes: list[tuple[str, float, float, float, float]]) -> list[Row]:
    """boxes = (text, x0, y0, x1, y1). Boxes on the same baseline are merged into one row."""
    if not boxes:
        return []
    hs = sorted(b[4] - b[2] for b in boxes)
    med = hs[len(hs) // 2] or 10.0
    items = sorted(boxes, key=lambda b: (b[2] + b[4]) / 2)
    rows: list[list] = []
    for b in items:
        yc = (b[2] + b[4]) / 2
        if rows and abs(yc - rows[-1][0]) < 0.55 * med:
            rows[-1][1].append(b)
            rows[-1][0] = (rows[-1][0] * (len(rows[-1][1]) - 1) + yc) / len(rows[-1][1])
        else:
            rows.append([yc, [b]])
    out = []
    for yc, bs in rows:
        toks = []
        for text, x0, y0, x1, y1 in sorted(bs, key=lambda b: b[1]):
            toks.extend(tokens_from_box(text, x0, x1))
        out.append(Row(toks, yc, max(b[4] - b[2] for b in bs)))
    return out


def rows_from_text(text: str) -> list[Row]:
    """Pasted text: monospace columns are the x positions."""
    rows = []
    for i, ln in enumerate(text.replace("\t", "    ").splitlines()):
        toks = [Tok(m.group(0), m.start(), m.end()) for m in re.finditer(r"\S+", ln)]
        rows.append(Row(toks, float(i), 1.0))
    return rows


# ---------------------------------------------------------------------------------------- classify
def _clean(t: str) -> str:
    return t.strip().strip("()[]{},;:")


def _is_bar(t: str) -> bool:
    return bool(BAR.match(t)) or t in ("I", "l", "1") and False


def row_chord_stats(row: Row, key_root: int | None = None):
    n_chord = n_bad = n_other = 0
    for t in row.toks:
        s = t.text
        if BAR.match(s) or s in NC or s.upper() in ("N.C.", "NC", "%", "x2", "X2", "2x", "(x2)", "→", "->", "~"):
            n_other += 1
        elif parse_chord(_clean(s)) or parse_chord(s):
            n_chord += 1
        elif split_glued(s):
            n_chord += len(split_glued(s))
        else:
            n_bad += 1
    return n_chord, n_bad, n_other


def split_glued(tok: str) -> list[str] | None:
    """'Bbsus4Bb' -> ['Bbsus4', 'Bb'] (OCR often glues chords that are close together)."""
    t = _clean(tok)
    if len(t) < 3 or parse_chord(t):
        return None
    for i in range(1, len(t) - 0):
        if t[i] in "ABCDEFG" and t[i - 1] not in "/":
            a, b = t[:i], t[i:]
            if parse_chord(a) or (len(a) > 2 and repair_token(a)):
                if parse_chord(b) or (len(b) > 2 and repair_token(b)):
                    return [a, b]
                rest = split_glued(b)
                if rest:
                    return [a] + rest
    return None


def classify(row: Row, nxt: Row | None) -> str:
    """'blank' | 'section' | 'info' | 'chords' | 'lyric'"""
    if not row.toks:
        return "blank"
    txt = row.text.strip()
    if SECTION_RE.match(txt):
        return "section"
    if INFO_RE.match(txt) and not parse_chord(row.toks[0].text):
        return "info"
    if re.match(r"^(key|capo|bpm|tempo)\b", txt, re.I):
        return "info"
    nc, nb, no = row_chord_stats(row)
    total = nc + nb
    if nc == 0:
        return "lyric"
    # single bare letters (A, E, D …) are very often words: need company or a chord-ish shape
    if nc == 1 and total == 1:
        tok = row.toks[0].text
        bare = re.fullmatch(r"[A-G][#b]?", _clean(tok)) is not None
        if bare and tok in ("A", "a") and nxt is not None and classify_quick(nxt) == "lyric" and row.toks[0].xs > 0:
            return "chords"
        if bare and tok in ("A",) and (nxt is None or classify_quick(nxt) != "lyric"):
            return "lyric"
        return "chords"
    # lyric lines such as "A Bb" are improbable; "Be a Dad" contains non-chords
    if nb == 0 or nc >= 2 * nb:
        return "chords"
    # OCR'd chord row with damaged tokens: let repair decide if repairs make most tokens parse
    fixed = sum(1 for t in row.toks if not parse_chord(_clean(t.text)) and repair_token(_clean(t.text)))
    if nc + fixed >= 0.75 * total and nc >= 1:
        return "chords"
    return "lyric"


def classify_quick(row: Row) -> str:
    if not row.toks:
        return "blank"
    nc, nb, no = row_chord_stats(row)
    return "chords" if nc and nb == 0 else "lyric"


# ----------------------------------------------------------------------------------------- building
def build_sheet(rows: list[Row], nashville_key: int | None = None) -> ChordSheet:
    sheet = ChordSheet()
    cur = Section("")
    sheet.sections.append(cur)
    stats = {"chord_tokens": 0, "repaired": 0, "unreadable": 0}
    seen_chords: list[Parsed] = []
    pending: Row | None = None
    title_done = False
    kinds = [classify(r, rows[i + 1] if i + 1 < len(rows) else None) for i, r in enumerate(rows)]
    # title: first non-empty lyric-ish row before any chord/section, if it is clearly bigger text
    med_h = sorted(r.h for r in rows)[len(rows) // 2] if rows else 0
    for i, (r, k) in enumerate(zip(rows, kinds)):
        if k in ("blank",):
            continue
        txt = r.text.strip()
        if not title_done:
            title_done = True
            if k == "lyric" and (r.h > 1.25 * med_h or (med_h == 1.0 and i == 0 and len(txt) < 60)) and len(txt) < 80:
                sheet.title = re.sub(r"\s+", " ", txt)
                continue
        if k == "info":
            m = KEY_RE.search(txt)
            if m:
                sheet.key = m.group(1)[0].upper() + m.group(1)[1:]
            m = CAPO_RE.search(txt)
            if m:
                sheet.capo = int(m.group(1))
            m = BPM_RE.search(txt)
            if m:
                sheet.bpm = int(m.group(1) or m.group(2))
            continue
        if k == "section":
            m = SECTION_RE.match(txt)
            name = _norm_section(m.group(1)) if m else txt
            cur = Section(name)
            sheet.sections.append(cur)
            continue
        if k == "chords":
            ch_row = r
            nxt = rows[i + 1] if i + 1 < len(rows) else None
            nk = kinds[i + 1] if i + 1 < len(rows) else "blank"
            line = Line()
            if nk == "lyric" and nxt is not None and not _looks_like_heading_text(nxt.text):
                line = _align(ch_row, nxt, stats, seen_chords)
                kinds[i + 1] = "consumed"
            else:
                line = _chords_only(ch_row, stats, seen_chords)
            cur.lines.append(line)
            continue
        if k == "lyric":
            cur.lines.append(Line(lyric=re.sub(r"\s+", " ", txt)))
    sheet.sections = [s for s in sheet.sections if s.lines or s.name]
    sheet.stats = stats
    if not sheet.key and len(seen_chords) >= 3:
        g = guess_key(seen_chords)
        if g:
            sheet.key = NOTE_SHARP[g[0]] + ("m" if g[1] == "minor" else "")
            sheet.warnings.append(f"The page doesn't say what key it's in, so I guessed {sheet.key}{' (minor)' if g[1]=='minor' else ''} from the chords.")
    if stats["unreadable"]:
        sheet.warnings.append(f"{stats['unreadable']} chord(s) looked damaged and I couldn't fix them – they're marked with ? in the text. Please check them.")
    if stats["repaired"]:
        sheet.warnings.append(f"I fixed {stats['repaired']} chord(s) that were probably misread (like 'rn' for 'm'). Worth a quick look.")
    return sheet


def _looks_like_heading_text(t: str) -> bool:
    return bool(SECTION_RE.match(t.strip()))


def _norm_section(s: str) -> str:
    s = re.sub(r"\s+", " ", s.strip())
    s = re.sub(r"(?i)^pc\b", "Pre-Chorus", s)
    s = re.sub(r"(?i)^v\b\s*", "Verse ", s)
    s = re.sub(r"(?i)^c\b\s*", "Chorus ", s)
    s = re.sub(r"(?i)^b\b\s*", "Bridge ", s)
    s = re.sub(r"(?i)pre[- ]?chorus", "Pre-Chorus", s)
    return s[:1].upper() + s[1:]


def _chord_tokens(row: Row, stats: dict, seen: list[Parsed]):
    """-> list of (text, x_start, bar_before)"""
    out = []
    bar = False
    for t in row.toks:
        s = t.text
        if BAR.match(s) or s in ("%",) or s in ("x2", "X2", "(x2)", "2x", "→", "->", "~"):
            if s == "%" and out:
                out.append((out[-1][0], t.xs, bar))
                bar = False
            elif s != "%":
                bar = True
            continue
        if s.startswith("|"):
            bar = True
        pieces = [x for x in re.split(r"[|]+", s) if x]
        parts: list[tuple[str, float]] = []
        for pc in pieces:
            g = split_glued(pc)
            if g:
                w = _weights(pc)
                tot = sum(w) or 1.0
                pos = 0
                for part in g:
                    parts.append((part, t.xs + sum(w[:pos]) / tot * (t.xe - t.xs)))
                    pos += len(part)
            else:
                parts.append((pc, t.xs))
        for piece, xpos in parts:
            if piece in NC or piece.upper() in ("N.C.", "NC"):
                out.append(("N.C.", xpos, bar))
                bar = False
                continue
            p = parse_chord(_clean(piece)) or parse_chord(piece)
            stats["chord_tokens"] += 1
            if p is None:
                fixes = repair_token(_clean(piece))
                if fixes:
                    stats["repaired"] += 1
                    p = parse_chord(fixes[0])
                    out.append((p.text, xpos, bar))
                    seen.append(p)
                else:
                    stats["unreadable"] += 1
                    out.append(("?" + piece, xpos, bar))
                bar = False
                continue
            seen.append(p)
            out.append((p.text, xpos, bar))
            bar = False
        if s.endswith("|"):
            bar = True
    return out


def _keep_raw(piece: str, p: Parsed) -> bool:
    return False


def _chords_only(row: Row, stats, seen) -> Line:
    toks = _chord_tokens(row, stats, seen)
    line = Line("")
    for i, (txt, xc, bar) in enumerate(toks):
        line.chords.append((i, txt))
        if bar:
            line.bars.append(i)
    return line


def _align(ch_row: Row, ly_row: Row, stats, seen) -> Line:
    toks = _chord_tokens(ch_row, stats, seen)
    words = ly_row.toks
    starts, pos = [], 0
    for w in words:
        starts.append(pos)
        pos += len(w.text) + 1
    lyric = " ".join(w.text for w in words)
    line = Line(lyric)
    # x position of every character start
    cx: list[tuple[float, int]] = []
    for wi, w in enumerate(words):
        wt = _weights(w.text)
        tot = sum(wt) or 1.0
        acc = 0.0
        for ci in range(len(w.text)):
            cx.append((w.xs + acc / tot * (w.xe - w.xs), starts[wi] + ci))
            acc += wt[ci]
    for txt, xs, bar in toks:
        if not cx:
            line.chords.append((0, txt))
            continue
        xmin, xmax = cx[0][0], words[-1].xe
        if xs >= xmax:
            idx = len(lyric)
        elif xs <= xmin:
            idx = 0
        else:
            x_, idx = min(cx, key=lambda c: abs(c[0] - xs))
            # a chord that sits just before a word means "this word", not the last letter of the one before
        line.chords.append((idx, txt))
    line.bars = [i for i, (_t, _x, b) in enumerate(toks) if b]
    return line


# ----------------------------------------------------------------------------------- ChordPro text
def to_chordpro(sheet: ChordSheet) -> str:
    out = []
    if sheet.title:
        out.append(f"{{title: {sheet.title}}}")
    if sheet.key:
        out.append(f"{{key: {sheet.key}}}")
    if sheet.capo:
        out.append(f"{{capo: {sheet.capo}}}")
    if sheet.bpm:
        out.append(f"{{tempo: {sheet.bpm}}}")
    for s in sheet.sections:
        out.append("")
        if s.name:
            out.append(f"{{comment: {s.name}}}")
        for ln in s.lines:
            if not ln.lyric:
                if ln.chords:
                    parts = []
                    for k, (_i, c) in enumerate(ln.chords):
                        if k in ln.bars:
                            parts.append("|")
                        parts.append("[" + c + "]")
                    if ln.bars:
                        parts.append("|")
                    out.append(" ".join(parts))
                continue
            txt, last = "", 0
            for idx, c in sorted(ln.chords, key=lambda x: x[0]):
                txt += ln.lyric[last:idx] + f"[{c}]"
                last = idx
            txt += ln.lyric[last:]
            out.append(txt)
    return "\n".join(out).strip() + "\n"


_DIR = re.compile(r"^\{\s*(\w+)\s*:?\s*(.*?)\s*\}\s*$")
_INLINE = re.compile(r"\[([^\]]*)\]")


def from_chordpro(text: str) -> ChordSheet:
    sheet = ChordSheet()
    cur = Section("")
    sheet.sections.append(cur)
    for raw in text.splitlines():
        ln = raw.rstrip()
        if not ln.strip():
            continue
        m = _DIR.match(ln.strip())
        if m:
            d, v = m.group(1).lower(), m.group(2)
            if d in ("title", "t"):
                sheet.title = v
            elif d in ("key",):
                sheet.key = v
            elif d == "capo":
                sheet.capo = int(v) if v.isdigit() else 0
            elif d in ("tempo", "bpm"):
                sheet.bpm = int(re.sub(r"\D", "", v) or 0)
            elif d in ("comment", "c", "ci", "start_of_verse", "start_of_chorus", "sov", "soc", "start_of_bridge", "label"):
                if v:
                    cur = Section(v)
                    sheet.sections.append(cur)
            continue
        if ln.strip().startswith("#"):
            continue
        line = Line()
        lyric, last = "", 0
        for mm in _INLINE.finditer(ln):
            lyric += ln[last:mm.start()]
            line.chords.append((len(lyric), mm.group(1).strip()))
            last = mm.end()
        lyric += ln[last:]
        stripped = lyric.replace("|", " ").strip()
        line.lyric = lyric if stripped else ""
        if not line.lyric and line.chords:
            # chord-only line: '|' marks bar lines
            bars, k = [], 0
            for mm in re.finditer(r"\||\[[^\]]*\]", ln):
                if mm.group(0) == "|":
                    bars.append(k)
                else:
                    k += 1
            line.bars = sorted({b for b in bars if b < k})
            line.chords = [(i, c) for i, (_p, c) in enumerate(line.chords)]
        cur.lines.append(line)
    sheet.sections = [s for s in sheet.sections if s.lines or s.name]
    return sheet


# --------------------------------------------------------------------------- chord events for playing
def sheet_chords(sheet: ChordSheet, section_filter=None, key_root: int | None = None) -> tuple[list[tuple[str, Parsed | None, float]], list[str]]:
    """Flatten into [(section, Parsed|None, beats)] — one entry per chord. Beats are in 4/4 'bar' units
    (4.0 = a bar); chords on one chord-only line with bar lines get their bar divided evenly."""
    warn: list[str] = []
    out: list[tuple[str, Parsed | None, float]] = []
    for s in sheet.sections:
        if section_filter is not None and s.name not in section_filter:
            continue
        for ln in s.lines:
            syms = [c for _i, c in sorted(ln.chords, key=lambda x: x[0])] if ln.lyric else [c for _i, c in ln.chords]
            if not syms:
                continue
            parsed: list[Parsed | None] = []
            for c in syms:
                if c == "N.C.":
                    parsed.append(None)
                    continue
                p = parse_chord(c) or (parse_nashville(c, key_root) if key_root is not None else None)
                if p is None:
                    warn.append(f"Couldn't understand '{c}' ({s.name or 'song'}) – skipped.")
                    continue
                parsed.append(p)
            if not parsed:
                continue
            groups: list[list[Parsed | None]]
            if ln.bars and not ln.lyric:
                groups, cur = [], []
                for i, p in enumerate(parsed):
                    if i in ln.bars and cur:
                        groups.append(cur)
                        cur = []
                    cur.append(p)
                if cur:
                    groups.append(cur)
            else:
                # chords above lyrics: one chord per half bar when 4+ in a line, else one per bar
                groups = [[p] for p in parsed]
            for g in groups:
                for p in g:
                    out.append((s.name, p, 4.0 / len(g)))
    return out, warn


def key_root_of(sheet: ChordSheet) -> tuple[int | None, str]:
    m = re.match(r"^([A-G])([#b]?)(m|min)?", sheet.key or "")
    if not m:
        return None, "major"
    r = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[m.group(1)] + {"#": 1, "b": -1, "": 0}[m.group(2)]
    return r % 12, "minor" if m.group(3) else "major"

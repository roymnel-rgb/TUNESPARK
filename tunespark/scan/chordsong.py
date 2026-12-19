"""ChordSheet -> a TuneSpark Project (chords only, ready for a melody) or a play-along Song."""
from __future__ import annotations

import math

from .. import chords as chordlib
from ..model import ChordEvent, Project
from ..song import Song, SongNote, SongTrack
from ..theory import Chord, detect_key
from .chordparse import Parsed, guess_key
from .chordsheet import ChordSheet, key_root_of, sheet_chords


def _timeline(sheet: ChordSheet, sections=None):
    kr, km = key_root_of(sheet)
    seq, warns = sheet_chords(sheet, sections, kr)
    t = 0.0
    out = []                      # (start, beats, Parsed|None, section)
    for sec, p, b in seq:
        out.append((t, b, p, sec))
        t += b
    return out, t, warns


def sheet_to_project(sheet: ChordSheet, sections=None, max_bars: int = 64) -> tuple[Project, dict]:
    tl, total, warns = _timeline(sheet, sections)
    tl = [e for e in tl if e[2] is not None] if any(e[2] is not None for e in tl) else tl
    if not tl:
        raise ValueError("There are no chords to use.")
    p = Project()
    p.title = (sheet.title or "Chord chart")[:60]
    p.beats_per_bar = 4
    bars = max(4, min(max_bars, math.ceil(total / 4.0)))
    p.bars = bars
    p.bpm = int(max(50, min(200, sheet.bpm or 76)))
    kr, km = key_root_of(sheet)
    allp = [e[2] for e in tl if e[2]]
    if kr is None:
        g = guess_key(allp)
        kr, km = g if g else (0, "major")
    p.key_root, p.key_mode = kr, km
    cut = 0
    t = 0.0
    p.chords = []
    for start, beats, pc, _sec in tl:
        if pc is None:
            continue
        if start >= bars * 4:
            cut += 1
            continue
        p.chords.append(ChordEvent(start, min(beats, bars * 4 - start), pc.root, pc.quality, True))
    p.chord_beats = 4.0
    p.accomp_style = "gentle_arp"
    p.drum_style = "soft"
    p.bass_style = "root"
    info = {"chords": len(p.chords), "bars": bars, "cut": cut, "warnings": warns,
            "approx": sorted({e[2].text for e in tl if e[2] and e[2].approx})}
    return p, info


def sheet_to_song(sheet: ChordSheet, sections=None) -> tuple[Song, dict]:
    tl, total, warns = _timeline(sheet, sections)
    if not any(e[2] for e in tl):
        raise ValueError("There are no chords to use.")
    s = Song(title=(sheet.title or "Chord chart")[:60], source="chordsheet")
    s.tempo_map = [(0.0, float(max(50, min(200, sheet.bpm or 76))))]
    kr, km = key_root_of(sheet)
    if kr is not None:
        s.key_root, s.key_mode = kr, km
    chords = SongTrack(name="Chords", program=0, hand="R")
    bass = SongTrack(name="Bass notes", program=32, hand="L")
    prev = None
    for start, beats, pc, _sec in tl:
        if pc is None:
            continue
        v = chordlib.voicing(pc.chord, prev, center=62)
        prev = v
        for pit in v:
            chords.notes.append(SongNote(start, max(beats - 0.05, 0.25), int(pit), 84))
        b = pc.bass if pc.bass is not None else pc.root
        bpitch = 36 + (b - 36) % 12
        bass.notes.append(SongNote(start, max(beats - 0.05, 0.25), bpitch, 90))
    s.tracks = [chords, bass]
    s.chord_marks = [(st, pc.text) for st, _b, pc, _s in tl if pc]
    return s, {"warnings": warns}

"""A polyphonic song: what you get from importing MIDI, scanning sheet music or transcribing audio.

Times are in quarter-note beats; the tempo map says how fast beats go by.
(TuneSpark's own `Project` is the simple one-melody-plus-chords document you compose in.)
"""
from __future__ import annotations

import bisect
import io
from dataclasses import dataclass, field

import mido

from .theory import NOTE_SHARP

GM_FAMILIES = ["Piano", "Chromatic percussion", "Organ", "Guitar", "Bass", "Strings", "Ensemble", "Brass",
               "Reed", "Pipe", "Synth lead", "Synth pad", "Synth effects", "Ethnic", "Percussive", "Sound effects"]


def gm_name(program: int) -> str:
    return GM_FAMILIES[max(0, min(127, program)) // 8]


@dataclass
class SongNote:
    start: float
    dur: float
    pitch: int
    vel: int = 90

    @property
    def end(self) -> float:
        return self.start + self.dur


@dataclass
class SongTrack:
    name: str
    notes: list[SongNote] = field(default_factory=list)
    program: int = 0
    channel: int = 0
    is_drum: bool = False
    hand: str = ""            # "L", "R" or "" (for play-along colouring / practice)
    visible: bool = True
    muted: bool = False

    def sort(self):
        self.notes.sort(key=lambda n: (n.start, n.pitch))

    def range(self) -> tuple[int, int] | None:
        return (min(n.pitch for n in self.notes), max(n.pitch for n in self.notes)) if self.notes else None


@dataclass
class Song:
    title: str = "Untitled"
    tracks: list[SongTrack] = field(default_factory=list)
    tempo_map: list[tuple[float, float]] = field(default_factory=lambda: [(0.0, 120.0)])   # (beat, bpm)
    ts_num: int = 4
    ts_den: int = 4
    key_root: int | None = None
    key_mode: str = "major"
    source: str = ""
    chord_marks: list[tuple[float, str]] = field(default_factory=list)   # (beat, "Am7") from MIDI markers / chord sheets

    # ------------------------------------------------------------ basics
    @property
    def bpm(self) -> float:
        return self.tempo_map[0][1]

    @property
    def beats_per_bar(self) -> float:
        return self.ts_num * 4.0 / self.ts_den

    @property
    def total_beats(self) -> float:
        end = max((n.end for t in self.tracks for n in t.notes), default=0.0)
        return end

    @property
    def note_count(self) -> int:
        return sum(len(t.notes) for t in self.tracks)

    @property
    def pitched_tracks(self) -> list[SongTrack]:
        return [t for t in self.tracks if not t.is_drum and t.notes]

    def pitch_range(self) -> tuple[int, int]:
        lo, hi = 127, 0
        for t in self.pitched_tracks:
            r = t.range()
            lo, hi = min(lo, r[0]), max(hi, r[1])
        return (lo, hi) if lo <= hi else (60, 72)

    # ------------------------------------------------------------ time maps
    def _segments(self):
        """[(beat0, sec0, spb)] for each tempo segment."""
        segs, sec = [], 0.0
        tm = sorted(self.tempo_map) or [(0.0, 120.0)]
        if tm[0][0] > 0:
            tm = [(0.0, tm[0][1])] + tm
        for i, (b, bpm) in enumerate(tm):
            segs.append((b, sec, 60.0 / bpm))
            if i + 1 < len(tm):
                sec += (tm[i + 1][0] - b) * 60.0 / bpm
        return segs

    def beat_to_sec(self, beat: float) -> float:
        segs = self._segments()
        i = max(0, bisect.bisect_right([s[0] for s in segs], beat) - 1)
        b0, s0, spb = segs[i]
        return s0 + (beat - b0) * spb

    def sec_to_beat(self, sec: float) -> float:
        segs = self._segments()
        i = max(0, bisect.bisect_right([s[1] for s in segs], sec) - 1)
        b0, s0, spb = segs[i]
        return b0 + (sec - s0) / spb

    @property
    def seconds(self) -> float:
        return self.beat_to_sec(self.total_beats)

    # ------------------------------------------------------------ helpers
    def key_label(self) -> str:
        if self.key_root is None:
            return "unknown key"
        return f"{NOTE_SHARP[self.key_root]} {self.key_mode}"

    def assign_hands(self, split: int = 60):
        """Left/right-hand colouring. Two piano-ish tracks: lower = left. One wide track: split at middle C."""
        pit = [t for t in self.pitched_tracks]
        for t in pit:
            t.hand = ""
        if len(pit) == 1:
            t = pit[0]
            lo, hi = t.range()
            if hi - lo >= 14:
                left = SongTrack(t.name + " (left hand)", [n for n in t.notes if n.pitch < split], t.program, t.channel)
                right = SongTrack(t.name + " (right hand)", [n for n in t.notes if n.pitch >= split], t.program, t.channel)
                left.hand, right.hand = "L", "R"
                i = self.tracks.index(t)
                self.tracks[i:i + 1] = [x for x in (right, left) if x.notes]
            else:
                t.hand = "R" if (lo + hi) / 2 >= split else "L"
        elif len(pit) >= 2:
            ranked = sorted(pit, key=lambda t: -sum(n.pitch for n in t.notes) / len(t.notes))
            ranked[0].hand = "R"
            if len(ranked) >= 2:
                ranked[-1].hand = "L"

    def clone(self) -> "Song":
        import copy
        return copy.deepcopy(self)

    # ------------------------------------------------------------ MIDI out
    def to_midi_bytes(self, ppq: int = 480) -> bytes:
        mid = mido.MidiFile(type=1, ticks_per_beat=ppq)
        cond = mido.MidiTrack()
        cond.append(mido.MetaMessage("track_name", name=self.title[:60], time=0))
        cond.append(mido.MetaMessage("time_signature", numerator=self.ts_num, denominator=self.ts_den, time=0))
        if self.key_root is not None:
            try:
                names = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
                k = names[self.key_root] + ("m" if self.key_mode == "minor" else "")
                cond.append(mido.MetaMessage("key_signature", key=k, time=0))
            except Exception:
                pass
        events = [(round(b * ppq), 1, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm))) for b, bpm in self.tempo_map]
        events += [(round(b * ppq), 2, mido.MetaMessage("marker", text=txt)) for b, txt in self.chord_marks]
        _append_sorted(cond, events)
        mid.tracks.append(cond)
        used = {t.channel for t in self.tracks if not t.is_drum}
        free = iter([c for c in range(16) if c != 9 and c not in used])
        for t in self.tracks:
            if not t.notes:
                continue
            tr = mido.MidiTrack()
            tr.append(mido.MetaMessage("track_name", name=t.name[:60], time=0))
            ch = 9 if t.is_drum else (t.channel if t.channel != 9 else next(free, 0))
            evs = []
            if not t.is_drum:
                evs.append((0, 0, mido.Message("program_change", channel=ch, program=max(0, min(127, t.program)))))
            for n in t.notes:
                s = round(n.start * ppq)
                e = max(s + 1, round(n.end * ppq))
                p = max(0, min(127, n.pitch))
                evs.append((s, 3, mido.Message("note_on", channel=ch, note=p, velocity=max(1, min(127, n.vel)))))
                evs.append((e, 2, mido.Message("note_off", channel=ch, note=p, velocity=0)))
            _append_sorted(tr, evs)
            mid.tracks.append(tr)
        buf = io.BytesIO()
        mid.save(file=buf)
        return buf.getvalue()

    def save_midi(self, path: str):
        with open(path, "wb") as f:
            f.write(self.to_midi_bytes())


def _append_sorted(track: "mido.MidiTrack", events):
    """events: (abs_tick, order, msg); note-offs (order 2) come before note-ons (3) at the same tick."""
    last = 0
    for tick, _o, msg in sorted(events, key=lambda e: (e[0], e[1])):
        msg = msg.copy(time=tick - last)
        track.append(msg)
        last = tick
    track.append(mido.MetaMessage("end_of_track", time=0))


class MidiImportError(Exception):
    """Something a person can understand: the file isn't a usable MIDI file."""


_KEYS = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8,
         "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11, "Cb": 11}


def song_from_midi(path_or_bytes, title: str | None = None) -> Song:
    """Read a Standard MIDI File into a Song (all tracks and channels, tempo map, key, time signature)."""
    try:
        if isinstance(path_or_bytes, (bytes, bytearray)):
            mid = mido.MidiFile(file=io.BytesIO(bytes(path_or_bytes)), clip=True)
        else:
            mid = mido.MidiFile(str(path_or_bytes), clip=True)
    except Exception as ex:                       # corrupt header, not a MIDI file, truncated...
        raise MidiImportError(f"That doesn't look like a MIDI file ({ex}).") from ex
    ppq = mid.ticks_per_beat if mid.ticks_per_beat and mid.ticks_per_beat > 0 else 480
    song = Song(title=title or "Imported song", source="midi")
    tempos: dict[float, float] = {}
    tracks: dict[tuple[int, int], SongTrack] = {}
    prog_at: dict[tuple[int, int], int] = {}
    ts_set = key_set = False
    first_name = ""
    for ti, tr in enumerate(mid.tracks):
        tick = 0
        open_notes: dict[tuple[int, int], list[tuple[int, int]]] = {}
        names = ""
        chan_prog = {c: 0 for c in range(16)}
        for msg in tr:
            tick += msg.time
            if msg.is_meta:
                if msg.type == "set_tempo" and msg.tempo > 0:
                    tempos[tick / ppq] = round(mido.tempo2bpm(msg.tempo), 3)
                elif msg.type == "time_signature" and not ts_set:
                    song.ts_num, song.ts_den, ts_set = max(1, msg.numerator), max(1, msg.denominator), True
                elif msg.type == "key_signature" and not key_set:
                    k = msg.key
                    root = _KEYS.get(k.rstrip("m"))
                    if root is not None:
                        song.key_root, song.key_mode, key_set = root, ("minor" if k.endswith("m") else "major"), True
                elif msg.type == "track_name" and not names:
                    names = msg.name.strip()
                    if ti == 0 and not first_name:
                        first_name = names
                elif msg.type in ("marker", "text") and msg.text.strip():
                    song.chord_marks.append((tick / ppq, msg.text.strip())) if _looks_like_chord(msg.text) else None
                continue
            if msg.type == "program_change":
                chan_prog[msg.channel] = msg.program
                prog_at.setdefault((ti, msg.channel), msg.program)
            elif msg.type == "note_on" and msg.velocity > 0:
                open_notes.setdefault((msg.channel, msg.note), []).append((tick, msg.velocity))
            elif msg.type in ("note_off", "note_on"):
                q = open_notes.get((msg.channel, msg.note))
                if q:
                    t0, vel = q.pop(0)
                    key = (ti, msg.channel)
                    st = tracks.get(key)
                    if st is None:
                        label = names or f"Track {ti + 1}"
                        st = tracks[key] = SongTrack(label, [], prog_at.get(key, chan_prog[msg.channel]),
                                                     msg.channel, msg.channel == 9)
                    st.notes.append(SongNote(t0 / ppq, max(0.02, (tick - t0) / ppq), msg.note, vel))
        for (ch, note), q in open_notes.items():          # stuck notes: end with the track
            for t0, vel in q:
                key = (ti, ch)
                st = tracks.get(key)
                if st is None:
                    st = tracks[key] = SongTrack(names or f"Track {ti + 1}", [], prog_at.get(key, 0), ch, ch == 9)
                st.notes.append(SongNote(t0 / ppq, max(0.05, (tick - t0) / ppq), note, vel))
    if not tracks:
        raise MidiImportError("This MIDI file has no notes in it.")
    byname: dict[str, int] = {}
    for (ti, ch), st in sorted(tracks.items()):
        st.sort()
        if st.is_drum:
            st.name = st.name if st.name.lower().startswith(("drum", "perc")) else f"Drums ({st.name})"
        else:
            multi = sum(1 for (t2, _c) in tracks if t2 == ti) > 1
            if multi or st.name.startswith("Track"):
                st.name = f"{st.name} · {gm_name(st.program)}" if not st.name.startswith("Track") or not multi else f"{gm_name(st.program)} (ch {ch + 1})"
        byname[st.name] = byname.get(st.name, 0) + 1
        if byname[st.name] > 1:
            st.name += f" #{byname[st.name]}"
        song.tracks.append(st)
    if tempos:
        song.tempo_map = sorted(tempos.items())
        if song.tempo_map[0][0] > 1e-6:
            song.tempo_map.insert(0, (0.0, song.tempo_map[0][1]))
    if not title and first_name:
        song.title = first_name
    song.chord_marks.sort()
    return song


def _looks_like_chord(text: str) -> bool:
    import re
    return bool(re.fullmatch(r"[A-G][#b]?(maj|min|m|dim|aug|sus|add|M)?\d*(/[A-G][#b]?)?", text.strip()))


# ---------------------------------------------------------------- Song -> editable Project
def song_to_project(song: "Song", max_bars: int = 64, quantize: float = 0.25):
    """Pull the main melody out of a Song into TuneSpark's editable one-tune Project.
    Returns (project, info) where info says what was done (so the UI can tell the user)."""
    from . import theory
    from .model import Project

    pit = [t for t in song.pitched_tracks]
    if not pit:
        raise ValueError("This song has no pitched notes to turn into a tune.")
    rh = [t for t in pit if t.hand == "R"]
    if rh:
        src = rh[0]
    else:
        def score(t):  # melody tends to be high, busy and mostly single notes
            m = sum(n.pitch for n in t.notes) / len(t.notes)
            return m + min(len(t.notes), 400) / 40.0
        src = max(pit, key=score)
    notes = sorted(src.notes, key=lambda n: (n.start, -n.pitch))
    sky: list[SongNote] = []
    for n in notes:                                    # skyline: keep the top note of each chord
        if sky and abs(n.start - sky[-1].start) < 0.12:
            continue
        sky.append(SongNote(n.start, n.dur, n.pitch, n.vel))
    for a, b in zip(sky, sky[1:]):                     # no overlaps in a one-voice melody
        a.dur = min(a.dur, max(b.start - a.start, quantize))
    p = Project()
    p.title = song.title[:60]
    bpm = song.bpm
    while bpm < 50:
        bpm *= 2
    while bpm > 200:
        bpm /= 2
    p.bpm = int(round(bpm))
    p.beats_per_bar = 3 if song.ts_num == 3 or (song.ts_num == 6 and song.ts_den == 8) else 4
    bpb = p.beats_per_bar
    total = max((n.end for n in sky), default=bpb)
    bars = max(2, min(max_bars, int(-(-total // bpb))))
    p.bars = bars
    q = quantize
    dropped = 0
    for n in sky:
        s = round(n.start / q) * q
        if s >= bars * bpb - 1e-6:
            dropped += 1
            continue
        d = max(q, round(n.dur / q) * q)
        d = min(d, bars * bpb - s)
        p.add_note(s, d, int(min(max(n.pitch, 36), 96)), int(n.vel))
    p.notes.sort(key=lambda x: (x.start, x.pitch))
    if song.key_root is not None:
        p.key_root, p.key_mode = song.key_root, song.key_mode
    else:
        k, _c = theory.detect_key(p.notes)
        p.key_root, p.key_mode = k.root, k.mode
    info = {"track": src.name, "notes": len(p.notes), "dropped": dropped, "bars": bars,
            "other_tracks": len(pit) - 1}
    return p, info

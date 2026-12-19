"""MusicXML / MXL reader -> Song. (Used for scanned sheet music and for MusicXML files you download.)"""
from __future__ import annotations

import io
import re
import zipfile
import xml.etree.ElementTree as ET

from .song import Song, SongNote, SongTrack
from .theory import NOTE_SHARP

_STEP = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_DYN = {"pppp": 25, "ppp": 32, "pp": 45, "p": 60, "mp": 75, "mf": 90, "f": 105, "ff": 118, "fff": 125}


class MusicXmlError(ValueError):
    pass


def _strip_ns(root: ET.Element) -> ET.Element:
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return root


def _load_root(data: bytes) -> ET.Element:
    if data[:2] == b"PK":                                   # .mxl is a zip file
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
            name = None
            if "META-INF/container.xml" in z.namelist():
                c = _strip_ns(ET.fromstring(z.read("META-INF/container.xml")))
                rf = c.find(".//rootfile")
                name = rf.get("full-path") if rf is not None else None
            if not name:
                name = next((n for n in z.namelist() if n.lower().endswith((".xml", ".musicxml")) and not n.startswith("META-INF")), None)
            if not name:
                raise MusicXmlError("That .mxl file has no score inside it.")
            data = z.read(name)
        except zipfile.BadZipFile:
            raise MusicXmlError("That file looks damaged (it isn't a valid .mxl archive).")
    try:
        # defusedxml-style safety: refuse DTD/entity tricks
        if re.search(rb"<!ENTITY", data):
            raise MusicXmlError("That MusicXML file uses features I don't trust. Please re-export it from your notation program.")
        return _strip_ns(ET.fromstring(data))
    except ET.ParseError:
        raise MusicXmlError("I couldn't read that file as MusicXML.")


def song_from_musicxml(path_or_bytes, title: str | None = None) -> Song:
    if isinstance(path_or_bytes, (bytes, bytearray)):
        data = bytes(path_or_bytes)
    else:
        with open(path_or_bytes, "rb") as f:
            data = f.read()
    root = _load_root(data)
    if root.tag == "score-timewise":
        raise MusicXmlError("Time-wise MusicXML isn't supported yet – export 'partwise' from your notation program.")
    if root.tag != "score-partwise":
        raise MusicXmlError("This doesn't look like a MusicXML score.")
    song = Song(title=title or (root.findtext("work/work-title") or root.findtext("movement-title") or "Scanned score"))
    song.source = "musicxml"
    names = {}
    for sp in root.findall("part-list/score-part"):
        names[sp.get("id")] = (sp.findtext("part-name") or "").strip()
    tempo_events: list[tuple[float, float]] = []
    first = True
    for pi, part in enumerate(root.findall("part")):
        tracks = _read_part(part, song, tempo_events if first else [], names.get(part.get("id"), "") or f"Part {pi + 1}", first)
        song.tracks.extend(tracks)
        first = False
    song.tracks = [t for t in song.tracks if t.notes]
    if not song.tracks:
        raise MusicXmlError("I found no notes in that score.")
    for t in song.tracks:
        t.sort()
    if tempo_events:
        tm = sorted(set(tempo_events))
        if tm[0][0] > 0:
            tm.insert(0, (0.0, tm[0][1]))
        song.tempo_map = tm
    song.assign_hands() if len(song.pitched_tracks) <= 2 else None
    return song


def _read_part(part, song: Song, tempo_events, name: str, first: bool) -> list[SongTrack]:
    divisions = 1.0
    ts_done = False
    pos = 0.0                         # beats from start (quarter notes)
    measure_start = 0.0
    tracks: dict[int, SongTrack] = {}
    vel = 85
    open_ties: dict[tuple, SongNote] = {}
    repeat_start = 0.0
    sections: list[tuple[float, float]] = []   # (start, end) of measures for backward-repeat copying
    measures_seen: list[tuple[float, float, list]] = []
    max_pos = 0.0
    for m in part.findall("measure"):
        measure_start = pos
        events_this: list[tuple[int, SongNote]] = []
        last_chord_start = pos
        last_dur = 0.0
        repeat_back = False
        for el in m:
            tag = el.tag
            if tag == "attributes":
                d = el.findtext("divisions")
                if d:
                    divisions = float(d)
                if first:
                    k = el.find("key")
                    if k is not None and song.key_root is None and k.findtext("fifths") is not None:
                        try:
                            f = int(k.findtext("fifths"))
                            mode = (k.findtext("mode") or "major").lower()
                            song.key_root = (f * 7) % 12 if mode != "minor" else (f * 7 + 9) % 12
                            song.key_mode = "minor" if mode == "minor" else "major"
                        except ValueError:
                            pass
                    t = el.find("time")
                    if t is not None and t.findtext("beats") and not ts_done:
                        try:
                            song.ts_num = int(re.split(r"[+/]", t.findtext("beats"))[0])
                            song.ts_den = int(t.findtext("beat-type"))
                            ts_done = True
                        except (ValueError, TypeError):
                            pass
            elif tag == "direction":
                snd = el.find("sound")
                if snd is not None and snd.get("tempo") and first:
                    try:
                        tempo_events.append((round(pos, 4), float(snd.get("tempo"))))
                    except ValueError:
                        pass
                dyn = el.find("direction-type/dynamics")
                if dyn is not None:
                    for ch in dyn:
                        if ch.tag in _DYN:
                            vel = _DYN[ch.tag]
                if snd is not None and snd.get("dynamics"):
                    try:
                        vel = int(min(127, float(snd.get("dynamics")) * 0.9))
                    except ValueError:
                        pass
                met = el.find("direction-type/metronome")
                if met is not None and first and not (snd is not None and snd.get("tempo")):
                    bu, pm = met.findtext("beat-unit"), met.findtext("per-minute")
                    try:
                        bpm = float(pm)
                        bpm *= {"quarter": 1, "half": 2, "eighth": 0.5, "whole": 4}.get(bu, 1) * (1.5 if met.find("beat-unit-dot") is not None else 1)
                        tempo_events.append((round(pos, 4), bpm))
                    except (TypeError, ValueError):
                        pass
            elif tag == "sound":
                if el.get("tempo") and first:
                    try:
                        tempo_events.append((round(pos, 4), float(el.get("tempo"))))
                    except ValueError:
                        pass
            elif tag == "backup":
                pos -= float(el.findtext("duration") or 0) / divisions
            elif tag == "forward":
                pos += float(el.findtext("duration") or 0) / divisions
            elif tag == "barline":
                rp = el.find("repeat")
                if rp is not None:
                    if rp.get("direction") == "forward":
                        repeat_start = measure_start
                    elif rp.get("direction") == "backward":
                        repeat_back = True
            elif tag == "note":
                dur = float(el.findtext("duration") or 0) / divisions
                is_chord = el.find("chord") is not None
                grace = el.find("grace") is not None
                if is_chord:
                    start = last_chord_start
                else:
                    start = pos
                if el.find("rest") is not None:
                    if not is_chord:
                        pos += dur
                        last_chord_start, last_dur = start, dur
                    continue
                if grace:
                    continue
                pitch = _pitch(el)
                if pitch is None:
                    if not is_chord:
                        pos += dur
                    continue
                staff = int(el.findtext("staff") or 1)
                tr = tracks.get(staff)
                if tr is None:
                    tr = tracks[staff] = SongTrack(name=name if staff == 1 else f"{name} (staff {staff})")
                voice = el.findtext("voice") or "1"
                ties = {t.get("type") for t in el.findall("tie")}
                key = (staff, voice, pitch)
                nv = vel
                note = None
                if "stop" in ties and key in open_ties:
                    note = open_ties[key]
                    note.dur = max(note.dur, (start + dur) - note.start)
                    if "start" not in ties:
                        del open_ties[key]
                else:
                    note = SongNote(start, max(dur, 0.01), pitch, nv)
                    tr.notes.append(note)
                    events_this.append((staff, note))
                    if "start" in ties:
                        open_ties[key] = note
                if not is_chord:
                    last_chord_start, last_dur = start, dur
                    pos += dur
            max_pos = max(max_pos, pos)
        measures_seen.append((measure_start, pos, [n for _s, n in events_this]))
        if repeat_back:
            # play the repeated section a second time (simple, no volta handling)
            length = pos - repeat_start
            if length > 0:
                for staff, tr in tracks.items():
                    add = [SongNote(n.start + length, n.dur, n.pitch, n.vel) for n in tr.notes
                           if repeat_start - 1e-6 <= n.start < pos - 1e-6]
                    tr.notes.extend(add)
                pos += length
                measures_seen.append((pos, pos, []))
            repeat_start = pos
    out = [tracks[k] for k in sorted(tracks)]
    return out


def _pitch(el) -> int | None:
    p = el.find("pitch")
    if p is None:
        return None
    step = p.findtext("step")
    if step not in _STEP:
        return None
    try:
        alter = float(p.findtext("alter") or 0)
        octv = int(p.findtext("octave"))
    except (TypeError, ValueError):
        return None
    return int(12 * (octv + 1) + _STEP[step] + round(alter))

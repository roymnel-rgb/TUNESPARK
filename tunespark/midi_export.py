"""Standard MIDI File writer (format 1) – no third-party dependency.

Tracks: conductor (tempo, time signature, key, chord-name markers), Your Tune,
Chords, Bass, Drums (channel 10).  Instruments are mapped to General MIDI
programs so the file sounds sensible in any DAW or notation program.
"""
from __future__ import annotations

import struct

from . import instruments as inst_lib
from .chords import generate_backing
from .model import Project
from .theory import Key

PPQ = 480
DRUM_NOTE = {"kick": 36, "snare": 38, "hat": 42, "ohat": 46, "clap": 39, "rim": 37,
             "tom": 45, "ride": 51, "crash": 49}
# sharps/flats count for the key signature meta event
_MAJOR_SF = {0: 0, 7: 1, 2: 2, 9: 3, 4: 4, 11: 5, 6: 6, 1: -5, 8: -4, 3: -3, 10: -2, 5: -1}


def _vlq(v: int) -> bytes:
    v = max(0, int(v))
    out = [v & 0x7F]
    v >>= 7
    while v:
        out.append((v & 0x7F) | 0x80)
        v >>= 7
    return bytes(reversed(out))


def _track(events: list[tuple[int, int, bytes]]) -> bytes:
    """events = [(tick, order, raw_bytes)] -> an MTrk chunk."""
    events.sort(key=lambda e: (e[0], e[1]))
    data = bytearray()
    last = 0
    for tick, _, raw in events:
        data += _vlq(tick - last) + raw
        last = tick
    data += _vlq(0) + b"\xff\x2f\x00"
    return b"MTrk" + struct.pack(">I", len(data)) + bytes(data)


def _meta(kind: int, payload: bytes) -> bytes:
    return bytes([0xFF, kind]) + _vlq(len(payload)) + payload


def _key_sf(key: Key) -> tuple[int, int]:
    if key.mode == "major":
        return _MAJOR_SF[key.root], 0
    return _MAJOR_SF[(key.root + 3) % 12], 1


def project_to_midi(project: Project) -> bytes:
    backing = generate_backing(project)
    tpb = PPQ

    def tick(beat: float) -> int:
        return int(round(beat * tpb))

    # --- conductor ---
    cond: list[tuple[int, int, bytes]] = []
    cond.append((0, 0, _meta(0x03, project.title.encode("utf-8", "replace"))))
    cond.append((0, 1, _meta(0x51, struct.pack(">I", int(60_000_000 / project.bpm))[1:])))
    den_pow = 2  # quarter-note denominator
    cond.append((0, 2, _meta(0x58, bytes([project.beats_per_bar, den_pow, 24, 8]))))
    sf, mi = _key_sf(project.key)
    cond.append((0, 3, _meta(0x59, struct.pack("bB", sf, mi))))
    cond.append((0, 4, _meta(0x02, b"Made with TuneSpark")))
    for ce in sorted(project.chords, key=lambda c: c.start):
        cond.append((tick(ce.start), 5, _meta(0x06, ce.chord.name(project.key.flats).encode())))
    chunks = [_track(cond)]

    channel_for = {"melody": 0, "chords": 1, "bass": 2, "drums": 9}
    names = {"melody": "Your Tune", "chords": "Chords", "bass": "Bass", "drums": "Drums"}
    for tr in ("melody", "chords", "bass", "drums"):
        ts = project.tracks[tr]
        if ts.mute or not backing[tr]:
            continue
        ch = channel_for[tr]
        ev: list[tuple[int, int, bytes]] = []
        ev.append((0, 0, _meta(0x03, names[tr].encode())))
        ev.append((0, 1, _meta(0x04, inst_lib.get(ts.instrument)["name"].encode("utf-8", "replace"))))
        if tr != "drums":
            gm = int(inst_lib.get(ts.instrument)["gm"]) & 0x7F
            ev.append((0, 2, bytes([0xC0 | ch, gm])))
        vol = int(max(0, min(127, ts.volume * 127)))
        ev.append((0, 3, bytes([0xB0 | ch, 7, vol])))
        ev.append((0, 3, bytes([0xB0 | ch, 10, 64])))
        if tr == "drums":
            for start, name, vel in backing[tr]:
                note = DRUM_NOTE.get(name, 38)
                t0 = tick(start)
                ev.append((t0, 5, bytes([0x90 | ch, note, int(vel)])))
                ev.append((t0 + tick(0.25), 4, bytes([0x80 | ch, note, 0])))
        else:
            for start, dur, pitch, vel in backing[tr]:
                t0 = tick(start)
                t1 = max(t0 + 1, tick(start + dur))
                p = int(max(0, min(127, pitch)))
                ev.append((t0, 5, bytes([0x90 | ch, p, int(max(1, min(127, vel)))])))
                ev.append((t1, 4, bytes([0x80 | ch, p, 0])))
        chunks.append(_track(ev))
    header = b"MThd" + struct.pack(">IHHH", 6, 1, len(chunks), PPQ)
    return header + b"".join(chunks)


def export_midi(project: Project, path: str) -> None:
    with open(path, "wb") as f:
        f.write(project_to_midi(project))

"""Audio file -> Song (MIDI-ready): the whole converter in one call."""
from __future__ import annotations

import time
from dataclasses import dataclass, field, replace

import numpy as np

from ..song import Song, SongNote, SongTrack
from .audio_io import SR, load_audio
from .model import Cancelled, PitchNet
from .notes import DecodeParams, RawNote, decode, to_velocity
from .tempo import Tempo, estimate_tempo

# What kind of music is it? Each preset only changes how the notes are decoded.
PRESETS: dict[str, dict] = {
    "auto":    {},
    "piano":   {"max_polyphony": 14},
    "guitar":  {"max_polyphony": 8},
    "voice":   {"mono": True, "fmin": 40, "fmax": 88, "sustain_notes": True},
    "mix":     {"max_polyphony": 16},
}
PRESET_LABELS = {
    "auto": "Auto – works for most things",
    "piano": "Piano / keyboard",
    "guitar": "Guitar",
    "voice": "Single melody (voice, flute, lead, sax…)",
    "mix": "Full band recording",
}


@dataclass
class Options:
    preset: str = "auto"
    sensitivity: float = 0.5               # 0 = only the surest notes, 1 = catch everything
    quantize: str = "off"                  # off | 1/4 | 1/8 | 1/16
    quantize_strength: float = 1.0
    detect_tempo: bool = True
    bpm: float | None = None               # force a tempo
    beats_per_bar: int | None = None       # force 3 or 4
    split_hands: bool = False              # put notes below middle C on a left-hand track
    passes: tuple = (0, 71)                # more passes = steadier, slower
    min_note_ms: float = 58.0
    ghost_removal: bool = True
    title: str = ""


@dataclass
class Result:
    song: Song
    notes: list[RawNote]
    tempo: Tempo | None
    seconds_audio: float
    seconds_taken: float
    stats: dict = field(default_factory=dict)


def decode_params(o: Options) -> DecodeParams:
    s = float(np.clip(o.sensitivity, 0.0, 1.0))
    p = DecodeParams(onset_thresh=0.70 - 0.40 * s, frame_thresh=0.40 - 0.20 * s,
                     min_note_s=o.min_note_ms / 1000.0, ghost_removal=o.ghost_removal)
    for k, v in PRESETS.get(o.preset, {}).items():
        setattr(p, k, v)
    return p


def _quantise(b: float, grid: float, strength: float) -> float:
    return b + strength * (round(b / grid) * grid - b)


def build_song(notes: list[RawNote], tempo: Tempo | None, o: Options, name: str = "Transcription") -> Song:
    bpm = tempo.bpm if tempo else 120.0
    spb = 60.0 / bpm
    bpb = tempo.beats_per_bar if tempo else 4
    # beat 0 = the last bar line at or before the first note, so no note lands before the song starts
    t0 = 0.0
    if tempo and notes:
        first = min(n.start for n in notes)
        bar = bpb * spb
        k = np.floor((first - tempo.downbeat_s + 0.05) / bar)
        t0 = tempo.downbeat_s + k * bar
        if t0 < 0 and tempo.downbeat_s >= 0:
            t0 = tempo.downbeat_s - np.floor(tempo.downbeat_s / bar) * bar
    grid = {"1/4": 1.0, "1/8": 0.5, "1/16": 0.25}.get(o.quantize)
    out: list[SongNote] = []
    for n in notes:
        b0 = (n.start - t0) / spb
        b1 = (n.end - t0) / spb
        if grid:
            q0 = _quantise(b0, grid, o.quantize_strength)
            q1 = _quantise(b1, grid, o.quantize_strength)
            if q1 - q0 < grid * 0.99:
                q1 = q0 + grid
            b0, b1 = q0, q1
        b0 = max(0.0, b0)
        out.append(SongNote(b0, max(0.02, b1 - b0), n.pitch, to_velocity(n.amp)))
    tr = SongTrack(name, out, program=0, channel=0)
    tr.sort()
    song = Song(o.title or "Transcribed song", [tr], [(0.0, round(bpm, 2))], ts_num=bpb, ts_den=4, source="audio")
    if o.split_hands:
        song.assign_hands(60)
    return song


def transcribe_audio(audio: np.ndarray, o: Options | None = None, progress=None, cancel=None) -> Result:
    o = o or Options()
    t_start = time.time()
    net = PitchNet()
    N, O = net.posteriors(audio, passes=o.passes, progress=(lambda f: progress(0.9 * f, "Listening…")) if progress else None,
                          cancel=cancel)
    if progress:
        progress(0.92, "Finding the notes…")
    params = decode_params(o)
    notes = decode(N, O, params)
    tempo = None
    if o.detect_tempo or o.bpm:
        if progress:
            progress(0.96, "Finding the beat…")
        tempo = estimate_tempo(O, N, fixed_bpm=o.bpm, beats_per_bar=o.beats_per_bar)
    song = build_song(notes, tempo, o)
    if progress:
        progress(1.0, "Done")
    return Result(song, notes, tempo, len(audio) / SR, time.time() - t_start,
                  {"notes": len(notes), "frames": len(N)})


def transcribe_file(path: str, o: Options | None = None, progress=None, cancel=None) -> Result:
    o = o or Options()
    if progress:
        progress(0.0, "Reading the audio…")
    audio = load_audio(path)
    if len(audio) < SR // 2:
        raise ValueError("That audio is too short to transcribe.")
    r = transcribe_audio(audio, o, progress, cancel)
    if not o.title:
        import os
        r.song.title = os.path.splitext(os.path.basename(path))[0]
    return r

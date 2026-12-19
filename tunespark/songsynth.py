"""Play any imported Song (MIDI, scanned sheet music, transcribed audio) with TuneSpark's own synth."""
from __future__ import annotations

import numpy as np
try:
    from scipy.signal import fftconvolve
except ImportError:  # no scipy wheel on this platform (e.g. Android) -- pure-numpy fallback
    from .dsp import fftconvolve

from . import instruments as inst_lib
from . import synth
from .song import Song, SongTrack

SR = synth.SR

# General-MIDI program ranges -> a TuneSpark patch that suits it
_GM_MAP = [
    (0, 1, "soft_piano"), (1, 2, "bright_piano"), (2, 6, "classic_ep"), (6, 7, "harpsichord"), (7, 8, "clavinet"),
    (8, 9, "celesta"), (9, 10, "music_box"), (10, 11, "music_box"), (11, 12, "vibraphone"), (12, 16, "marimba"),
    (16, 17, "drawbar_organ"), (17, 19, "rock_organ"), (19, 21, "church_organ"), (21, 24, "drawbar_organ"),
    (24, 25, "nylon_guitar"), (25, 32, "steel_guitar"), (32, 40, "round_bass"), (40, 41, "solo_violin"),
    (41, 42, "solo_violin"), (42, 44, "cello"), (44, 45, "string_ensemble"), (45, 46, "pizzicato"),
    (46, 47, "harp"), (47, 48, "soft_piano"), (48, 52, "string_ensemble"), (52, 55, "choir_pad"),
    (55, 56, "chord_stab"), (56, 57, "trumpet_lead"), (57, 64, "soft_horns"), (64, 72, "sax_lead"),
    (72, 73, "flute"), (73, 74, "flute"), (74, 80, "pan_pipe"), (80, 81, "square_lead"), (81, 88, "saw_lead"),
    (88, 104, "warm_pad"), (104, 112, "steel_guitar"), (112, 120, "marimba"), (120, 128, "ocean_texture"),
]


def patch_for_program(program: int) -> str:
    for lo, hi, pid in _GM_MAP:
        if lo <= program < hi:
            return pid
    return "soft_piano"


def default_patch(tr: SongTrack) -> str:
    return "kit_pop" if tr.is_drum else patch_for_program(tr.program)


# GM percussion note -> our drum voices
def drum_voice(note: int) -> str | None:
    if note in (35, 36):
        return "kick"
    if note in (38, 40):
        return "snare"
    if note in (37, 39):
        return "rim" if note == 37 else "clap"
    if note in (42, 44):
        return "hat"
    if note == 46:
        return "ohat"
    if note in (41, 43, 45, 47, 48, 50):
        return "tom"
    if note in (49, 52, 55, 57):
        return "crash"
    if note in (51, 53, 59):
        return "ride"
    return None


def _bucket(d: float) -> float:
    """Round durations so the note cache gets hits: fine for short notes, coarser for long."""
    if d < 0.3:
        return max(0.06, round(d / 0.04) * 0.04)
    if d < 1.0:
        return round(d / 0.1) * 0.1
    return min(6.0, round(d / 0.25) * 0.25)


def render_song(song: Song, instruments: dict[int, str] | None = None, tempo_scale: float = 1.0,
                start_beat: float = 0.0, progress=None, cancel=None, max_seconds: float = 900.0) -> np.ndarray:
    """Stereo float32 (n, 2). `instruments` maps track index -> patch id. Muted tracks are skipped.
    tempo_scale 0.5 = half speed."""
    instruments = instruments or {}
    t0 = song.beat_to_sec(start_beat) * tempo_scale
    total = min(song.seconds * tempo_scale, max_seconds) - t0
    n_total = int((max(total, 0.5) + 3.0) * SR)
    mix = np.zeros(n_total, dtype=np.float32)
    sends = np.zeros(n_total, dtype=np.float32)
    work = sum(len(t.notes) for t in song.tracks if not t.muted) or 1
    done = 0
    for ti, tr in enumerate(song.tracks):
        if tr.muted:
            continue
        pid = instruments.get(ti) or default_patch(tr)
        ins = inst_lib.get(pid)
        buf = np.zeros(n_total, dtype=np.float32)
        level = (0.55 if tr.is_drum else 0.8) * 1.0
        for n in tr.notes:
            if cancel and cancel():
                return np.zeros((1, 2), dtype=np.float32)
            if n.start + n.dur < start_beat:
                continue
            s = (song.beat_to_sec(n.start) * tempo_scale) - t0
            if s > total:
                continue
            vel = int(np.clip(round(n.vel / 8) * 8, 16, 127))
            if tr.is_drum:
                v = drum_voice(n.pitch)
                if not v:
                    continue
                hit = synth.render_drum(pid, v, vel)
                synth._place(buf, hit, max(0, int(s * SR)), 1.0)
            else:
                dur = (song.beat_to_sec(n.start + n.dur) - song.beat_to_sec(n.start)) * tempo_scale
                note = synth.render_note(pid, int(np.clip(n.pitch, 21, 108)), _bucket(max(dur, 0.05)), vel, 0.5, 0.5)
                synth._place(buf, note, max(0, int(s * SR)), 1.0)
            done += 1
            if progress and done % 24 == 0:
                progress(done / work)
        mix += buf * level
        sends += buf * level * float(ins["space"]) * 0.8
    out = np.stack([mix, mix])
    if np.abs(sends).max() > 1e-5:
        ir = synth._reverb_ir(1.8)
        out[0] += fftconvolve(sends, ir[0], mode="full")[:n_total].astype(np.float32) * 0.5
        out[1] += fftconvolve(sends, ir[1], mode="full")[:n_total].astype(np.float32) * 0.5
    if progress:
        progress(1.0)
    return synth._master(out.T)

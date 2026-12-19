"""Turn posteriorgrams into notes: own decoder + clean-up (harmonic ghosts, repeats, mono lines)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage, signal

from .model import FPS

MIDI0 = 21        # model bin 0 = A0


@dataclass
class RawNote:
    start: float      # seconds
    end: float
    pitch: int        # MIDI
    amp: float        # mean frame activation 0..1
    onset: float      # onset strength 0..1 (0 = found without an onset)

    @property
    def dur(self) -> float:
        return self.end - self.start


@dataclass
class DecodeParams:
    onset_thresh: float = 0.5
    frame_thresh: float = 0.3
    min_note_s: float = 0.058
    energy_tol: int = 11               # frames of silence tolerated inside a note
    sustain_notes: bool = True         # also keep long held energy that has no onset ("melodia trick")
    sustain_min_s: float = 0.25
    sustain_peak: float = 0.45
    ghost_removal: bool = True
    merge_onset: float = 0.72
    ghost_ratio: float = 1.1           # lower partner must be at least this much stronger than the ghost
    mono: bool = False
    max_polyphony: int = 12
    fmin: int = 28
    fmax: int = 100


def decode(note_p: np.ndarray, onset_p: np.ndarray, p: DecodeParams) -> list[RawNote]:
    F = note_p.copy()
    O = onset_p.copy()
    T = F.shape[0]
    lo, hi = max(0, p.fmin - MIDI0), min(88, p.fmax - MIDI0 + 1)
    F[:, :lo] = 0
    F[:, hi:] = 0
    O[:, :lo] = 0
    O[:, hi:] = 0
    # onsets: local maxima in time above the threshold
    pk = np.zeros_like(O, dtype=bool)
    pk[1:-1] = (O[1:-1] > O[:-2]) & (O[1:-1] >= O[2:])
    ts, ks = np.nonzero(pk & (O >= p.onset_thresh))
    order = np.lexsort((ts, ks))
    ts, ks = ts[order], ks[order]
    claimed = np.zeros(F.shape, dtype=bool)
    min_f = max(1, int(round(p.min_note_s * FPS)))
    A = F >= p.frame_thresh
    cs = np.vstack([np.zeros((1, 88), dtype=np.int32), np.cumsum(~A, axis=0, dtype=np.int32)])   # false counts
    tol = p.energy_tol
    notes: list[RawNote] = []
    idx = np.arange(T + 1)[:, None]
    # nxt[j,k] = first j' >= j where the next `tol` frames are all below threshold
    jj = np.minimum(np.arange(T + 1) + tol, T)
    run_false = (cs[jj] - cs[np.arange(T + 1)]) >= (jj - np.arange(T + 1))[:, None]
    run_false |= (np.arange(T + 1) >= T - 1)[:, None]
    big = T + 5
    nxt = np.flip(np.minimum.accumulate(np.flip(np.where(run_false, idx, big), axis=0), axis=0), axis=0)
    for pos, (t, k) in enumerate(zip(ts, ks)):
        end = min(int(nxt[t + 1, k]), T) if t + 1 <= T else T
        # a new onset on the same pitch ends this note a couple of frames before it
        if pos + 1 < len(ts) and ks[pos + 1] == k:
            end = min(end, max(t + 1, int(ts[pos + 1]) - 1))
        if end - t <= min_f:
            continue
        seg = F[t:end, k]
        notes.append(RawNote(t / FPS, end / FPS, k + MIDI0, float(seg.mean()), float(O[t, k])))
        claimed[t:end, k] = True
        if k > 0:
            claimed[t:end, k - 1] = True
        if k < 87:
            claimed[t:end, k + 1] = True
    if p.sustain_notes:
        rest = (F >= p.frame_thresh) & ~claimed
        # also bridge short gaps so one held note isn't cut up
        lab, n = ndimage.label(rest, structure=np.array([[0, 1, 0], [0, 1, 0], [0, 1, 0]]))
        if n:
            sl = ndimage.find_objects(lab)
            for i, s in enumerate(sl):
                t0, t1 = s[0].start, s[0].stop
                k = s[1].start
                if (t1 - t0) / FPS < p.sustain_min_s:
                    continue
                seg = F[t0:t1, k]
                if seg.max() < p.sustain_peak:
                    continue
                notes.append(RawNote(t0 / FPS, t1 / FPS, k + MIDI0, float(seg.mean()), 0.0))
    notes.sort(key=lambda n: (n.start, n.pitch))
    return cleanup(notes, p)


HARMONIC_INTERVALS = (12, 19, 24, 28, 31)       # octave, octave+fifth, 2 octaves, ...


def _overlap(a: RawNote, b: RawNote) -> float:
    return max(0.0, min(a.end, b.end) - max(a.start, b.start))


def cleanup(notes: list[RawNote], p: DecodeParams) -> list[RawNote]:
    if not notes:
        return notes
    notes = list(notes)
    # 1) same-pitch notes that overlap or touch with no fresh onset: merge
    notes.sort(key=lambda n: (n.pitch, n.start))
    merged: list[RawNote] = []
    for n in notes:
        if merged and merged[-1].pitch == n.pitch and n.start <= merged[-1].end + 0.08 and n.onset < p.merge_onset:
            m = merged[-1]
            tot = m.dur + n.dur
            m.amp = (m.amp * m.dur + n.amp * n.dur) / tot
            m.end = max(m.end, n.end)
        else:
            merged.append(n)
    notes = merged
    notes.sort(key=lambda n: (n.start, n.pitch))
    # 2) harmonic ghosts: a quieter note an octave (or 12+7, 24...) above a stronger note that starts with it
    if p.ghost_removal:
        by_pitch: dict[int, list[RawNote]] = {}
        for n in notes:
            by_pitch.setdefault(n.pitch, []).append(n)
        drop = set()
        for n in notes:
            for iv in HARMONIC_INTERVALS:
                for low in by_pitch.get(n.pitch - iv, ()):
                    if abs(low.start - n.start) > 0.06 or id(n) in drop:
                        continue
                    ov = _overlap(low, n)
                    if ov >= 0.6 * n.dur and low.amp >= p.ghost_ratio * n.amp:
                        drop.add(id(n))
                        break
        notes = [n for n in notes if id(n) not in drop]
    # 3) short blips
    notes = [n for n in notes if n.dur >= p.min_note_s]
    # 4) monophonic line (voice, flute, lead): keep the most convincing note at each time
    if p.mono:
        notes.sort(key=lambda n: -(n.amp * (0.5 + n.onset)))
        kept: list[RawNote] = []
        for n in notes:
            clash = [k for k in kept if _overlap(k, n) > 0.04]
            if not clash:
                kept.append(n)
            else:
                # trim against neighbours when the overlap is small, else drop
                if all(_overlap(k, n) < 0.35 * min(k.dur, n.dur) for k in clash):
                    for k in clash:
                        if k.start <= n.start:
                            n = RawNote(max(n.start, k.end), n.end, n.pitch, n.amp, n.onset)
                        else:
                            n = RawNote(n.start, min(n.end, k.start), n.pitch, n.amp, n.onset)
                    if n.dur >= p.min_note_s:
                        kept.append(n)
        notes = sorted(kept, key=lambda n: (n.start, n.pitch))
    # 5) cap polyphony
    if p.max_polyphony and len(notes) > p.max_polyphony:
        events = sorted([(n.start, 1, i) for i, n in enumerate(notes)] + [(n.end, 0, i) for i, n in enumerate(notes)])
        active: set[int] = set()
        remove: set[int] = set()
        for _t, kind, i in events:
            if kind == 0:
                active.discard(i)
            else:
                active.add(i)
                live = [j for j in active if j not in remove]
                if len(live) > p.max_polyphony:
                    weakest = min(live, key=lambda j: notes[j].amp)
                    remove.add(weakest)
                    active.discard(weakest)
        notes = [n for i, n in enumerate(notes) if i not in remove]
    return notes


def to_velocity(amp: float, lo: float = 0.25, hi: float = 0.85) -> int:
    x = float(np.clip((amp - lo) / (hi - lo), 0.0, 1.0))
    return int(round(38 + 82 * x ** 0.85))

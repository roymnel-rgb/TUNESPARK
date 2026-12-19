"""Tempo, beat grid and bar-line detection from the note-onset activations."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage

from .model import FPS


@dataclass
class Tempo:
    bpm: float
    phase_s: float          # time of a beat
    beats_per_bar: int
    downbeat_s: float       # time of a bar line (beat 1)
    confidence: float       # 1.0 = onsets sit on the grid, ~0 = no steady beat found
    confident: bool


def _strength(O: np.ndarray) -> np.ndarray:
    s = O.sum(axis=1).astype(np.float64)
    s = ndimage.gaussian_filter1d(s, 1.0)
    s = s - ndimage.uniform_filter1d(s, int(FPS * 0.6))
    return np.clip(s, 0, None)


def _comb(s: np.ndarray, bpm: float, phases: np.ndarray) -> np.ndarray:
    L = FPS * 60.0 / bpm
    T = len(s)
    m = np.arange(0, int((T - 1) / L) + 1)
    idx = phases[:, None] + L * m[None, :]
    ok = idx < T - 1
    vals = np.interp(np.where(ok, idx, 0), np.arange(T), s) * ok
    return vals.sum(axis=1) / np.maximum(ok.sum(axis=1), 1)


def estimate_tempo(onset_p: np.ndarray, note_p: np.ndarray | None = None, fixed_bpm: float | None = None,
                   beats_per_bar: int | None = None, lo: float = 55.0, hi: float = 190.0) -> Tempo:
    s = _strength(onset_p)
    T = len(s)
    if T < int(FPS * 4) or s.max() <= 0:
        b = fixed_bpm or 120.0
        return Tempo(b, 0.0, beats_per_bar or 4, 0.0, 0.0, False)
    # autocorrelation of the onset curve
    n = 1 << int(np.ceil(np.log2(2 * T)))
    f = np.fft.rfft(s - s.mean(), n)
    ac = np.fft.irfft(f * np.conj(f))[: int(FPS * 4.2)]
    ac = ac / max(ac[0], 1e-9)
    lags = np.arange(len(ac))

    def acv(lag):
        return np.interp(lag, lags, ac)

    cands = np.arange(lo, hi, 0.25)
    prior = np.exp(-0.5 * (np.log2(cands / 112.0) / 0.55) ** 2)
    score = np.zeros(len(cands))
    for h, w in ((1, 1.0), (2, 0.6), (3, 0.35), (4, 0.3)):
        score += w * acv(h * FPS * 60.0 / cands)
    if fixed_bpm:
        best = fixed_bpm
    else:
        score = score * (0.35 + 0.65 * prior)
        best = float(cands[int(np.argmax(score))])
        # refine on the comb score (long-term, so error doesn't pile up over a whole song)
    span = np.arange(best * 0.96, best * 1.04, best * 0.001) if not fixed_bpm else np.array([fixed_bpm])
    top, topb, topp = -1.0, best, 0.0
    allc = []
    for b in span:
        L = FPS * 60.0 / b
        phases = np.arange(0, L, 0.5)
        c = _comb(s, b, phases)
        j = int(np.argmax(c))
        allc.append(c.mean())
        if c[j] > top:
            top, topb, topp = c[j], float(b), float(phases[j])
    mean = float(np.mean(allc)) if allc else 1e-9
    conf = float(np.clip((top / max(mean, 1e-9) - 1.0) / 2.0, 0.0, 1.0))
    bpm = topb
    # bar line: which of the next 4 (or 3) beats carries the most low-register/loud onsets?
    L = FPS * 60.0 / bpm
    if note_p is not None and note_p.shape[1] >= 40:
        low = _strength(onset_p[:, :28])
        w = s / max(s.max(), 1e-9) + 0.8 * low / max(low.max(), 1e-9)
    else:
        w = s
    nb = int((T - 1 - topp) / L)

    def accent(per):
        out = np.zeros(per)
        for m in range(nb):
            out[m % per] += np.interp(topp + m * L, np.arange(T), w)
        return out / max(1, nb / per)

    a4, a3 = accent(4), accent(3)
    if beats_per_bar is None:
        # 3/4 only if the 3-beat accent pattern is clearly sharper than the 4-beat one
        beats_per_bar = 3 if (a3.max() / max(a3.mean(), 1e-9)) > 1.35 * (a4.max() / max(a4.mean(), 1e-9)) else 4
    a = a3 if beats_per_bar == 3 else a4
    down = int(np.argmax(a)) if beats_per_bar in (3, 4) else 0
    phase_s = topp / FPS
    return Tempo(round(bpm, 2), phase_s, beats_per_bar, phase_s + down * 60.0 / bpm, conf, conf >= 0.12)

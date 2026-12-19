"""Count-in and metronome clicks, mixed under the backing track while you record."""
from __future__ import annotations

import numpy as np

from .audio_export import SR


def click(accent: bool) -> np.ndarray:
    f = 1760.0 if accent else 1175.0
    n = int(0.05 * SR)
    t = np.arange(n) / SR
    return (np.sin(2 * np.pi * f * t) * np.exp(-t * 85.0) * (0.55 if accent else 0.38)).astype(np.float32)


def compose(backing: np.ndarray | None, bpm: float, beats_per_bar: int, total_beats: float,
            count_in_beats: int, metronome: bool) -> np.ndarray:
    """Stereo audio: [count-in][backing + optional clicks]. The song itself starts `count_in_beats` in."""
    spb = 60.0 / bpm
    cin = int(round(count_in_beats * spb * SR))
    song = len(backing) if backing is not None else int((total_beats * spb + 0.5) * SR)
    out = np.zeros((cin + song, 2), dtype=np.float32)
    if backing is not None:
        out[cin:cin + len(backing)] += backing.astype(np.float32)

    def put(at_beat: float, accent: bool):
        i = int(round(at_beat * spb * SR))
        c = click(accent)
        j = min(len(out), i + len(c))
        if i < j:
            out[i:j, 0] += c[: j - i]
            out[i:j, 1] += c[: j - i]

    for b in range(count_in_beats):
        put(b, b % beats_per_bar == 0)
    if metronome:
        for b in range(int(total_beats)):
            put(count_in_beats + b, b % beats_per_bar == 0)
    return np.clip(out, -1.0, 1.0)

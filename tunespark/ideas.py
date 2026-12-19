"""Little idea generators: a 'spark' phrase for people who are stuck, and starter tunes."""
from __future__ import annotations

import random

from .model import Project
from .theory import Key

# (start, dur, scale-degree offset from tonic in scale steps, octave-ish)
_RHYTHMS = [
    [(0, 1), (1, 1), (2, 1), (3, 1)],
    [(0, 1.5), (1.5, 0.5), (2, 1), (3, 1)],
    [(0, 0.5), (0.5, 0.5), (1, 1), (2, 2)],
    [(0, 1), (1, 0.5), (1.5, 0.5), (2, 2)],
    [(0, 2), (2, 1), (3, 1)],
]


def spark_phrase(project: Project, seed: int | None = None, start_bar: int = 0, bars: int = 2) -> int:
    """Add a gentle 2-bar phrase that follows the rules (in key, stepwise, ends on a stable note).
    Returns the number of notes added."""
    rng = random.Random(seed)
    key: Key = project.key
    bpb = project.beats_per_bar
    tonic = 60 + key.root if key.root < 7 else 48 + key.root
    cur = key.scale_step(tonic, rng.choice([0, 2, 4]))
    count = 0
    for b in range(bars):
        rhythm = rng.choice(_RHYTHMS)
        if bpb == 3:
            rhythm = [(0, 1), (1, 1), (2, 1)] if rng.random() < 0.5 else [(0, 2), (2, 1)]
        for i, (off, du) in enumerate(rhythm):
            beat = (start_bar + b) * bpb + off
            if beat + du > project.total_beats:
                break
            last_note = b == bars - 1 and i == len(rhythm) - 1
            if last_note:
                # land on the home note or the 5th, nicely
                tgt = [p for p in range(cur - 5, cur + 6) if p % 12 in (key.root, key.scale[4])]
                cur = min(tgt, key=lambda p: abs(p - cur)) if tgt else cur
            else:
                step = rng.choice([-2, -1, -1, 0, 1, 1, 2])
                cur = key.scale_step(cur, step) if step else cur
                cur = max(55, min(76, cur))
            project.add_note(beat, du if not last_note else max(du, 2.0 if bpb == 4 else 2.0), cur)
            count += 1
    return count


def example_tune(name: str) -> Project:
    """Public-domain starter melodies so people can see how the app works."""
    p = Project()
    if name == "ode":
        p.title = "Joyful Tune"
        p.key_root, p.key_mode, p.bpm, p.bars = 0, "major", 108, 8
        # Beethoven's 'Ode to Joy' theme (public domain)
        seq = [(64, 1), (64, 1), (65, 1), (67, 1), (67, 1), (65, 1), (64, 1), (62, 1),
               (60, 1), (60, 1), (62, 1), (64, 1), (64, 1.5), (62, 0.5), (62, 2),
               (64, 1), (64, 1), (65, 1), (67, 1), (67, 1), (65, 1), (64, 1), (62, 1),
               (60, 1), (60, 1), (62, 1), (64, 1), (62, 1.5), (60, 0.5), (60, 2)]
    elif name == "twinkle":
        p.title = "Little Star Tune"
        p.key_root, p.key_mode, p.bpm, p.bars = 0, "major", 96, 8
        seq = [(60, 1), (60, 1), (67, 1), (67, 1), (69, 1), (69, 1), (67, 2),
               (65, 1), (65, 1), (64, 1), (64, 1), (62, 1), (62, 1), (60, 2),
               (67, 1), (67, 1), (65, 1), (65, 1), (64, 1), (64, 1), (62, 2),
               (67, 1), (67, 1), (65, 1), (65, 1), (64, 1), (62, 1), (60, 2)]
    else:
        return p
    t = 0.0
    for pitch, du in seq:
        if t + du > p.total_beats + 1e-6:
            break
        p.add_note(t, du * 0.95 if du <= 1 else du, pitch)
        t += du
    return p

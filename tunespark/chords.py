"""Chord fitting (melody -> chords) and accompaniment pattern generation."""
from __future__ import annotations

from .model import ChordEvent, Project
from .theory import Chord, Key

# ---------------------------------------------------------------------------
# progression "taste" – which degree tends to follow which
# ---------------------------------------------------------------------------
_TRANS = {
    (5, 1): 2.0, (4, 5): 1.2, (2, 5): 1.4, (1, 4): 1.0, (1, 5): 0.8, (1, 6): 0.9,
    (6, 4): 1.2, (4, 1): 0.9, (6, 2): 0.8, (6, 5): 0.7, (3, 6): 1.0, (5, 6): 0.8,
    (7, 1): 1.0, (5, 4): -0.3, (3, 4): 0.8, (1, 2): 0.5, (2, 3): 0.3, (7, 3): 0.5,
    (4, 2): 0.4, (6, 7): 1.0, (1, 7): 0.8, (7, 6): 1.0, (3, 7): 1.0, (6, 3): 0.8,
    (2, 4): 0.2, (4, 6): 0.4, (5, 3): 0.2,
}


def _trans(a: int, b: int) -> float:
    if a == b:
        return -0.2
    return _TRANS.get((a, b), 0.0)


def candidates(key: Key, rich: bool) -> list[tuple[int, Chord]]:
    cands = list(key.diatonic_chords(False))
    if rich:
        cands += [c for c in key.diatonic_chords(True) if c[1].quality not in ("maj", "min", "dim")]
    # a diminished chord on degree 7 is rarely what a beginner wants
    return [c for c in cands if not (c[1].quality in ("dim", "hdim") and c[0] == 7)]


def _segment_fit(project: Project, start: float, end: float, chord: Chord, key: Key) -> float:
    """How well does `chord` sit under the melody between start and end? (about -0.6 .. 1.6)"""
    bpb = project.beats_per_bar
    total = 0.0
    weight = 0.0
    pcs = set(chord.pcs)
    for n in project.notes:
        ov = min(end, n.end) - max(start, n.start)
        if ov <= 1e-6:
            continue
        # notes that start the segment or land on the main beats matter more
        on_start = abs(n.start - start) < 1e-6
        beat_in_bar = n.start % bpb
        strong = 1.5 if (on_start or abs(beat_in_bar - round(beat_in_bar)) < 1e-6 and
                         (round(beat_in_bar) % 2 == 0)) else 1.0
        w = min(ov, 2.0) * strong
        if n.pitch % 12 in pcs:
            s = 1.0
        elif key.in_scale(n.pitch):
            s = -0.15
        else:
            s = -0.6
        total += s * w
        weight += w
    if weight == 0:
        return 0.0
    fit = total / weight
    # prefer simple triads unless a 7th genuinely helps
    if len(chord.intervals) == 4:
        fit -= 0.03
    return fit


def segments(project: Project) -> list[tuple[float, float]]:
    seg = []
    t = 0.0
    step = max(0.5, project.chord_beats)
    total = project.total_beats
    while t < total - 1e-6:
        seg.append((t, min(step, total - t)))
        t += step
    return seg


def auto_chords(project: Project, respect_locks: bool = True) -> list[ChordEvent]:
    """Choose a chord for every segment using a small Viterbi search."""
    key = project.key
    cands = candidates(key, project.rich_chords)
    segs = segments(project)
    if not segs:
        return []
    old = {round(c.start, 4): c for c in project.chords if c.locked and respect_locks}
    n_states = len(cands)
    NEG = -1e9
    score = [[NEG] * n_states for _ in segs]
    back = [[0] * n_states for _ in segs]
    tonic_degree = 1
    for si, (st, du) in enumerate(segs):
        locked = old.get(round(st, 4))
        for ci, (deg, ch) in enumerate(cands):
            if locked is not None and abs(locked.dur - du) < 1e-6:
                allowed = (ch.root == locked.root and ch.quality == locked.quality)
                if not allowed:
                    continue
            emit = 1.6 * _segment_fit(project, st, st + du, ch, key)
            if si == 0:
                emit += 1.0 if deg == tonic_degree else (0.2 if deg in (4, 6) else 0.0)
                score[si][ci] = emit
                continue
            best, arg = NEG, 0
            for pj, (pdeg, pch) in enumerate(cands):
                if score[si - 1][pj] <= NEG / 2:
                    continue
                s = score[si - 1][pj] + _trans(pdeg, deg)
                if pch == ch:
                    s -= 0.15
                if s > best:
                    best, arg = s, pj
            if best > NEG / 2:
                score[si][ci] = best + emit
                back[si][ci] = arg
        if si == len(segs) - 1:
            for ci, (deg, ch) in enumerate(cands):
                if score[si][ci] > NEG / 2 and deg == tonic_degree and ch.quality in ("maj", "min"):
                    score[si][ci] += 2.5
    last = max(range(n_states), key=lambda i: score[-1][i])
    picks = [last]
    for si in range(len(segs) - 1, 0, -1):
        picks.append(back[si][picks[-1]])
    picks.reverse()
    events = []
    for (st, du), ci in zip(segs, picks):
        ch = cands[ci][1]
        locked = old.get(round(st, 4))
        events.append(ChordEvent(st, du, ch.root, ch.quality,
                                 locked=bool(locked and locked.root == ch.root and locked.quality == ch.quality)))
    return events


def suggestions(project: Project, event: ChordEvent) -> list[dict]:
    """Ranked chord options for one segment, with a beginner-friendly explanation.

    Plain triads come first; jazzier 7th chords are flagged with rich=True."""
    key = project.key
    out = []
    seen = set()
    plain = candidates(key, False)
    jazzy = [(d, c) for d, c in key.diatonic_chords(True) if len(c.intervals) == 4]
    for rich, group in ((False, plain), (True, jazzy)):
        for deg, ch in group:
            if (ch.root, ch.quality) in seen:
                continue
            seen.add((ch.root, ch.quality))
            fit = _segment_fit(project, event.start, event.end, ch, key)
            out.append({
                "chord": ch, "degree": deg, "fit": fit, "rich": rich,
                "name": ch.name(key.flats), "numeral": key.numeral(ch),
                "feeling": key.chord_feeling(ch),
            })
    out.sort(key=lambda d: (d["rich"], -d["fit"]))
    return out


# ---------------------------------------------------------------------------
# accompaniment
# ---------------------------------------------------------------------------
ACCOMP_STYLES = {
    "held": ("Soft & held", "Chords ring out calmly. Great for dreamy tunes."),
    "half": ("Slow ballad", "Chords change twice per bar for a gentle pulse."),
    "pop_strum": ("Pop strum", "A bouncy strum like an acoustic guitar."),
    "gentle_arp": ("Gentle arpeggio", "Chord notes rippling up and down."),
    "offbeat": ("Off-beat pulse", "Short chords on the off-beats: dancey!"),
    "stabs": ("Big stabs", "Punchy hits for a bold, energetic feel."),
}
BASS_STYLES = {
    "off": ("No bass", "Leave the low end empty."),
    "root": ("Simple roots", "One deep note per chord."),
    "root_fifth": ("Root & fifth", "Rock-solid and easy on the ear."),
    "pump": ("Eighth-note pump", "Driving, steady eighth notes."),
    "walk": ("Walking", "A moving line that connects the chords."),
    "octave": ("Octave bounce", "Bouncing between low and high roots."),
}
DRUM_STYLES = {
    "none": ("No drums", "Just melody and harmony."),
    "soft": ("Soft pulse", "Quiet and gentle."),
    "ballad": ("Ballad", "Slow and spacious."),
    "pop": ("Pop beat", "The classic kick-snare groove."),
    "rock": ("Rock", "Bigger and more driving."),
    "dance": ("Dance", "Four-on-the-floor kick."),
}


def voicing(chord: Chord, prev: list[int] | None, center: int = 62) -> list[int]:
    """Pick an inversion that stays close to the previous chord (smooth voice leading)."""
    pcs = list(chord.pcs)
    best = None
    best_cost = 1e9
    # build candidate voicings: every inversion across octaves near the centre
    for inv in range(len(pcs)):
        order = pcs[inv:] + pcs[:inv]
        for base in (center - 12, center, center - 6):
            notes = []
            p = base - (base % 12) + order[0]
            if p < base - 6:
                p += 12
            notes.append(p)
            for pc in order[1:]:
                q = notes[-1] + 1
                while q % 12 != pc:
                    q += 1
                notes.append(q)
            top = max(notes)
            if top > center + 12 or min(notes) < center - 14:
                continue
            if prev:
                cost = sum(abs(a - b) for a, b in zip(sorted(notes), sorted(prev)))
            else:
                cost = abs(sum(notes) / len(notes) - center)
            if cost < best_cost:
                best_cost, best = cost, notes
    return sorted(best) if best else [center + i for i in (0, 4, 7)]


def _pattern(style: str, bpb: int):
    """Return list of (offset, dur, kind) where kind is 'all' or arpeggio index."""
    if style == "held":
        return [(0, bpb, "all")]
    if style == "half":
        return [(0, 2, "all"), (2, bpb - 2, "all")] if bpb == 4 else [(0, 1, "all"), (1, 2, "all")]
    if style == "pop_strum":
        if bpb == 4:
            return [(0, 1.0, "all"), (1.0, 0.5, "all"), (1.5, 1.0, "all"), (2.5, 0.5, "all"),
                    (3.0, 0.5, "all"), (3.5, 0.5, "all")]
        return [(0, 1, "all"), (1, 0.5, "all"), (1.5, 0.5, "all"), (2, 1, "all")]
    if style == "gentle_arp":
        idx = [0, 1, 2, 3, 2, 1, 2, 1] if bpb == 4 else [0, 1, 2, 3, 2, 1]
        return [(i * 0.5, 0.55, k) for i, k in enumerate(idx)]
    if style == "offbeat":
        return [(i + 0.5, 0.4, "all") for i in range(bpb)]
    if style == "stabs":
        return [(0, 0.75, "all"), (1.5, 0.5, "all"), (2.5 if bpb == 4 else 2, 0.5, "all")]
    return [(0, bpb, "all")]


def _bass_pitch(root_pc: int) -> int:
    p = 36 + root_pc
    return p - 12 if p > 47 else p


def _drum_pattern(style: str, bpb: int):
    """List of (offset_in_bar, drum_name, velocity)."""
    ev = []
    if style == "none":
        return ev
    if bpb == 3:
        ev += [(0, "kick", 100), (1, "rim", 70), (2, "rim", 70)]
        if style in ("pop", "rock", "dance"):
            ev += [(i * 0.5, "hat", 55 if i % 2 else 72) for i in range(6)]
        else:
            ev += [(i, "hat", 50) for i in range(3)]
        return ev
    if style == "soft":
        ev += [(0, "kick", 80), (2, "kick", 70), (1, "rim", 55), (3, "rim", 55)]
        ev += [(i, "hat", 40) for i in range(4)]
    elif style == "ballad":
        ev += [(0, "kick", 90), (2.5, "kick", 70), (2, "snare", 80)]
        ev += [(i, "hat", 48) for i in range(4)]
    elif style == "pop":
        ev += [(0, "kick", 105), (2, "kick", 95), (2.5, "kick", 80), (1, "snare", 100), (3, "snare", 100)]
        ev += [(i * 0.5, "hat", 52 if i % 2 else 75) for i in range(8)]
    elif style == "rock":
        ev += [(0, "kick", 110), (2, "kick", 100), (2.5, "kick", 85), (1, "snare", 108), (3, "snare", 108)]
        ev += [(i * 0.5, "hat", 60 if i % 2 else 85) for i in range(8)]
        ev += [(3.5, "ohat", 70)]
    elif style == "dance":
        ev += [(i, "kick", 105) for i in range(4)] + [(1, "clap", 95), (3, "clap", 95)]
        ev += [(i + 0.5, "hat", 75) for i in range(4)]
    return ev


def generate_backing(project: Project) -> dict[str, list]:
    """Turn chords + style choices into note events (beats).

    Returns {'melody': [(start,dur,pitch,vel)], 'chords': [...], 'bass': [...],
             'drums': [(start,name,vel)]}
    """
    bpb = project.beats_per_bar
    total = project.total_beats
    tracks: dict[str, list] = {"melody": [], "chords": [], "bass": [], "drums": []}
    for n in project.sorted_notes():
        if n.start < total:
            tracks["melody"].append((n.start, min(n.dur, total - n.start + 1.0), n.pitch, n.vel))
    if not project.chords:
        return tracks
    events = sorted(project.chords, key=lambda c: c.start)
    last_bar_start = total - bpb
    prev_voicing = None
    for ci, ev in enumerate(events):
        v = voicing(ev.chord, prev_voicing)
        prev_voicing = v
        arp = v + [v[0] + 12]
        if len(arp) < 4:
            arp = arp + [v[1] + 12]
        # walk through each bar the chord covers
        bar = int(ev.start // bpb)
        t = ev.start
        while t < ev.end - 1e-6:
            bar_start = bar * bpb
            seg_end = min(ev.end, bar_start + bpb)
            final_bar = bar_start >= last_bar_start - 1e-6
            style = "held" if final_bar else project.accomp_style
            pat = _pattern(style, bpb)
            for off, du, kind in pat:
                s = bar_start + off
                if s < t - 1e-6 or s >= seg_end - 1e-6:
                    continue
                d = min(du, seg_end - s) if style != "held" else (total - s if final_bar else seg_end - s)
                vel = 78 if off == 0 else 66
                if kind == "all":
                    for k, p in enumerate(v):
                        tracks["chords"].append((s + k * 0.012, d, p, vel))
                else:
                    tracks["chords"].append((s, d, arp[kind % len(arp)], vel + 4))
            t = seg_end
            bar += 1
        # bass ---------------------------------------------------------
        if project.bass_style != "off":
            _bass_for_event(project, ev, events[ci + 1] if ci + 1 < len(events) else None,
                            tracks["bass"], last_bar_start)
    # drums -------------------------------------------------------------
    if project.drum_style != "none":
        for bar in range(project.bars):
            bs = bar * bpb
            final_bar = bs >= last_bar_start - 1e-6
            if final_bar:
                tracks["drums"] += [(bs, "kick", 105), (bs, "crash", 95)]
                continue
            for off, name, vel in _drum_pattern(project.drum_style, bpb):
                tracks["drums"].append((bs + off, name, vel))
            # a little fill before every 4th bar
            if project.drum_style in ("pop", "rock", "dance") and bar % 4 == 3 and bpb == 4:
                tracks["drums"] += [(bs + 3.0, "tom", 80), (bs + 3.25, "tom", 85),
                                    (bs + 3.5, "snare", 90), (bs + 3.75, "snare", 100)]
            if bar % 4 == 0 and bar > 0 and project.drum_style != "soft":
                tracks["drums"].append((bs, "crash", 80))
    return tracks


def _bass_for_event(project, ev, nxt, out, last_bar_start):
    bpb = project.beats_per_bar
    style = project.bass_style
    root = _bass_pitch(ev.root)
    fifth = root + 7 if root + 7 <= 52 else root - 5
    third_iv = 3 if ev.quality in ("min", "min7", "dim", "hdim") else 4
    third = root + third_iv
    bar = int(ev.start // bpb)
    t = ev.start
    while t < ev.end - 1e-6:
        bs = bar * bpb
        seg_end = min(ev.end, bs + bpb)
        final = bs >= last_bar_start - 1e-6
        if final or style == "root":
            out.append((max(t, bs), (project.total_beats - max(t, bs)) if final else seg_end - max(t, bs), root, 96))
        elif style == "root_fifth":
            half = bpb / 2 if bpb == 4 else 1.5
            out.append((bs, half - 0.1, root, 98))
            if bs + half < seg_end - 1e-6:
                out.append((bs + half, seg_end - bs - half - 0.05, fifth, 85))
        elif style == "pump":
            for i in range(bpb * 2):
                s = bs + i * 0.5
                if bs <= s < seg_end - 1e-6:
                    out.append((s, 0.42, root, 96 if i % 2 == 0 else 78))
        elif style == "octave":
            for i in range(bpb * 2):
                s = bs + i * 0.5
                if bs <= s < seg_end - 1e-6:
                    out.append((s, 0.42, root + (12 if i % 2 else 0), 94 if i % 2 == 0 else 80))
        elif style == "walk":
            if bpb == 4:
                nroot = _bass_pitch(nxt.root) if nxt else root
                approach = nroot - 1 if nroot > root else nroot + 1
                line = [root, third, fifth, approach]
            else:
                line = [root, third, fifth]
            for i, p in enumerate(line):
                s = bs + i
                if bs <= s < seg_end - 1e-6:
                    out.append((s, 0.9, p, 96 if i == 0 else 84))
        t = seg_end
        bar += 1

"""Analyse a tune against simple musical 'rules of thumb' and suggest fixes.

Every problem comes with plain-English advice. Where a safe mechanical fix
exists, the tip carries a `fix` key that `apply_fix` can run in one click.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .model import Note, Project
from .theory import Key, note_name, pitch_name

LOW_OK, HIGH_OK = 45, 86


@dataclass
class Tip:
    id: str
    level: str                 # 'good' | 'tip' | 'warn'
    title: str
    text: str
    note_ids: list[int] = field(default_factory=list)
    fix: str | None = None
    fix_label: str = ""


@dataclass
class Report:
    tips: list[Tip]
    score: int                 # 0..100
    stars: int                 # 0..5
    headline: str

    @property
    def warns(self):
        return [t for t in self.tips if t.level == "warn"]

    @property
    def goods(self):
        return [t for t in self.tips if t.level == "good"]


def _bar_of(project: Project, beat: float) -> int:
    return int(beat // project.beats_per_bar) + 1


def _bars_text(project: Project, notes: list[Note]) -> str:
    bars = sorted({_bar_of(project, n.start) for n in notes})
    if len(bars) == 1:
        return f"bar {bars[0]}"
    if len(bars) <= 4:
        return "bars " + ", ".join(map(str, bars))
    return f"bars {bars[0]}–{bars[-1]} and others"


def _passing_ok(prev: Note | None, n: Note, nxt: Note | None) -> bool:
    """A short out-of-key note that slides smoothly between two neighbours is fine."""
    if prev is None or nxt is None or n.dur > 0.55:
        return False
    a, b = n.pitch - prev.pitch, nxt.pitch - n.pitch
    return 0 < abs(a) <= 2 and 0 < abs(b) <= 2 and (a > 0) == (b > 0)


def analyse(project: Project) -> Report:
    key = project.key
    flats = key.flats
    notes = project.sorted_notes()
    tips: list[Tip] = []
    penalty = 0

    if len(notes) < 4:
        return Report(
            [Tip("start", "tip", "Draw a few notes to begin",
                 "Click anywhere on the grid to place a note. Try 8 or more notes, then press "
                 "'Check my tune' and I'll tell you what's working and what could be better.")],
            0, 0, "Waiting for your first notes…")

    # ---- 1. notes outside the key ---------------------------------------
    allowed = key.allowed_pcs()
    out_notes: list[Note] = []
    for i, n in enumerate(notes):
        if n.pitch % 12 in allowed:
            if key.mode == "minor" and n.pitch % 12 == (key.root + 11) % 12:
                nxt = notes[i + 1] if i + 1 < len(notes) else None
                if not (nxt and nxt.pitch % 12 == key.root and nxt.pitch - n.pitch == 1):
                    out_notes.append(n)   # raised 7th that doesn't resolve upward
            continue
        prev = notes[i - 1] if i > 0 else None
        nxt = notes[i + 1] if i + 1 < len(notes) else None
        if _passing_ok(prev, n, nxt):
            continue
        out_notes.append(n)
    if out_notes:
        names = sorted({note_name(n.pitch, flats) for n in out_notes})
        scale_names = ", ".join(note_name(p, flats) for p in key.scale)
        tips.append(Tip(
            "out_of_key", "warn",
            f"{len(out_notes)} note{'s' if len(out_notes) > 1 else ''} outside {key.label}",
            f"In {_bars_text(project, out_notes)} you used {', '.join(names)}, which "
            f"{'is' if len(names) == 1 else 'are'} not in the {key.label} scale "
            f"({scale_names}). Notes outside the key often sound like 'wrong notes'. "
            f"Fix it by sliding each one to its nearest key note, or turn on 'Magic Snap' "
            f"so the grid only lets you pick key notes. (If you love the sound, keep it – "
            f"or try switching the song's key instead.)",
            [n.id for n in out_notes], "snap_scale", "Snap them into the key"))
        penalty += min(30, 6 * len(out_notes))
    else:
        tips.append(Tip("in_key", "good", "Every note belongs to the key ✓",
                        f"All your notes sit inside {key.label}, which is exactly why it sounds like a real song."))

    # ---- 2. leaps ---------------------------------------------------------
    big, tritone = [], []
    for a, b in zip(notes, notes[1:]):
        iv = abs(b.pitch - a.pitch)
        if iv > 12 or iv in (10, 11):
            big.append(b)
        elif iv == 6 and b.start - a.end < 0.5:
            tritone.append(b)
    if big:
        tips.append(Tip(
            "big_leaps", "warn", f"{len(big)} very big jump{'s' if len(big) > 1 else ''}",
            f"In {_bars_text(project, big)} the tune jumps more than an octave or lands a 7th away. "
            "Those leaps are hard to sing and can sound disconnected. Try moving the second note "
            "an octave closer (same note name, just nearer) – I can do that for you.",
            [n.id for n in big], "fix_leaps", "Bring them an octave closer"))
        penalty += min(18, 6 * len(big))
    if tritone:
        tips.append(Tip(
            "tritone", "tip", "A jumpy, tense interval",
            f"In {_bars_text(project, tritone)} two notes are six semitones apart (a 'tritone'), the most "
            "unsettled sound in music. It's fine as a dramatic effect – if it wasn't on purpose, "
            "move one of the notes up or down a step.", [n.id for n in tritone]))
        penalty += 3

    # ---- 3. range ---------------------------------------------------------
    lo = min(n.pitch for n in notes)
    hi = max(n.pitch for n in notes)
    span = hi - lo
    extreme = [n for n in notes if n.pitch < LOW_OK or n.pitch > HIGH_OK]
    if extreme:
        tips.append(Tip(
            "extreme", "warn", "Some notes are very low or very high",
            "A few notes are outside the comfortable range for a voice or a melody instrument "
            "(they get muddy when low and squeaky when high). I can shift them by an octave.",
            [n.id for n in extreme], "octave_in_range", "Move into a comfy range"))
        penalty += 8
    elif span > 17:
        tips.append(Tip(
            "wide_range", "warn", f"Your tune is very wide ({span} semitones)",
            "Most singable tunes stay within about an octave and a half. Try bringing the highest and "
            "lowest notes closer to the middle.", [n.id for n in notes if n.pitch in (lo, hi)],
            "fit_range", "Tuck outliers toward the middle"))
        penalty += 8
    elif span < 4 and len(notes) >= 8:
        tips.append(Tip(
            "narrow_range", "tip", "Your tune stays in a tiny range",
            f"All the notes sit within {span} semitones, so it can feel flat. "
            "Try lifting a few notes in the middle of the tune for a 'chorus' feeling."))
        penalty += 4
    else:
        tips.append(Tip("range_ok", "good", "Comfortable range ✓",
                        f"Your tune goes from {pitch_name(lo, flats)} to {pitch_name(hi, flats)} – easy to sing and easy to remember."))

    # ---- 4. repeated notes -----------------------------------------------
    runs, cur = [], [notes[0]]
    for n in notes[1:]:
        if n.pitch == cur[-1].pitch:
            cur.append(n)
        else:
            if len(cur) >= 4:
                runs.append(cur)
            cur = [n]
    if len(cur) >= 4:
        runs.append(cur)
    if runs:
        flat = [n for r in runs for n in r]
        tips.append(Tip(
            "repeats", "tip", "The same note is repeated many times",
            f"In {_bars_text(project, flat)} one note is played 4+ times in a row. Repetition is "
            "great as a hook, but too much sounds stuck. Nudge every third note up or down one step.",
            [n.id for n in flat], "vary_repeats", "Add gentle variety"))
        penalty += 5

    # ---- 5. start & ending ------------------------------------------------
    first, last = notes[0], notes[-1]
    tonic_pc = key.root
    triad_pcs = {key.root, key.scale[2], key.scale[4]}
    if last.pitch % 12 != tonic_pc:
        tips.append(Tip(
            "ending", "warn", "Your tune doesn't end on the home note",
            f"The last note is {note_name(last.pitch, flats)}, but the home note of {key.label} is "
            f"{note_name(tonic_pc, flats)}. Ending anywhere else leaves the listener hanging, like "
            "a sentence with no full stop. Finish on the home note for a satisfying ending.",
            [last.id], "end_on_home", f"End on {note_name(tonic_pc, flats)}"))
        penalty += 12
    else:
        tips.append(Tip("ending_ok", "good", "Perfect ending on the home note ✓",
                        f"Finishing on {note_name(tonic_pc, flats)} gives the song that 'full stop' feeling."))
    end_beat = project.total_beats
    last_bar_start = (int((last.end - 1e-6) // project.beats_per_bar)) * project.beats_per_bar
    if last.dur < 2 and last.end >= end_beat - project.beats_per_bar - 1e-6:
        tips.append(Tip(
            "ending_long", "tip", "Hold the last note longer",
            "Long final notes feel like a proper finish. Stretch the last note to at least two beats.",
            [last.id], "lengthen_last", "Stretch the last note"))
        penalty += 3
    if first.pitch % 12 in triad_pcs:
        tips.append(Tip("start_ok", "good", "Strong start ✓",
                        "You begin on one of the key's strongest notes (1st, 3rd or 5th), so the tune feels grounded from the first beat."))

    # ---- 6. rhythm & breathing -------------------------------------------
    durs = {round(n.dur * 4) for n in notes}
    if len(notes) >= 6 and len(durs) <= 1:
        tips.append(Tip(
            "same_length", "tip", "All notes are the same length",
            "Mixing long and short notes gives a tune its personality. Try holding the note at the end "
            "of each phrase for longer (drag its right edge), and make a few quick notes in between."))
        penalty += 5
    elif len(durs) >= 3:
        tips.append(Tip("rhythm_ok", "good", "Nice rhythmic variety ✓",
                        "You mix long and short notes, which keeps the tune interesting."))
    gaps = [b.start - a.end for a, b in zip(notes, notes[1:])]
    if project.bars >= 4 and len(notes) >= 8 and (not gaps or max(gaps) < 0.99):
        tips.append(Tip(
            "no_rests", "tip", "No breathing space",
            "The melody never stops, so it's like a sentence with no commas. Leave a gap of a beat "
            "or so at the end of a phrase (try after every 2 or 4 bars)."))
        penalty += 3

    # ---- 7. smoothness ----------------------------------------------------
    steps = sum(1 for a, b in zip(notes, notes[1:]) if 0 < abs(b.pitch - a.pitch) <= 2)
    moves = sum(1 for a, b in zip(notes, notes[1:]) if b.pitch != a.pitch)
    if moves >= 4 and steps / moves >= 0.55:
        tips.append(Tip("smooth", "good", "Smooth, singable movement ✓",
                        "Most of your notes move by small steps, which is what makes a melody easy to hum."))

    # ---- 8. repeated ideas -----------------------------------------------
    bpb = project.beats_per_bar
    sigs: dict[tuple, int] = {}
    for bar in range(project.bars):
        bn = [n for n in notes if bar * bpb <= n.start < (bar + 1) * bpb]
        if len(bn) >= 3:
            base = bn[0].pitch
            sig = tuple((round((n.start - bar * bpb) * 4), round(n.dur * 4), n.pitch - base) for n in bn)
            sigs[sig] = sigs.get(sig, 0) + 1
    if any(v >= 2 for v in sigs.values()):
        tips.append(Tip("motif", "good", "A repeating idea (motif) ✓",
                        "Part of your tune comes back again. Repeating a short idea is the secret of catchy songs!"))
    elif project.bars >= 8 and len(notes) >= 12:
        tips.append(Tip("no_motif", "tip", "Try repeating an idea",
                        "Songs stick in our heads when a short pattern returns. Copy the first two bars "
                        "later in the tune (even changing the last note) to create a hook."))
        penalty += 3

    # ---- 9. how much of the song is used ---------------------------------
    used_bars = _bar_of(project, last.end - 1e-6)
    if used_bars < project.bars * 0.6 and project.bars > 4:
        tips.append(Tip(
            "empty_tail", "tip", "Your tune stops early",
            f"The tune ends in bar {used_bars} but the song is {project.bars} bars long. "
            "Either keep writing, or shorten the song so the ending lands right on time.",
            [], "trim_length", "Shorten the song to fit"))
        penalty += 4

    # ---- 10. chord clashes (only once chords exist) -----------------------
    if project.chords:
        clashes = []
        for idx, n in enumerate(notes):
            ce = project.chord_at(n.start + 1e-6)
            if ce is None or n.pitch % 12 in ce.chord.pcs:
                continue
            starts_chord = abs(n.start - ce.start) < 1e-6 or abs(n.start % bpb) < 1e-6
            held = n.dur >= 1.5
            if not (starts_chord or held):
                continue          # passing notes on weaker beats are normal
            nxt = notes[idx + 1] if idx + 1 < len(notes) else None
            # a quick step that resolves onto a chord note is a normal 'passing' or 'neighbour' note
            if n.dur <= 0.55 and nxt and abs(nxt.pitch - n.pitch) <= 2 and nxt.pitch % 12 in ce.chord.pcs:
                continue
            clashes.append((n, ce))
        if clashes:
            n0, ce0 = clashes[0]
            tips.append(Tip(
                "chord_clash", "warn" if len(clashes) > max(2, len(notes) * 0.2) else "tip",
                f"{len(clashes)} note{'s' if len(clashes) > 1 else ''} clash with the chords",
                f"In {_bars_text(project, [c[0] for c in clashes])}, a held or on-the-beat note isn't part of the chord underneath. "
                f"For example the {note_name(n0.pitch, flats)} in bar {_bar_of(project, n0.start)} against "
                f"{ce0.chord.name(flats)} ({' – '.join(ce0.chord.tone_names(flats))}). Two ways to fix it: "
                "move the note to a chord note (green rows in the grid), or click that chord in the "
                "chord lane and pick one that contains your note.",
                [c[0].id for c in clashes], "chord_tones", "Move notes onto chord notes"))
            penalty += min(24, 5 * len(clashes)) if len(clashes) > max(2, len(notes) * 0.2) else 3
        else:
            tips.append(Tip("chords_ok", "good", "Your notes and chords fit together ✓",
                            "The important notes land on notes from the chord underneath, which is why it sounds so full."))

    score = max(0, min(100, 100 - penalty))
    if len(notes) < 8:
        score = min(score, 60)
    stars = 5 if score >= 92 else 4 if score >= 78 else 3 if score >= 60 else 2 if score >= 40 else 1
    n_warn = sum(1 for t in tips if t.level == "warn")
    if n_warn == 0 and score >= 85:
        headline = "Wow – this follows the rules of a real song!"
    elif n_warn == 0:
        headline = "Sounding good! A couple of small ideas below."
    elif n_warn == 1:
        headline = "Nearly there – just one thing to fix."
    else:
        headline = f"Good start! {n_warn} things to fix, and each has a one-click fix."
    order = {"warn": 0, "tip": 1, "good": 2}
    tips.sort(key=lambda t: order[t.level])
    return Report(tips, score, stars, headline)


# ---------------------------------------------------------------------------
# one-click fixes
# ---------------------------------------------------------------------------
def apply_fix(project: Project, tip: Tip) -> int:
    """Apply the tip's fix. Returns the number of notes changed."""
    key = project.key
    notes = project.sorted_notes()
    by_id = {n.id: n for n in project.notes}
    targets = [by_id[i] for i in tip.note_ids if i in by_id]
    changed = 0

    def prev_of(n: Note) -> Note | None:
        i = notes.index(n)
        return notes[i - 1] if i > 0 else None

    f = tip.fix
    if f == "snap_scale":
        for n in targets:
            p = prev_of(n)
            new = key.nearest_in_scale(n.pitch, p.pitch if p else None)
            if new != n.pitch:
                n.pitch = new
                changed += 1
    elif f == "fix_leaps":
        for n in targets:
            p = prev_of(n)
            if not p:
                continue
            new = n.pitch
            while new - p.pitch > 9 and new - 12 >= 40:
                new -= 12
            while p.pitch - new > 9 and new + 12 <= 90:
                new += 12
            if new != n.pitch:
                n.pitch = new
                changed += 1
    elif f == "octave_in_range":
        for n in targets:
            new = n.pitch
            while new < LOW_OK + 3:
                new += 12
            while new > HIGH_OK - 3:
                new -= 12
            if new != n.pitch:
                n.pitch = new
                changed += 1
    elif f == "fit_range":
        pitches = sorted(n.pitch for n in notes)
        med = pitches[len(pitches) // 2]
        for n in notes:
            new = n.pitch
            while new - med > 9:
                new -= 12
            while med - new > 9:
                new += 12
            if new != n.pitch:
                n.pitch = new
                changed += 1
    elif f == "vary_repeats":
        groups: list[list[Note]] = []
        cur = [notes[0]]
        for n in notes[1:]:
            if n.pitch == cur[-1].pitch:
                cur.append(n)
            else:
                groups.append(cur)
                cur = [n]
        groups.append(cur)
        for g in groups:
            if len(g) >= 4:
                for i in range(2, len(g), 3):
                    g[i].pitch = key.scale_step(g[i].pitch, 1 if (i // 3) % 2 == 0 else -1)
                    changed += 1
    elif f == "end_on_home":
        last = notes[-1]
        best = min((p for p in range(last.pitch - 7, last.pitch + 8) if p % 12 == key.root),
                   key=lambda p: abs(p - last.pitch))
        if best != last.pitch:
            last.pitch = best
            changed += 1
    elif f == "lengthen_last":
        last = notes[-1]
        bpb = project.beats_per_bar
        bar_end = (int((last.start + 1e-6) // bpb) + 1) * bpb
        new_dur = min(bar_end, project.total_beats) - last.start
        if new_dur > last.dur + 1e-6:
            last.dur = max(new_dur, min(2.0, project.total_beats - last.start))
            changed += 1
    elif f == "trim_length":
        last = notes[-1]
        bars = int((last.end - 1e-6) // project.beats_per_bar) + 1
        bars = max(4, bars + (bars % 2))
        if bars < project.bars:
            project.bars = bars
            changed += 1
    elif f == "chord_tones":
        for n in targets:
            ce = project.chord_at(n.start + 1e-6)
            if not ce:
                continue
            cands = [p for p in range(n.pitch - 4, n.pitch + 5)
                     if p % 12 in ce.chord.pcs and key.in_scale(p)]
            if cands:
                new = min(cands, key=lambda p: abs(p - n.pitch))
                if new != n.pitch:
                    n.pitch = new
                    changed += 1
    return changed

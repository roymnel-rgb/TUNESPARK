"""Accuracy benchmark for the audio->MIDI engine, on songs whose notes we know exactly.

Songs are generated (random key/tempo/melody, real chord progressions) and rendered with TuneSpark's own
synthesizer in several "ensembles", then transcribed blind and scored with mir_eval's note metrics.
NOTE: synthetic audio is easier and different from real recordings; treat the numbers as a regression
guide, not a promise about your favourite record.
Usage: python tests/bench_transcribe.py [--quick] [--variants a,b]
"""
import os, sys, time, hashlib
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np, mir_eval
from tunespark import chords as C, synth
from tunespark.model import Project
from tunespark.transcribe import Options, transcribe_audio
from tunespark.transcribe.audio_io import SR
from scipy.signal import resample_poly

CACHE = "/tmp/bench_cache"; os.makedirs(CACHE, exist_ok=True)

ENSEMBLES = {   # name: (melody, chords, bass, drums, accomp, mute)
    "piano":   ("soft_piano", "soft_piano", None, None, "gentle_arp", ()),
    "guitar":  ("nylon_guitar", "steel_guitar", None, None, "pop_strum", ()),
    "strings": ("solo_violin", "string_ensemble", "cello", None, "held", ()),
    "band":    ("soft_lead", "classic_ep", "round_bass", "kit_pop", "pop_strum", ()),
    "flute":   ("flute", None, None, None, "held", ("chords", "bass", "drums")),
    "organ":   ("church_organ", "drawbar_organ", "upright_bass", "kit_soft", "held", ()),
    "pluck":   ("vibraphone", "harp", "pluck_bass", None, "gentle_arp", ()),
}

def make_song(seed: int, ens: str) -> tuple[Project, list]:
    rng = np.random.default_rng(seed)
    p = Project(); p.key_root = int(rng.integers(0, 12)); p.key_mode = str(rng.choice(["major", "minor"]))
    p.bpm = int(rng.integers(80, 150)); p.bars = 8
    mel, chd, bas, drm, acc, mute = ENSEMBLES[ens]
    p.tracks["melody"].instrument = mel
    p.tracks["chords"].instrument = chd or "soft_piano"
    p.tracks["bass"].instrument = bas or "round_bass"
    p.tracks["drums"].instrument = drm or "kit_pop"
    for tr in ("chords", "bass", "drums"):
        p.tracks[tr].mute = (chd is None and tr == "chords") or (bas is None and tr == "bass") or (drm is None and tr == "drums") or tr in mute
    p.accomp_style = acc
    k = p.key
    pitch = 67 if k.root < 6 else 60
    pitch = k.nearest_in_scale(pitch + k.root - (k.root if k.root < 6 else 0))
    t = 0.0
    while t < p.total_beats - 0.5:
        d = float(rng.choice([0.5, 1, 1, 1, 1.5, 2]))
        d = min(d, p.total_beats - t)
        if rng.random() < 0.08:
            t += d; continue
        step = int(rng.choice([-3, -2, -1, -1, 0, 1, 1, 2, 3]))
        pitch = int(np.clip(k.scale_step(pitch, step), 55, 86))
        p.add_note(t, d * 0.95, pitch, int(rng.integers(70, 110)))
        t += d
    p.chords = C.auto_chords(p)
    return p, mute

def render(seed, ens):
    key = os.path.join(CACHE, f"{ens}_{seed}.npz")
    p, _ = make_song(seed, ens)
    ev = C.generate_backing(p)
    gt = {}
    for tr in ("melody", "chords", "bass"):
        if p.tracks[tr].mute: continue
        for s, d, pit, v in ev[tr]:
            gt[(round(s, 3), int(pit))] = max(gt.get((round(s, 3), int(pit)), 0), d)
    spb = 60.0 / p.bpm
    ref = np.array([[s * spb, (s + d) * spb] for (s, pit), d in gt.items()])
    pit = np.array([pit for (s, pit) in gt])
    if os.path.exists(key):
        z = np.load(key); return z["a"], ref, pit, p.bpm
    a = synth.render_project(p)
    a = resample_poly(a.mean(axis=1), 1, 2).astype(np.float32)          # 44.1k -> 22.05k mono
    np.savez(key, a=a)
    return a, ref, pit, p.bpm

def score(est_notes, ref, ref_pit):
    ei = np.array([[n.start, n.end] for n in est_notes]) if est_notes else np.zeros((0, 2))
    ep = np.array([n.pitch for n in est_notes], dtype=float)
    rp = 440.0 * 2 ** ((ref_pit - 69) / 12.0); ef = 440.0 * 2 ** ((ep - 69) / 12.0)
    on = mir_eval.transcription.precision_recall_f1_overlap(ref, rp, ei, ef, onset_tolerance=0.05, offset_ratio=None)
    off = mir_eval.transcription.precision_recall_f1_overlap(ref, rp, ei, ef, onset_tolerance=0.05, offset_ratio=0.2, offset_min_tolerance=0.05)
    return on, off

VARIANTS = {
    "reference": dict(passes=(0,), sensitivity=0.5, ghost_removal=False, preset="auto", detect_tempo=False),
    "default":   dict(),
    "no_ghost":  dict(ghost_removal=False, detect_tempo=False),
    "sens_.35":  dict(sensitivity=0.35, detect_tempo=False),
    "sens_.65":  dict(sensitivity=0.65, detect_tempo=False),
    "1pass":     dict(passes=(0,), detect_tempo=False),
    "3pass":     dict(passes=(0, 47, 95), detect_tempo=False),
}

if __name__ == "__main__":
    quick = "--quick" in sys.argv
    names = [a.split("=")[1] for a in sys.argv if a.startswith("--variants=")]
    chosen = names[0].split(",") if names else ["reference", "default"]
    seeds = [1] if quick else [1, 2]
    rows = {v: {} for v in chosen}; tempo_err = []
    for ens in ENSEMBLES:
        for seed in seeds:
            a, ref, rp, bpm = render(seed, ens)
            for v in chosen:
                o = Options(**{**dict(detect_tempo=True), **VARIANTS[v]})
                if ens == "flute" and v == "default": o.preset = "voice"
                r = transcribe_audio(a, o)
                on, off = score(r.notes, ref, rp)
                rows[v].setdefault(ens, []).append((on, off))
                if v == "default" and r.tempo:
                    e = r.tempo.bpm / bpm
                    tempo_err.append((ens, bpm, r.tempo.bpm, r.tempo.confident))
    print(f"{'ensemble':9s}" + "".join(f" | {v:>10s} onset P / R / F1   +offset F1" for v in chosen))
    tot = {v: [] for v in chosen}
    for ens in ENSEMBLES:
        line = f"{ens:9s}"
        for v in chosen:
            L = rows[v][ens]; on = np.mean([x[0] for x in L], axis=0); off = np.mean([x[1][2] for x in L])
            tot[v].append((on, off)); line += f" | {on[0]:.2f} / {on[1]:.2f} / {on[2]:.3f}   {off:.3f}      "
        print(line)
    print(f"{'MEAN':9s}" + "".join(f" | {np.mean([t[0][0] for t in tot[v]]):.2f} / {np.mean([t[0][1] for t in tot[v]]):.2f} / {np.mean([t[0][2] for t in tot[v]]):.3f}   {np.mean([t[1] for t in tot[v]]):.3f}      " for v in chosen))
    if tempo_err:
        ok = sum(1 for _, b, e, _c in tempo_err if abs(e - b) / b < 0.02)
        ok2 = sum(1 for _, b, e, _c in tempo_err if min(abs(e / b - 1), abs(e / (2 * b) - 1), abs(2 * e / b - 1)) < 0.02)
        print(f"tempo within 2%: {ok}/{len(tempo_err)} (counting half/double: {ok2}/{len(tempo_err)})")
        print("  misses:", [(en, b, e) for en, b, e, _ in tempo_err if abs(e - b) / b >= 0.02])

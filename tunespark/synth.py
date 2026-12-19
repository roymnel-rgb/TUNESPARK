"""TuneSpark's own software synthesizer (numpy + scipy, no external sound fonts).

Pipeline per note: oscillators / FM / additive / plucked string -> filter with
envelope -> amplitude envelope.  Per track: chorus.  Master: shared reverb,
soft limiter, normalisation.
"""
from __future__ import annotations

from collections import OrderedDict

import numpy as np

try:
    from scipy.signal import fftconvolve, lfilter
except ImportError:  # no scipy wheel on this platform (e.g. Android) -- pure-numpy fallback
    from .dsp import fftconvolve, lfilter

from . import instruments as inst_lib
from .chords import generate_backing
from .model import Project

SR = 44100
TWO_PI = 2.0 * np.pi
MASTER_PEAK = 0.89


# ---------------------------------------------------------------------------
# oscillators
# ---------------------------------------------------------------------------
def _polyblep(t: np.ndarray, dt: np.ndarray) -> np.ndarray:
    out = np.zeros_like(t)
    m = t < dt
    if m.any():
        x = t[m] / dt[m]
        out[m] = x + x - x * x - 1.0
    m = t > 1.0 - dt
    if m.any():
        x = (t[m] - 1.0) / dt[m]
        out[m] = x * x + x + x + 1.0
    return out


def _osc(kind: str, phase: np.ndarray, dt: np.ndarray, pw: float = 0.5) -> np.ndarray:
    if kind == "sine":
        return np.sin(TWO_PI * phase)
    if kind == "saw":
        return 2.0 * phase - 1.0 - _polyblep(phase, dt)
    if kind in ("square", "pulse"):
        v = np.where(phase < pw, 1.0, -1.0)
        v += _polyblep(phase, dt)
        v -= _polyblep((phase - pw) % 1.0, dt)
        return v
    if kind == "tri":
        return 4.0 * np.abs(phase - 0.5) - 1.0
    return np.zeros_like(phase)


# ---------------------------------------------------------------------------
# envelopes & filters
# ---------------------------------------------------------------------------
def _adsr(n_gate: int, a: float, d: float, s: float, r: float) -> np.ndarray:
    idx = np.arange(n_gate, dtype=np.float64)
    na = max(1, int(a * SR))
    att = np.minimum(idx / na, 1.0)
    dec_t = np.maximum(idx - na, 0.0) / SR
    dec = s + (1.0 - s) * np.exp(-dec_t * (5.0 / max(d, 1e-3)))
    env = att * np.where(idx >= na, dec, 1.0)
    n_rel = max(int(r * SR * 1.1), 64)
    last = env[-1] if n_gate else 0.0
    tt = np.arange(n_rel) / SR
    rel = last * np.exp(-tt * (6.9 / max(r, 0.01)))
    rel[-48:] *= np.linspace(1, 0, 48)
    return np.concatenate([env, rel])


def _biquad(kind: str, f: float, q: float):
    f = float(np.clip(f, 25.0, SR * 0.45))
    w0 = TWO_PI * f / SR
    c, s = np.cos(w0), np.sin(w0)
    alpha = s / (2.0 * max(q, 0.1))
    if kind == "hp":
        b = [(1 + c) / 2, -(1 + c), (1 + c) / 2]
    elif kind == "bp":
        b = [alpha, 0.0, -alpha]
    else:
        b = [(1 - c) / 2, 1 - c, (1 - c) / 2]
    a = [1 + alpha, -2 * c, 1 - alpha]
    return np.array(b) / a[0], np.array([1.0, a[1] / a[0], a[2] / a[0]])


def _filter(x: np.ndarray, kind: str, cutoff, q: float, block: int = 128) -> np.ndarray:
    """Two-pole filters in series (24 dB/oct for lp/hp). `cutoff` is scalar or per-sample array."""
    stages = [(q), (0.707)] if kind in ("lp", "hp") else [q]
    if np.isscalar(cutoff):
        y = x
        for qq in stages:
            b, a = _biquad(kind, cutoff, qq)
            y = lfilter(b, a, y)
        return y
    y = x
    n = len(x)
    for qq in stages:
        out = np.empty(n)
        zi = np.zeros(2)
        for s in range(0, n, block):
            e = min(n, s + block)
            b, a = _biquad(kind, cutoff[min(n - 1, (s + e) // 2)], qq)
            out[s:e], zi = lfilter(b, a, y[s:e], zi=zi)
        y = out
    return y


# ---------------------------------------------------------------------------
# note rendering
# ---------------------------------------------------------------------------
_note_cache: "OrderedDict[tuple, np.ndarray]" = OrderedDict()
_cache_bytes = 0
_CACHE_LIMIT = 350 * 1024 * 1024
_gain_cache: dict[str, float] = {}


def _cache_put(key, arr):
    global _cache_bytes
    _note_cache[key] = arr
    _cache_bytes += arr.nbytes
    while _cache_bytes > _CACHE_LIMIT and _note_cache:
        _, old = _note_cache.popitem(last=False)
        _cache_bytes -= old.nbytes


def _raw_note(p: dict, pitch: int, dur: float, vel: int, bright: float, move: float) -> np.ndarray:
    rng = np.random.default_rng(pitch * 131 + 7)
    f0 = 440.0 * 2.0 ** ((pitch - 69) / 12.0)
    n_gate = max(int(dur * SR), int(0.02 * SR))
    aenv = p["aenv"]
    env = _adsr(n_gate, *aenv)
    n = len(env)
    t = np.arange(n) / SR
    vel_amp = (0.25 + 0.75 * (vel / 127.0)) ** 1.2
    bscale = 2.0 ** ((bright - 0.5) * 3.0)

    # --- pitch modulation (vibrato) ---
    vr, vd, vdelay = p["vib"]
    vd = vd * (move * 2.0)
    if vd > 0:
        fade = np.clip((t - vdelay) / 0.5, 0, 1)
        vib = 2.0 ** (vd * fade * np.sin(TWO_PI * vr * t) / 1200.0)
    else:
        vib = 1.0

    sig = np.zeros(n)

    if p.get("ks"):
        decay, kb = p["ks"]
        kb = float(np.clip(kb * (2.0 ** ((bright - 0.5) * 1.6)), 0.05, 1.0))
        N = max(2, int(round(SR / f0 - 0.5)))
        f_act = SR / (N + 0.5)           # the averaging filter adds half a sample of delay
        k = f0 / f_act                   # tiny stretch so every note is exactly in tune
        n_ks = int(n * k) + 8
        exc = rng.uniform(-1, 1, N + 2)
        if kb < 0.98:                    # brightness: low-pass the excitation noise burst
            a1 = 1.0 - kb * 0.95
            exc = lfilter([1 - a1], [1, -a1], exc)
            exc /= max(np.abs(exc).max(), 1e-6)
        g = 10.0 ** (-3.0 * N / (SR * max(decay, 0.05)))
        a = np.zeros(N + 2)
        a[0] = 1.0
        a[N] = -g * 0.5
        a[N + 1] = -g * 0.5
        x = np.zeros(n_ks)
        x[: min(len(exc), n_ks)] = exc[:n_ks]
        raw = lfilter([1.0], a, x)
        sig = np.interp(np.arange(n) * k, np.arange(n_ks), raw)
        sig *= 0.9 / max(np.abs(sig[: SR // 10]).max(), 1e-6)
    elif p.get("fm"):
        base_phase = np.cumsum(np.full(n, f0 / SR) * vib) if np.ndim(vib) else np.arange(n) * f0 / SR
        for mod_ratio, index, idecay, level, car in p["fm"]:
            idx = index * (0.4 + 0.9 * vel / 127.0) * (2.0 ** ((bright - 0.5) * 1.6)) * np.exp(-t / max(idecay, 1e-3))
            mod = np.sin(TWO_PI * base_phase * mod_ratio)
            sig += level * np.sin(TWO_PI * base_phase * car + idx * mod)
    elif p.get("add"):
        base_phase = np.cumsum(np.full(n, f0 / SR) * vib) if np.ndim(vib) else np.arange(n) * f0 / SR
        for h, amp in p["add"]:
            if f0 * h > SR * 0.42:
                continue
            tilt = float(h) ** ((bright - 0.5) * 1.4)
            sig += amp * tilt * np.sin(TWO_PI * base_phase * h)
        sig *= 0.5
    else:
        uni_n, spread = p["uni"]
        spread = spread * (0.4 + move * 1.2)
        for wave, octv, cents, level in p["osc"]:
            for v in range(uni_n):
                off = 0.0 if uni_n == 1 else (-spread + 2.0 * spread * v / (uni_n - 1))
                f = f0 * (2.0 ** (octv + (cents + off) / 1200.0))
                inc = (f / SR) * vib
                inc_arr = inc if np.ndim(inc) else np.full(n, inc)
                ph = (rng.random() + np.cumsum(inc_arr)) % 1.0
                sig += level * _osc(wave, ph, np.maximum(inc_arr, 1e-6), p["pw"]) / np.sqrt(uni_n)
        if p["sub"] > 0:
            ph = (np.cumsum(np.full(n, f0 / SR * 0.5))) % 1.0
            sig += p["sub"] * np.sin(TWO_PI * ph)
    if p["noise"] > 0:
        sig += p["noise"] * rng.uniform(-1, 1, n)

    # --- timbre shaping ---
    if p["fold"] > 0:
        k = 1.0 + p["fold"] * 4.0
        sig = np.sin(sig * k * 0.8)
    if p["drive"] > 0:
        sig = np.tanh(sig * (1.0 + p["drive"] * 4.0)) / np.tanh(1.0 + p["drive"] * 4.0) * 1.2

    # --- filter with envelope + LFO ---
    flt = p["filt"]
    if flt and not p.get("ks"):
        kind, cut, q, env_oct, kt = flt
        cut = cut * bscale * (2.0 ** ((pitch - 60) / 12.0 * kt))
        lr, ld = p["flfo"]
        ld = ld * (move * 2.0)
        if env_oct != 0 or ld != 0:
            fe = _adsr(n_gate, *p["fenv"])[:n]
            if len(fe) < n:
                fe = np.pad(fe, (0, n - len(fe)))
            curve = cut * 2.0 ** (env_oct * fe * (0.5 + 0.5 * vel / 127.0))
            if ld:
                curve = curve * 2.0 ** (ld * np.sin(TWO_PI * lr * t))
            sig = _filter(sig, kind, np.clip(curve, 30, SR * 0.45), q)
        else:
            sig = _filter(sig, kind, float(np.clip(cut, 30, SR * 0.45)), q)
    elif not flt and p.get("flfo", (0, 0))[1] > 0 and p["noise"] > 0:
        pass

    if p.get("formants"):
        acc = np.zeros(n)
        for fq, q, gn in p["formants"]:
            b, a = _biquad("bp", fq * (0.6 + 0.4 * bscale ** 0.5), q)
            acc += gn * lfilter(b, a, sig)
        sig = acc * 3.0 + sig * 0.15

    # --- tremolo, amp envelope, velocity ---
    tr, td = p["trem"]
    td = td * (move * 2.0)
    if td > 0:
        sig = sig * (1.0 - td * (0.5 + 0.5 * np.sin(TWO_PI * tr * t)))
    sig = sig * env * vel_amp
    return sig.astype(np.float32)


def _gain_for(inst_id: str) -> float:
    """Loudness-match every patch against a reference note."""
    if inst_id in _gain_cache:
        return _gain_cache[inst_id]
    p = inst_lib.get(inst_id)
    ref = _raw_note(p, 60, 1.2, 100, 0.5, 0.5)
    peak = float(np.abs(ref).max())
    g = 0.42 / peak if peak > 1e-6 else 1.0
    g *= p["gain"]
    _gain_cache[inst_id] = g
    return g


def render_note(inst_id: str, pitch: int, dur_s: float, vel: int, bright: float = 0.5, move: float = 0.5) -> np.ndarray:
    key = (inst_id, pitch, round(dur_s * 50) / 50, vel // 6, round(bright * 20), round(move * 20))
    hit = _note_cache.get(key)
    if hit is not None:
        _note_cache.move_to_end(key)
        return hit
    p = inst_lib.get(inst_id)
    arr = _raw_note(p, pitch, key[2], vel, bright, move) * _gain_for(inst_id)
    _cache_put(key, arr)
    return arr


# ---------------------------------------------------------------------------
# drums
# ---------------------------------------------------------------------------
def _hp_noise(n, fc, rng):
    x = rng.uniform(-1, 1, n)
    nyq = SR / 2
    try:
        from scipy.signal import butter
    except ImportError:
        from .dsp import butter
    b, a = butter(2, min(fc / nyq, 0.99), "high")
    return lfilter(b, a, x)


def _bp_noise(n, lo, hi, rng):
    try:
        from scipy.signal import butter
    except ImportError:
        from .dsp import butter
    b, a = butter(2, [lo / (SR / 2), min(hi / (SR / 2), 0.99)], "band")
    return lfilter(b, a, rng.uniform(-1, 1, n))


def render_drum(kit_id: str, name: str, vel: int) -> np.ndarray:
    key = ("drum", kit_id, name, vel // 8)
    hit = _note_cache.get(key)
    if hit is not None:
        return hit
    kit = inst_lib.get(kit_id).get("kit") or inst_lib.get("kit_pop")["kit"]
    rng = np.random.default_rng(abs(hash(name)) % 2**31)
    amp = (0.3 + 0.7 * vel / 127.0)
    if name == "kick":
        f1, f2, dec, click = kit["kick"]
        n = int(max(dec * 2.2, 0.25) * SR)
        t = np.arange(n) / SR
        f = f2 + (f1 - f2) * np.exp(-t / 0.035)
        y = np.sin(TWO_PI * np.cumsum(f) / SR) * np.exp(-t / dec)
        y += click * 0.5 * rng.uniform(-1, 1, n) * np.exp(-t / 0.004)
        y *= 1.0
    elif name == "snare":
        tone, nd, hp = kit["snare"]
        n = int(0.5 * SR)
        t = np.arange(n) / SR
        y = _hp_noise(n, hp, rng) * np.exp(-t / nd) * 0.9
        y += np.sin(TWO_PI * tone * t) * np.exp(-t / 0.07) * 0.55
    elif name in ("hat", "ohat"):
        hp, dc, do = kit["hat"]
        d = dc if name == "hat" else do
        n = int((d * 6 + 0.02) * SR)
        t = np.arange(n) / SR
        y = _hp_noise(n, hp, rng) * np.exp(-t / d) * 0.55
    elif name == "clap":
        n = int(0.35 * SR)
        t = np.arange(n) / SR
        base = _bp_noise(n, 900, 2800, rng)
        y = np.zeros(n)
        for off in (0.0, 0.011, 0.022):
            o = int(off * SR)
            y[o:] += base[: n - o] * np.exp(-t[: n - o] / 0.012) * 0.6
        y += base * np.exp(-np.maximum(t - 0.03, 0) / 0.09) * (t > 0.03) * 0.8
    elif name == "rim":
        n = int(0.08 * SR)
        t = np.arange(n) / SR
        y = np.sin(TWO_PI * 1750 * t) * np.exp(-t / 0.01) * 0.6 + rng.uniform(-1, 1, n) * np.exp(-t / 0.004) * 0.4
    elif name == "tom":
        n = int(0.5 * SR)
        t = np.arange(n) / SR
        f = 90 + 70 * np.exp(-t / 0.05)
        y = np.sin(TWO_PI * np.cumsum(f) / SR) * np.exp(-t / 0.2)
    elif name == "crash":
        n = int(2.2 * SR)
        t = np.arange(n) / SR
        y = _hp_noise(n, 4500, rng) * np.exp(-t / 0.7) * 0.5
    elif name == "ride":
        n = int(1.0 * SR)
        t = np.arange(n) / SR
        y = _hp_noise(n, 6000, rng) * np.exp(-t / 0.25) * 0.35 + np.sin(TWO_PI * 3300 * t) * np.exp(-t / 0.2) * 0.1
    else:
        y = np.zeros(int(0.05 * SR))
    peak = np.abs(y).max()
    y = (y / peak * 0.8 * amp).astype(np.float32) if peak > 0 else y.astype(np.float32)
    _cache_put(key, y)
    return y


# ---------------------------------------------------------------------------
# effects
# ---------------------------------------------------------------------------
def _chorus(x: np.ndarray, mix: float) -> tuple[np.ndarray, np.ndarray]:
    if mix <= 0.01:
        return x, x
    n = len(x)
    idx = np.arange(n, dtype=np.float64)
    outs = []
    for k, phase in enumerate((0.0, np.pi)):
        d = (14.0 + 4.0 * np.sin(TWO_PI * 0.33 * idx / SR + phase) + 1.2 * np.sin(TWO_PI * 0.91 * idx / SR + phase * 0.5)) * SR / 1000.0
        pos = np.clip(idx - d, 0, n - 1)
        i0 = pos.astype(np.int64)
        i1 = np.minimum(i0 + 1, n - 1)
        fr = (pos - i0).astype(np.float32)
        y = x[i0] * (1 - fr) + x[i1] * fr
        outs.append(x * (1.0 - mix * 0.45) + y * (mix * 0.7))
    return outs[0], outs[1]


_ir_cache: dict[float, np.ndarray] = {}


def _reverb_ir(seconds: float = 2.4) -> np.ndarray:
    if seconds in _ir_cache:
        return _ir_cache[seconds]
    rng = np.random.default_rng(1234)
    n = int(seconds * SR)
    t = np.arange(n) / SR
    ir = np.zeros((2, n), dtype=np.float32)
    for ch in range(2):
        noise = rng.standard_normal(n)
        # darker as it decays: crossfade between bright and dark noise
        dark = lfilter([0.08], [1, -0.92], noise)
        mix = np.clip(t / seconds * 1.6, 0, 1)
        sig = noise * (1 - mix) * 0.35 + dark * mix * 1.8
        env = np.exp(-t * 6.9 / seconds)
        env[: int(0.012 * SR)] *= np.linspace(0, 1, int(0.012 * SR))
        ir[ch] = (sig * env).astype(np.float32)
    ir /= np.sqrt((ir ** 2).sum(axis=1, keepdims=True).mean())
    _ir_cache[seconds] = ir
    return ir


# ---------------------------------------------------------------------------
# song rendering
# ---------------------------------------------------------------------------
TRACK_LEVEL = {"melody": 1.0, "chords": 0.62, "bass": 0.9, "drums": 0.8}
TRACK_PAN = {"melody": 0.0, "chords": 0.0, "bass": 0.0, "drums": 0.0}


def _place(buf: np.ndarray, note: np.ndarray, start: int, gain: float):
    if start >= len(buf):
        return
    end = min(len(buf), start + len(note))
    buf[start:end] += note[: end - start] * gain


def render_project(project: Project, progress=None, cancel=None) -> np.ndarray:
    """Return stereo float32 audio (n, 2) at 44.1 kHz."""
    backing = generate_backing(project)
    spb = 60.0 / project.bpm
    total_s = project.total_beats * spb
    n_total = int((total_s + 3.2) * SR)
    stereo: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    sends = np.zeros((2, n_total), dtype=np.float32)
    work = sum(len(v) for v in backing.values()) or 1
    done = 0
    order = ["drums", "bass", "chords", "melody"]
    for tr in order:
        ts = project.tracks[tr]
        buf = np.zeros(n_total, dtype=np.float32)
        if not ts.mute:
            ins = inst_lib.get(ts.instrument)
            for ev in backing[tr]:
                if cancel and cancel():
                    return np.zeros((1, 2), dtype=np.float32)
                if tr == "drums":
                    start, name, vel = ev
                    hit = render_drum(ts.instrument, name, vel)
                    _place(buf, hit, int(start * spb * SR), 1.0)
                else:
                    start, dur, pitch, vel = ev
                    note = render_note(ts.instrument, int(pitch), max(dur * spb, 0.05), int(vel), ts.brightness, ts.movement)
                    _place(buf, note, int(start * spb * SR), 1.0)
                done += 1
                if progress and done % 12 == 0:
                    progress(done / work)
        ins = inst_lib.get(ts.instrument)
        level = ts.volume * TRACK_LEVEL[tr] * 1.1
        chorus_mix = float(np.clip(ins["chorus"] + (ts.movement - 0.5) * 0.6, 0.0, 0.85)) if tr != "drums" else 0.0
        l, r = _chorus(buf, chorus_mix)
        l, r = l * level, r * level
        stereo[tr] = (l, r)
        space = ins["space"] if ts.space is None else ts.space
        sends[0] += buf * level * space * 0.9
        sends[1] += buf * level * space * 0.9
    out = np.zeros((2, n_total), dtype=np.float32)
    for tr, (l, r) in stereo.items():
        out[0] += l
        out[1] += r
    if np.abs(sends).max() > 1e-5:
        ir = _reverb_ir()
        wl = fftconvolve(sends[0], ir[0], mode="full")[:n_total]
        wr = fftconvolve(sends[1], ir[1], mode="full")[:n_total]
        out[0] += wl.astype(np.float32) * 0.55
        out[1] += wr.astype(np.float32) * 0.55
    if progress:
        progress(1.0)
    return _master(out.T)


def _master(x: np.ndarray) -> np.ndarray:
    peak = float(np.abs(x).max())
    if peak < 1e-6:
        return x.astype(np.float32)
    x = x / peak * 1.35          # push into the soft limiter a little for loudness
    x = np.tanh(x) / np.tanh(1.35)
    x = x / max(float(np.abs(x).max()), 1e-6) * MASTER_PEAK
    # trim trailing silence but keep a natural reverb tail
    env = np.abs(x).max(axis=1)
    nz = np.nonzero(env > 0.002)[0]
    end = min(len(x), (nz[-1] + int(0.25 * SR)) if len(nz) else len(x))
    fade = min(int(0.2 * SR), end)
    x = x[:end].copy()
    x[-fade:] *= np.linspace(1, 0, fade)[:, None]
    return x.astype(np.float32)


def preview_note(project: Project, track: str, pitch: int, dur_s: float = 0.55, vel: int = 96) -> np.ndarray:
    """A short stereo sample so people hear what they click."""
    ts = project.tracks[track]
    mono = render_note(ts.instrument, pitch, dur_s, vel, ts.brightness, ts.movement) * ts.volume
    ins = inst_lib.get(ts.instrument)
    l, r = _chorus(mono.copy(), float(np.clip(ins["chorus"] + (ts.movement - 0.5) * 0.6, 0, 0.85)))
    out = np.stack([l, r], axis=1)
    pk = np.abs(out).max()
    if pk > 0.85:
        out *= 0.85 / pk
    return out.astype(np.float32)


def preview_instrument(inst_id: str, brightness: float = 0.5, movement: float = 0.5, space: float | None = None) -> np.ndarray:
    """A tiny phrase (or beat) to audition an instrument."""
    ins = inst_lib.get(inst_id)
    n = int(2.6 * SR)
    buf = np.zeros(n, dtype=np.float32)
    if ins["cat"] == "Drums":
        pat = [(0.0, "kick", 110), (0.5, "hat", 70), (1.0, "snare", 105), (1.5, "hat", 70),
               (2.0, "kick", 110), (2.25, "kick", 90), (2.5, "snare", 105), (2.75, "hat", 70)]
        for st, nm, v in pat:
            _place(buf, render_drum(inst_id, nm, v), int(st * 0.5 * SR * 1.0), 1.0)
        out = np.stack([buf, buf], axis=1) * 0.9
        return out
    base = 60 if ins["cat"] != "Bass" else 36
    phrase = [(0.0, 0.4, 0), (0.45, 0.4, 4), (0.9, 0.4, 7), (1.35, 1.0, 12)]
    if ins["cat"] in ("Pad", "Sound Effects", "Strings", "Organ"):
        phrase = [(0.0, 1.7, 0), (0.0, 1.7, 4), (0.0, 1.7, 7)]
    for st, du, iv in phrase:
        note = render_note(inst_id, base + iv, du, 96, brightness, movement)
        _place(buf, note, int(st * SR), 1.0)
    l, r = _chorus(buf, float(np.clip(ins["chorus"] + (movement - 0.5) * 0.6, 0, 0.85)))
    out = np.stack([l, r], axis=1)
    # a little room
    ir = _reverb_ir(1.6)
    wet = np.stack([fftconvolve(buf, ir[0])[:n], fftconvolve(buf, ir[1])[:n]], axis=1) * (ins["space"] if space is None else space) * 0.5
    out = out + wet.astype(np.float32)
    pk = np.abs(out).max()
    if pk > 0:
        out *= 0.8 / pk
    return out.astype(np.float32)

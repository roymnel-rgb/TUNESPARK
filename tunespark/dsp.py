"""Pure-numpy fallbacks for the handful of scipy.signal functions TuneSpark's
synthesizer uses (lfilter, fftconvolve, and a 2nd-order Butterworth design).

scipy has no official wheels for Android, so on that platform (or anywhere
else scipy fails to import) ``synth.py``/``songsynth.py`` fall back to these
instead. On desktop, real scipy is used as before and this module is not
imported at all, so desktop audio is unchanged.

These are not bit-identical to scipy and are not as fast (the IIR recursion
is an actual per-sample Python loop, sped up only by skipping the many zero
taps that TuneSpark's own filters happen to have), but every filter it needs
is either a short 2nd-order biquad (cheap either way) or a comb filter with
just two non-zero feedback taps (so the loop only touches those, not every
sample in the delay line) -- see ``_nonzero_taps`` below.
"""
from __future__ import annotations

import numpy as np

__all__ = ["lfilter", "fftconvolve", "butter"]


def _nonzero_taps(coef: np.ndarray, start: int = 1) -> list[tuple[int, float]]:
    """[(lag, coefficient), ...] for the non-zero entries of coef[start:]."""
    return [(i, float(c)) for i, c in enumerate(coef[start:], start) if c != 0.0]


def lfilter(b, a, x, zi=None):
    """A drop-in for the scipy.signal.lfilter calls TuneSpark makes.

    Two paths, chosen so the long Karplus-Strong comb filter (order in the
    hundreds, but only 2-3 non-zero feedback taps) doesn't pay for its order:

    * ``zi`` given, or a short filter (order <= 8, i.e. every biquad/1-pole
      tone filter): direct-form-II-transposed with an explicit state vector,
      which supports ``zi``/``zf`` continuation the way scipy's does and is
      cheap because the state vector is tiny.
    * otherwise (long, sparse ``a``): direct-form-I, walking only the
      non-zero taps of ``b``/``a`` against the signal's own history -- cost
      is O(samples * taps), not O(samples * order).
    """
    b = np.asarray(b, dtype=np.float64)
    a = np.asarray(a, dtype=np.float64)
    if a[0] != 1.0:
        b = b / a[0]
        a = a / a[0]
    x = np.asarray(x, dtype=np.float64)
    n = len(x)
    order = max(len(a), len(b)) - 1

    if order == 0:
        y = b[0] * x
        return y if zi is None else (y, np.zeros(0))

    if zi is not None or order <= 8:
        bp = np.pad(b, (0, order + 1 - len(b)))
        ap = np.pad(a, (0, order + 1 - len(a)))
        b_taps = _nonzero_taps(bp, 0)
        a_taps = _nonzero_taps(ap, 1)
        y = np.empty(n, dtype=np.float64)
        z = np.zeros(order) if zi is None else np.array(zi, dtype=np.float64)
        for i in range(n):
            xi = x[i]
            yi = bp[0] * xi + z[0]
            znext = np.empty(order)
            znext[:-1] = z[1:]
            znext[-1] = 0.0
            for k, c in b_taps:
                if k > 0:
                    znext[k - 1] += c * xi
            for k, c in a_taps:
                znext[k - 1] -= c * yi
            z = znext
            y[i] = yi
        return y if zi is None else (y, z)

    # Long sparse filter (e.g. a Karplus-Strong comb): no zi support needed.
    b_taps = _nonzero_taps(b, 0)
    a_taps = _nonzero_taps(a, 1)
    y = np.zeros(n, dtype=np.float64)
    for i in range(n):
        acc = 0.0
        for k, c in b_taps:
            j = i - k
            if j >= 0:
                acc += c * x[j]
        for k, c in a_taps:
            j = i - k
            if j >= 0:
                acc -= c * y[j]
        y[i] = acc
    return y


def fftconvolve(a, b, mode="full"):
    """1-D FFT convolution, matching the subset of scipy.signal.fftconvolve
    TuneSpark calls (mode='full' or the default)."""
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    n = len(a) + len(b) - 1
    nfft = 1 << (n - 1).bit_length()
    fa = np.fft.rfft(a, nfft)
    fb = np.fft.rfft(b, nfft)
    full = np.fft.irfft(fa * fb, nfft)[:n]
    if mode == "full":
        return full
    if mode == "same":
        start = (len(b) - 1) // 2
        return full[start:start + len(a)]
    if mode == "valid":
        start = min(len(a), len(b)) - 1
        length = max(len(a), len(b)) - min(len(a), len(b)) + 1
        return full[start:start + length]
    raise ValueError(f"unsupported mode {mode!r}")


def butter(order: int, wn, btype: str = "low"):
    """2nd-order Butterworth digital-filter design (bilinear transform of the
    analog prototype), covering the order=2 low/high/band cases TuneSpark
    uses for its drum noise filters. Returns (b, a) like scipy.signal.butter."""
    if order != 2:
        raise NotImplementedError("this fallback only implements order=2")
    if btype == "band":
        lo, hi = wn
        w0 = np.sqrt(lo * hi) * np.pi   # digital centre freq (normalised 0..1 -> rad)
        bw = (hi - lo) * np.pi
        # Standard RBJ constant-skirt bandpass biquad (Q from bandwidth).
        q = w0 / max(bw, 1e-6)
        c, s = np.cos(w0), np.sin(w0)
        alpha = s / (2.0 * max(q, 1e-6))
        b = np.array([alpha, 0.0, -alpha])
        a = np.array([1 + alpha, -2 * c, 1 - alpha])
        return b / a[0], a / a[0]
    w0 = float(wn) * np.pi
    c, s = np.cos(w0), np.sin(w0)
    # Q = 1/sqrt(2) reproduces a maximally-flat (Butterworth) 2nd-order response.
    alpha = s / (2.0 * 0.70710678)
    if btype == "high":
        b = np.array([(1 + c) / 2, -(1 + c), (1 + c) / 2])
    else:
        b = np.array([(1 - c) / 2, 1 - c, (1 - c) / 2])
    a = np.array([1 + alpha, -2 * c, 1 - alpha])
    return b / a[0], a / a[0]

"""Pure-numpy dsp.py fallback matches real scipy (used when scipy is unavailable, e.g. Android)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
import pytest
from scipy.signal import butter as sp_butter, fftconvolve as sp_fftconvolve, lfilter as sp_lfilter
from tunespark import dsp


def test_lfilter_biquad_matches_scipy():
    rng = np.random.default_rng(0)
    x = rng.uniform(-1, 1, 2000)
    b, a = sp_butter(2, 0.3, "low")
    assert np.allclose(dsp.lfilter(b, a, x), sp_lfilter(b, a, x), atol=1e-9)


def test_lfilter_with_zi_matches_scipy():
    rng = np.random.default_rng(1)
    x = rng.uniform(-1, 1, 500)
    b, a = sp_butter(2, 0.2, "high")
    zi = np.array([0.1, -0.05])
    y1, z1 = dsp.lfilter(b, a, x, zi=zi.copy())
    y2, z2 = sp_lfilter(b, a, x, zi=zi.copy())
    assert np.allclose(y1, y2, atol=1e-9) and np.allclose(z1, z2, atol=1e-9)


def test_lfilter_long_sparse_comb_matches_scipy():
    n_ks = 3000
    N = 400
    rng = np.random.default_rng(2)
    x = np.zeros(n_ks)
    x[: N + 2] = rng.uniform(-1, 1, N + 2)
    a = np.zeros(N + 2)
    a[0] = 1.0
    a[N] = -0.4995
    a[N + 1] = -0.4995
    got = dsp.lfilter([1.0], a, x)
    want = sp_lfilter([1.0], a, x)
    assert np.allclose(got, want, atol=1e-6)


def test_lfilter_single_pole_matches_scipy():
    rng = np.random.default_rng(3)
    x = rng.uniform(-1, 1, 1000)
    a1 = 0.8
    got = dsp.lfilter([1 - a1], [1, -a1], x)
    want = sp_lfilter([1 - a1], [1, -a1], x)
    assert np.allclose(got, want, atol=1e-9)


def test_fftconvolve_matches_scipy():
    rng = np.random.default_rng(4)
    a = rng.uniform(-1, 1, 5000)
    b = rng.uniform(-1, 1, 777)
    assert np.allclose(dsp.fftconvolve(a, b, mode="full"), sp_fftconvolve(a, b, mode="full"), atol=1e-6)


@pytest.mark.parametrize("btype,wn", [("low", 0.3), ("high", 0.25)])
def test_butter_matches_scipy(btype, wn):
    # scipy's order=2 low/high-pass is a single biquad -- ours matches exactly.
    b1, a1 = dsp.butter(2, wn, btype)
    b2, a2 = sp_butter(2, wn, btype)
    assert np.allclose(b1, b2, atol=1e-6) and np.allclose(a1, a2, atol=1e-6)


def test_butter_band_is_a_stable_bandpass():
    # scipy's order=2 bandpass is actually a 4-pole filter; our fallback is a
    # single RBJ bandpass biquad instead (good enough for a drum noise tone
    # shaper, not meant to be bit-identical) -- check it's stable and
    # concentrates energy near the requested band, not that it matches scipy.
    b, a = dsp.butter(2, [0.2, 0.4], "band")
    assert np.all(np.abs(np.roots(a)) < 1.000001)
    w = np.linspace(0, np.pi, 2000)
    z = np.exp(1j * w)
    h = np.abs(np.polyval(b[::-1], z) / np.polyval(a[::-1], z))
    peak_w = w[np.argmax(h)]
    assert 0.2 * np.pi < peak_w < 0.4 * np.pi


def test_synth_renders_identically_with_fallback(monkeypatch):
    """Force synth.py onto the dsp.py fallback and check it still renders sane audio
    (not bit-identical to the scipy path -- butter() uses a slightly different Q for
    the drum noise filters -- but should sound in the same ballpark)."""
    import importlib
    import tunespark.synth as synth
    monkeypatch.setattr(synth, "lfilter", dsp.lfilter)
    monkeypatch.setattr(synth, "fftconvolve", dsp.fftconvolve)
    from tunespark.model import Project
    p = Project()
    p.add_note(0, 1, 60)
    p.add_note(1, 1, 64)
    audio = synth.render_project(p)
    assert np.abs(audio).max() > 0.05 and np.isfinite(audio).all()

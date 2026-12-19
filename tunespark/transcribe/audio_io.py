"""Read any audio file (mp3, m4a, flac, ogg, wav, even video) as mono float32."""
from __future__ import annotations

import shutil
import subprocess
import wave
from math import gcd

import numpy as np

SR = 22050


class AudioLoadError(Exception):
    """A problem a person can fix (missing ffmpeg, unreadable file)."""


def load_audio(path: str, sr: int = SR, max_seconds: float | None = None) -> np.ndarray:
    ff = shutil.which("ffmpeg")
    if ff:
        cmd = [ff, "-v", "error", "-nostdin", "-i", str(path)]
        if max_seconds:
            cmd += ["-t", str(max_seconds)]
        cmd += ["-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode != 0 or not r.stdout:
            msg = r.stderr.decode(errors="replace").strip().splitlines()
            raise AudioLoadError("I couldn't read that audio file" + (f" ({msg[-1]})." if msg else "."))
        return np.frombuffer(r.stdout, dtype=np.float32).copy()
    try:                                        # no ffmpeg: plain WAV still works
        with wave.open(str(path), "rb") as w:
            ch, sw, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            raw = w.readframes(n)
        if sw == 2:
            x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        elif sw == 4:
            x = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
        elif sw == 1:
            x = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
        else:
            raise ValueError("unsupported WAV format")
        x = x.reshape(-1, ch).mean(axis=1)
        if rate != sr:
            from scipy.signal import resample_poly
            g = gcd(int(rate), sr)
            x = resample_poly(x, sr // g, int(rate) // g).astype(np.float32)
        return x
    except Exception as ex:
        raise AudioLoadError("To open MP3, M4A, FLAC or OGG files, install ffmpeg "
                             "(sudo apt install ffmpeg). WAV files work without it.") from ex

"""WAV and MP3 export.

MP3 uses the bundled LAME encoder from the `lameenc` package (pip install lameenc).
If that is missing we fall back to `ffmpeg`, and failing that raise a friendly error.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

SR = 44100


class ExportError(RuntimeError):
    pass


def to_int16(audio: np.ndarray) -> np.ndarray:
    return (np.clip(audio, -1.0, 1.0) * 32767.0).astype("<i2")


def write_wav(audio: np.ndarray, path: str | Path) -> None:
    pcm = to_int16(audio)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def write_mp3(audio: np.ndarray, path: str | Path, bitrate: int = 192, title: str = "") -> str:
    """Write an MP3. Returns the name of the encoder that was used."""
    pcm = to_int16(audio)
    try:
        import lameenc  # type: ignore

        enc = lameenc.Encoder()
        enc.set_bit_rate(bitrate)
        enc.set_in_sample_rate(SR)
        enc.set_channels(2)
        enc.set_quality(2)
        data = enc.encode(pcm.tobytes()) + enc.flush()
        Path(path).write_bytes(bytes(data))
        return "LAME"
    except ImportError:
        pass
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        with tempfile.TemporaryDirectory() as td:
            wav = Path(td) / "song.wav"
            write_wav(audio, wav)
            cmd = [ffmpeg, "-y", "-loglevel", "error", "-i", str(wav), "-codec:a", "libmp3lame",
                   "-b:a", f"{bitrate}k"]
            if title:
                cmd += ["-metadata", f"title={title}", "-metadata", "artist=Me, with TuneSpark"]
            cmd.append(str(path))
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode != 0:
                raise ExportError(f"ffmpeg could not make the MP3:\n{r.stderr.strip()}")
        return "ffmpeg"
    raise ExportError(
        "To save MP3s TuneSpark needs an MP3 encoder.\n\n"
        "Fix it with one command:\n    pip install lameenc\n"
        "(or install ffmpeg: sudo apt install ffmpeg)\n\n"
        "In the meantime you can save a WAV file, which works everywhere.")

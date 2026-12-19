"""Audio playback + background rendering.

Playback uses Qt Multimedia (PulseAudio / PipeWire on Linux). If that is not
usable we fall back to a command-line player (paplay, pw-play, aplay or ffplay).
"""
from __future__ import annotations

import shutil
import tempfile
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject, QProcess, QThread, QTimer, Signal

from . import synth
from .audio_export import SR, to_int16, write_wav
from .model import Project

try:
    from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices
    HAVE_QTAUDIO = True
except Exception:       # pragma: no cover
    HAVE_QTAUDIO = False


class RenderThread(QThread):
    progress = Signal(float)
    done = Signal(object)

    def __init__(self, project: Project, parent=None):
        super().__init__(parent)
        self.project = project.clone()
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            audio = synth.render_project(self.project, progress=self.progress.emit, cancel=lambda: self._cancel)
        except Exception as ex:   # surface errors instead of dying silently
            import traceback
            traceback.print_exc()
            audio = None
        self.done.emit(None if self._cancel else audio)


def _format():
    f = QAudioFormat()
    f.setSampleRate(SR)
    f.setChannelCount(2)
    f.setSampleFormat(QAudioFormat.Int16)
    return f


class AudioEngine(QObject):
    """Plays a rendered song, reports the playhead, and fires one-shot previews."""
    positionChanged = Signal(float)     # seconds
    finished = Signal()
    problem = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sink = None
        self._buf = None
        self._bytes = None
        self._proc: QProcess | None = None
        self._procs: list[QProcess] = []
        self._tmpdir: Path | None = None
        self._counter = 0
        self._start_sec = 0.0
        self._duration = 0.0
        self._t0 = 0.0
        self.playing = False
        self.loop = False
        self._previews: list = []
        self._use_qt = HAVE_QTAUDIO and len(QMediaDevices.audioOutputs()) > 0 if HAVE_QTAUDIO else False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

    # ------------------------------------------------------------ song
    def play(self, audio: np.ndarray, start_sec: float = 0.0):
        self.stop(emit=False)
        start_sec = max(0.0, min(start_sec, len(audio) / SR - 0.05))
        self._duration = len(audio) / SR
        self._start_sec = start_sec
        pcm = to_int16(audio[int(start_sec * SR):])
        self._audio_ref = audio
        if self._use_qt:
            try:
                self._bytes = QByteArray(pcm.tobytes())
                self._buf = QBuffer(self._bytes)
                self._buf.open(QIODevice.ReadOnly)
                self._sink = QAudioSink(QMediaDevices.defaultAudioOutput(), _format())
                self._sink.setVolume(1.0)
                self._sink.start(self._buf)
            except Exception as ex:
                self.problem.emit(f"Qt audio failed ({ex}); trying a command-line player.")
                self._use_qt = False
                self._sink = None
        if not self._use_qt:
            if not self._external_play(audio, start_sec):
                self.problem.emit("I couldn't find a way to play sound. Install PulseAudio/PipeWire "
                                  "(paplay) or ALSA (aplay), or just export to MP3 and listen elsewhere.")
                return
        self._t0 = time.monotonic()
        self.playing = True
        self.timer.start(16)

    def _external_player(self):
        for exe, args in (("pw-play", []), ("paplay", []), ("aplay", ["-q"]),
                          ("ffplay", ["-nodisp", "-autoexit", "-loglevel", "quiet"])):
            path = shutil.which(exe)
            if path:
                return path, args
        return None

    def _spawn(self, audio, start_sec) -> QProcess | None:
        """Play through a command-line player. The temp file is removed when the player exits."""
        found = self._external_player()
        if not found:
            return None
        path, args = found
        if self._tmpdir is None:
            self._tmpdir = Path(tempfile.mkdtemp(prefix="tunespark_"))
        self._counter += 1
        wav = self._tmpdir / f"play{self._counter}.wav"
        write_wav(audio[int(start_sec * SR):], wav)
        proc = QProcess(self)

        def cleanup(*_):
            try:
                wav.unlink()
            except OSError:
                pass
            if proc in self._procs:
                self._procs.remove(proc)
            try:
                proc.deleteLater()
            except RuntimeError:        # already gone during shutdown
                pass

        proc.finished.connect(cleanup)
        proc.errorOccurred.connect(cleanup)
        proc.start(path, args + [str(wav)])
        self._procs.append(proc)
        return proc

    def _external_play(self, audio, start_sec) -> bool:
        self._proc = self._spawn(audio, start_sec)
        return self._proc is not None

    def stop(self, emit: bool = True):
        was = self.playing
        self.playing = False
        self.timer.stop()
        if self._sink is not None:
            try:
                self._sink.stop()
            except Exception:
                pass
            self._sink = None
        if self._buf is not None:
            self._buf.close()
            self._buf = None
        if self._proc is not None:
            try:
                self._proc.kill()
            except RuntimeError:
                pass
            self._proc = None
        if emit and was:
            self.finished.emit()

    def shutdown(self):
        """Stop everything and let go of helper processes (call when the app closes)."""
        self.stop(emit=False)
        for pr in list(self._procs):
            try:
                pr.finished.disconnect()
                pr.errorOccurred.disconnect()
                pr.kill()
                pr.waitForFinished(500)
            except (RuntimeError, TypeError):
                pass
        self._procs.clear()
        if self._tmpdir is not None:
            shutil.rmtree(self._tmpdir, ignore_errors=True)

    @property
    def t0(self) -> float:
        """time.monotonic() when the current song started playing (for syncing a recording)."""
        return self._t0

    def position(self) -> float:
        elapsed = time.monotonic() - self._t0
        if self._sink is not None:
            us = self._sink.processedUSecs()
            if us > 0 and elapsed > 0.25:
                return self._start_sec + us / 1e6
        return self._start_sec + elapsed

    def _tick(self):
        if not self.playing:
            return
        pos = self.position()
        if pos >= self._duration - 0.02:
            if self.loop:
                self.play(self._audio_ref, 0.0)
                return
            self.stop()
            return
        self.positionChanged.emit(pos)

    # --------------------------------------------------------- previews
    def preview(self, audio: np.ndarray):
        """Fire-and-forget short sound (notes you click, instrument auditions)."""
        if not self._use_qt:
            if not self.playing and len(self._procs) < 4:
                self._spawn(audio, 0.0)
            return
        try:
            data = QByteArray(to_int16(audio).tobytes())
            buf = QBuffer(data)
            buf.open(QIODevice.ReadOnly)
            sink = QAudioSink(QMediaDevices.defaultAudioOutput(), _format())
            sink.start(buf)
            self._previews.append((sink, buf, data, time.monotonic() + len(audio) / SR + 0.3))
        except Exception:
            return
        now = time.monotonic()
        keep = []
        for s, b, d, end in self._previews:
            if now > end:
                s.stop()
                b.close()
            else:
                keep.append((s, b, d, end))
        self._previews = keep[-12:]

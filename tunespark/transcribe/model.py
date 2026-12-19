"""Neural network front end: audio in, note/onset posteriorgrams out.

Windowing is done here (not copied from the reference implementation) so that frame f is *exactly*
sample f*256 of the input, with no accumulating drift over long songs. Several passes with the window
boundaries shifted are averaged, which removes seams and steadies the predictions.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

SR = 22050
HOP = 256
WIN = 43844                     # samples the network eats at once (172 frames)
WIN_FRAMES = 172
OVERLAP_FRAMES = 30
KEEP = WIN_FRAMES - OVERLAP_FRAMES          # 142 frames are kept from each window
SIDE = OVERLAP_FRAMES // 2                  # 15 frames trimmed from each side
HOP_SAMPLES = KEEP * HOP
FPS = SR / HOP

MODEL_PATH = Path(__file__).resolve().parent.parent / "assets" / "models" / "basic_pitch.onnx"


class Cancelled(Exception):
    pass


class PitchNet:
    _session = None

    def __init__(self, threads: int = 0):
        import onnxruntime as ort
        if PitchNet._session is None:
            so = ort.SessionOptions()
            so.log_severity_level = 3
            if threads:
                so.intra_op_num_threads = threads
            PitchNet._session = ort.InferenceSession(str(MODEL_PATH), sess_options=so,
                                                     providers=["CPUExecutionProvider"])
        self.sess = PitchNet._session

    def _run(self, windows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        note, onset = self.sess.run(["StatefulPartitionedCall:1", "StatefulPartitionedCall:2"],
                                    {"serving_default_input_2:0": windows[:, :, None]})
        return note, onset

    def pass_once(self, audio: np.ndarray, shift: int, batch: int, cancel, tick):
        n_frames = int(np.ceil(len(audio) / HOP)) + 1
        pad_front = SIDE * HOP + shift * HOP
        need = n_frames + shift
        n_win = int(np.ceil(need / KEEP))
        total = (n_win - 1) * HOP_SAMPLES + WIN
        a = np.zeros(max(total, pad_front + len(audio)), dtype=np.float32)
        a[pad_front:pad_front + len(audio)] = audio
        notes, onsets = [], []
        for b0 in range(0, n_win, batch):
            if cancel and cancel():
                raise Cancelled()
            idx = range(b0, min(n_win, b0 + batch))
            w = np.stack([a[i * HOP_SAMPLES: i * HOP_SAMPLES + WIN] for i in idx])
            n, o = self._run(w)
            notes.append(n[:, SIDE:SIDE + KEEP, :].reshape(-1, 88))
            onsets.append(o[:, SIDE:SIDE + KEEP, :].reshape(-1, 88))
            tick(len(idx))
        N = np.concatenate(notes)[shift:shift + n_frames]
        O = np.concatenate(onsets)[shift:shift + n_frames]
        return N, O

    def posteriors(self, audio: np.ndarray, passes=(0, 71), batch: int = 8, progress=None, cancel=None):
        """Returns (note, onset) arrays of shape (n_frames, 88), frame f = time f*256/22050 s."""
        n_win = int(np.ceil((int(np.ceil(len(audio) / HOP)) + 1 + max(passes)) / KEEP))
        total = max(1, n_win * len(passes))
        done = [0]

        def tick(k):
            done[0] += k
            if progress:
                progress(min(1.0, done[0] / total))

        acc_n = acc_o = None
        for s in passes:
            N, O = self.pass_once(audio, s, batch, cancel, tick)
            acc_n = N if acc_n is None else acc_n + N
            acc_o = O if acc_o is None else acc_o + O
        return acc_n / len(passes), acc_o / len(passes)

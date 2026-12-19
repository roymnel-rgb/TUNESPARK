"""Play-along: falling notes, a keyboard that lights up what to press, and three ways to practise."""
from __future__ import annotations

import bisect
import time

import numpy as np
from PySide6.QtCore import QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSlider, QVBoxLayout, QWidget)

from .. import instruments as inst_lib
from .. import songsynth, synth
from ..song import Song
from . import theme as T
from .piano_keys import HAND_COLORS, PianoKeys, is_black

TRACK_COLORS = ["#8b6cff", "#2fe0b0", "#ff8aa8", "#6f9bff", "#ffb020", "#c58bff", "#5be8b6", "#ff7b5c"]
MODES = (("watch", "👀 Watch", "Sit back: the song plays and the keys light up."),
         ("wait", "⏸ Wait for me", "The song waits for you to press the lit keys. No pressure!"),
         ("follow", "🎯 Keep up", "The song keeps going and I score the notes you hit."))


class SongRender(QThread):
    done = Signal(object)
    progress = Signal(float)

    def __init__(self, song: Song, instruments: dict, tempo_scale: float, parent=None):
        super().__init__(parent)
        self.song, self.instruments, self.tempo_scale = song, instruments, tempo_scale
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            a = songsynth.render_song(self.song, self.instruments, self.tempo_scale,
                                      progress=self.progress.emit, cancel=lambda: self._cancel)
        except Exception:
            import traceback
            traceback.print_exc()
            a = None
        self.done.emit(None if self._cancel else a)


class FallingNotes(QWidget):
    """Notes slide down towards the keyboard that sits right underneath this widget."""

    def __init__(self, keys: PianoKeys, parent=None):
        super().__init__(parent)
        self.keys = keys
        self.song: Song | None = None
        self.t = 0.0                       # song seconds
        self.ahead = 4.0
        self.colors: dict[int, QColor] = {}
        self.setMinimumHeight(140)
        self._cache: list[tuple[float, float, int, int, int]] = []   # (t0, t1, pitch, track idx, vel)
        self._starts: list[float] = []
        self._maxdur = 1.0
        self.beat_marks: list[float] = []

    def set_song(self, song: Song | None):
        self.song = song
        self.rebuild()

    def rebuild(self):
        s = self.song
        ev = []
        self.beat_marks = []
        if s:
            for ti, tr in enumerate(s.tracks):
                if tr.is_drum or not tr.visible:
                    continue
                for n in tr.notes:
                    ev.append((s.beat_to_sec(n.start), s.beat_to_sec(n.end), n.pitch, ti, n.vel))
            ev.sort()
            self.beat_marks = [s.beat_to_sec(b) for b in np.arange(0, s.total_beats + 1, s.beats_per_bar)]
        self._cache = ev
        self._starts = [e[0] for e in ev]
        self._maxdur = max((e[1] - e[0] for e in ev), default=1.0)
        self.update()

    def paintEvent(self, _):
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        W, H = self.width(), self.height()
        bg = QLinearGradient(0, 0, 0, H)
        bg.setColorAt(0, QColor("#0d0e16"))
        bg.setColorAt(1, QColor("#171a2a"))
        g.fillRect(self.rect(), bg)
        rects, blacks = self.keys._layout()
        # octave guide lines on C
        g.setPen(QPen(QColor(255, 255, 255, 18), 1))
        for p, r in rects.items():
            if p % 12 == 0 or p % 12 == 5:
                g.drawLine(int(r.left()), 0, int(r.left()), H)
        px = H / self.ahead
        t = self.t
        # bar lines
        g.setPen(QPen(QColor(255, 255, 255, 28), 1))
        for bt in self.beat_marks:
            y = H - (bt - t) * px
            if 0 <= y <= H:
                g.drawLine(0, int(y), W, int(y))
        if self._cache:
            i0 = bisect.bisect_left(self._starts, t - self._maxdur - 0.1)
            for t0, t1, pitch, ti, vel in self._cache[i0:]:
                if t0 > t + self.ahead:
                    break
                if t1 < t:
                    continue
                r = blacks.get(pitch) or rects.get(pitch)
                if r is None:
                    continue
                y1 = H - (t0 - t) * px
                y0 = H - (t1 - t) * px
                w = r.width() * (0.82 if pitch in blacks else 0.9)
                box = QRectF(r.center().x() - w / 2, max(-4, y0), w, min(H, y1) - max(-4, y0) - 2)
                if box.height() < 4:
                    box.setHeight(4)
                col = QColor(self.colors.get(ti, QColor(T.ACCENT)))
                playing = t0 <= t <= t1
                if playing:
                    col = col.lighter(150)
                g.setBrush(col)
                g.setPen(QPen(col.lighter(130), 1))
                g.drawRoundedRect(box, 5, 5)
        # hit line
        g.setPen(QPen(QColor(T.GOLD), 2))
        g.drawLine(0, H - 1, W, H - 1)
        g.end()


class LearnPage(QWidget):
    openRequested = Signal()
    editRequested = Signal()
    exportRequested = Signal()
    backRequested = Signal()
    liveNote = Signal(int, int)        # user struck a key (pitch, vel) -> main window plays a piano sound
    liveNoteOff = Signal(int)
    problem = Signal(str)

    def __init__(self, engine, parent=None):
        super().__init__(parent)
        self.engine = engine
        self.song: Song | None = None
        self.instr: dict[int, str] = {}
        self.mode = "watch"
        self.speed = 1.0
        self.t = 0.0                    # song seconds (at 100 % speed)
        self.playing = False
        self._clock = 0.0
        self.audio = None
        self._audio_sig = None
        self.render: SongRender | None = None
        self._want_play = False
        self.loop_a: float | None = None
        self.loop_b: float | None = None
        self.hits = self.misses = self.total = 0
        self._groups: list[tuple[float, set]] = []   # practice onset groups (sec, pitches)
        self._wi = 0
        self._waiting = False
        self._since: set[int] = set()
        self._held: set[int] = set()
        self._scored: set[int] = set()

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        # ---------------------------------------------------- top bar
        top = QFrame(objectName="panel")
        tl = QGridLayout(top)
        tl.setContentsMargins(12, 8, 12, 8)
        self.title = QLabel("Open a MIDI file to play along")
        self.title.setObjectName("h2")
        self.title.setWordWrap(True)
        tl.addWidget(self.title, 0, 0, 1, 3)
        b = QPushButton("📂 Open song…")
        b.clicked.connect(self.openRequested)
        tl.addWidget(b, 0, 3)
        self.edit_btn = QPushButton("✏️ Edit as my song")
        self.edit_btn.setToolTip("Turn the melody into a TuneSpark tune you can change")
        self.edit_btn.clicked.connect(self.editRequested)
        tl.addWidget(self.edit_btn, 0, 4)
        self.export_btn = QPushButton("💾 Save MIDI")
        self.export_btn.clicked.connect(self.exportRequested)
        tl.addWidget(self.export_btn, 0, 5)
        # modes
        self.mode_group = QButtonGroup(self)
        mrow = QHBoxLayout()
        for k, label, tip in MODES:
            mb = QPushButton(label)
            mb.setCheckable(True)
            mb.setObjectName("tool")
            mb.setToolTip(tip)
            mb.setChecked(k == "watch")
            mb.clicked.connect(lambda _=False, k=k: self.set_mode(k))
            self.mode_group.addButton(mb)
            mrow.addWidget(mb)
        mrow.addStretch(1)
        back = QPushButton("✍️ Back to composing")
        back.clicked.connect(self.backRequested)
        mrow.addWidget(back)
        tl.addLayout(mrow, 1, 0, 1, 6)
        v.addWidget(top)

        # ------------------------------------------------ stage
        self.keys = PianoKeys(48, 83)
        self.keys.setFixedHeight(120)
        self.fall = FallingNotes(self.keys)
        self.fall.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        stage = QVBoxLayout()
        stage.setSpacing(0)
        stage.addWidget(self.fall, 1)
        stage.addWidget(self.keys)
        v.addLayout(stage, 1)
        self.keys.noteOn.connect(self.key_down)
        self.keys.noteOff.connect(self.key_up)

        # ---------------------------------------------------- transport
        bar = QFrame(objectName="panel")
        bl = QGridLayout(bar)
        bl.setContentsMargins(12, 8, 12, 8)
        self.play_btn = QPushButton("▶  Play")
        self.play_btn.setObjectName("primary")
        self.play_btn.clicked.connect(self.toggle)
        bl.addWidget(self.play_btn, 0, 0)
        rs = QPushButton("⏮")
        rs.setToolTip("Back to the start")
        rs.clicked.connect(lambda: self.seek(0.0))
        bl.addWidget(rs, 0, 1)
        self.pos_slider = QSlider(Qt.Horizontal)
        self.pos_slider.setRange(0, 1000)
        self.pos_slider.sliderMoved.connect(lambda x: self.seek(x / 1000.0 * self._dur()))
        bl.addWidget(self.pos_slider, 0, 2, 1, 4)
        self.time_lbl = QLabel("0:00 / 0:00")
        self.time_lbl.setObjectName("muted")
        bl.addWidget(self.time_lbl, 0, 6)
        bl.addWidget(QLabel("Speed"), 1, 0, Qt.AlignRight)
        self.speed_slider = QSlider(Qt.Horizontal)
        self.speed_slider.setRange(25, 150)
        self.speed_slider.setValue(100)
        self.speed_slider.setTickInterval(25)
        self.speed_slider.setTickPosition(QSlider.TicksBelow)
        self.speed_slider.valueChanged.connect(self._speed_changed)
        self.speed_slider.sliderReleased.connect(self._speed_commit)
        bl.addWidget(self.speed_slider, 1, 1, 1, 3)
        self.speed_lbl = QLabel("100%")
        bl.addWidget(self.speed_lbl, 1, 4)
        self.loop_btn = QPushButton("🔁 Loop section")
        self.loop_btn.setCheckable(True)
        self.loop_btn.setToolTip("Click once to mark the start (A), again to mark the end (B). Click a third time to clear.")
        self.loop_btn.clicked.connect(self._loop_click)
        bl.addWidget(self.loop_btn, 1, 5, 1, 2)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.RichText)
        bl.addWidget(self.status, 2, 0, 1, 5)
        self.render_bar = QProgressBar()
        self.render_bar.setRange(0, 100)
        self.render_bar.setTextVisible(False)
        self.render_bar.setFixedHeight(8)
        self.render_bar.hide()
        bl.addWidget(self.render_bar, 2, 5, 1, 2)
        for b in (self.keys,):
            pass
        oct_l = QPushButton("◀ octave")
        oct_r = QPushButton("octave ▶")
        oct_l.clicked.connect(lambda: self.keys.shift_octaves(-1) or self.fall.update())
        oct_r.clicked.connect(lambda: self.keys.shift_octaves(1) or self.fall.update())
        bl.addWidget(oct_l, 3, 0)
        bl.addWidget(oct_r, 3, 1)
        self.names_cb = QCheckBox("Note names")
        self.names_cb.setChecked(True)
        self.names_cb.toggled.connect(lambda on: (setattr(self.keys, "show_names", on), self.keys.update()))
        bl.addWidget(self.names_cb, 3, 2)
        v.addWidget(bar)

        # ---------------------------------------------------- tracks
        self.tracks_box = QFrame(objectName="panel")
        self.tracks_lay = QVBoxLayout(self.tracks_box)
        self.tracks_lay.setContentsMargins(12, 8, 12, 8)
        self.tracks_lay.setSpacing(4)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setWidget(self.tracks_box)
        sc.setMaximumHeight(170)
        self.tracks_scroll = sc
        v.addWidget(sc)

        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        self._last = time.monotonic()
        self._update_enabled()

    # ================================================================== song
    def load(self, song: Song):
        self.stop()
        self.song = song
        if not any(t.hand for t in song.tracks):
            song.assign_hands()
        self.instr = {}
        self.t = 0.0
        self.audio = None
        self._audio_sig = None
        self.loop_a = self.loop_b = None
        self.loop_btn.setChecked(False)
        self.title.setText(f"🎼  {song.title}")
        self.fall.colors = {}
        for i, tr in enumerate(song.tracks):
            self.fall.colors[i] = QColor(HAND_COLORS[tr.hand] if tr.hand else TRACK_COLORS[i % len(TRACK_COLORS)])
        self.fall.set_song(song)
        lo, hi = song.pitch_range()
        lo = max(21, lo - lo % 12)
        hi = min(108, hi + (11 - hi % 12))
        if hi - lo < 35:
            hi = min(108, lo + 36)
        self.keys.set_range(lo, hi)
        self.keys.scale_pcs = set()
        self._build_track_rows()
        self._groups_rebuild()
        self._reset_score()
        self._update_enabled()
        self.status.setText(self._hint())
        self._refresh_pos()

    def _update_enabled(self):
        on = self.song is not None
        for w in (self.play_btn, self.pos_slider, self.speed_slider, self.loop_btn, self.edit_btn, self.export_btn):
            w.setEnabled(on)

    def _dur(self) -> float:
        return self.song.seconds if self.song else 0.0

    def _hint(self) -> str:
        return {"watch": "The song will play and the keys light up. Press ▶ to start.",
                "wait": "Press ▶, then play the lit keys. The song waits for you.",
                "follow": "Press ▶ and play along. I'll count the notes you hit."}[self.mode]

    # ============================================================== tracks
    def _build_track_rows(self):
        lay = self.tracks_lay
        while lay.count():
            it = lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        if not self.song:
            return
        cats = {}
        for iid, d in inst_lib.INSTRUMENTS.items():
            cats.setdefault(d["cat"], []).append((d["name"], iid))
        for i, tr in enumerate(self.song.tracks):
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            dot = QLabel("●")
            dot.setStyleSheet(f"color:{self.fall.colors[i].name()};font-size:16px;")
            h.addWidget(dot)
            eye = QCheckBox("Show")
            eye.setChecked(tr.visible)
            eye.toggled.connect(lambda on, i=i: self._set_visible(i, on))
            h.addWidget(eye)
            snd = QCheckBox("Sound")
            snd.setChecked(not tr.muted)
            snd.toggled.connect(lambda on, i=i: self._set_sound(i, on))
            h.addWidget(snd)
            name = QLabel(f"{tr.name}  <span style='color:{T.MUTED}'>· {len(tr.notes)} notes</span>")
            name.setTextFormat(Qt.RichText)
            name.setMinimumWidth(120)
            h.addWidget(name, 1)
            if not tr.is_drum:
                hand = QComboBox()
                hand.addItems(["Backing", "Right hand", "Left hand"])
                hand.setCurrentIndex({"": 0, "R": 1, "L": 2}[tr.hand])
                hand.setToolTip("Which tracks are YOURS to play in 'Wait for me' and 'Keep up'.")
                hand.currentIndexChanged.connect(lambda k, i=i: self._set_hand(i, k))
                h.addWidget(hand)
                sel = QComboBox()
                sel.setMaximumWidth(180)
                cur = songsynth.default_patch(tr)
                for cat, items in cats.items():
                    if cat == "Drums":
                        continue
                    for nm, iid in items:
                        sel.addItem(nm, iid)
                sel.setCurrentIndex(max(0, sel.findData(cur)))
                sel.activated.connect(lambda _k, i=i, sel=sel: self._set_instr(i, sel.currentData()))
                h.addWidget(sel)
            lay.addWidget(row)
        lay.addStretch(1)

    def _set_visible(self, i, on):
        self.song.tracks[i].visible = on
        self.fall.rebuild()
        self._groups_rebuild()

    def _set_sound(self, i, on):
        self.song.tracks[i].muted = not on
        self.audio = None

    def _set_hand(self, i, k):
        self.song.tracks[i].hand = ("", "R", "L")[k]
        self.fall.colors[i] = QColor(HAND_COLORS[self.song.tracks[i].hand] if k else TRACK_COLORS[i % len(TRACK_COLORS)])
        self.fall.update()
        self._groups_rebuild()
        self.audio = None
        self._reset_score()

    def _set_instr(self, i, iid):
        self.instr[i] = iid
        self.audio = None

    # =============================================================== modes
    def set_mode(self, m: str):
        was = self.playing
        self.stop()
        self.mode = m
        for b, (k, *_r) in zip(self.mode_group.buttons(), MODES):
            b.setChecked(k == m)
        self.audio = None
        self._reset_score()
        self._groups_rebuild()
        self.status.setText(self._hint())

    def practice_indices(self) -> list[int]:
        if not self.song:
            return []
        idx = [i for i, t in enumerate(self.song.tracks) if t.hand and t.visible and not t.is_drum]
        if not idx:
            idx = [i for i, t in enumerate(self.song.tracks) if not t.is_drum and t.visible and t.notes]
        return idx

    def _groups_rebuild(self):
        if not self.song:
            self._groups = []
            return
        s = self.song
        by: dict[float, set] = {}
        for i in self.practice_indices():
            for n in s.tracks[i].notes:
                by.setdefault(round(s.beat_to_sec(n.start), 3), set()).add(n.pitch)
        # chords struck within 40 ms are one group
        keys = sorted(by)
        groups: list[tuple[float, set]] = []
        for k in keys:
            if groups and k - groups[-1][0] < 0.04:
                groups[-1][1].update(by[k])
            else:
                groups.append((k, set(by[k])))
        self._groups = groups
        self.total = sum(len(g[1]) for g in groups)
        self._wi = bisect.bisect_left([g[0] for g in groups], self.t - 0.01)

    def _reset_score(self):
        self.hits = self.misses = 0
        self._scored = set()
        self._groups_rebuild()
        self._waiting = False
        self._since.clear()

    # ============================================================ transport
    def toggle(self):
        if self.playing:
            self.pause()
        else:
            self.play()

    def play(self):
        if not self.song or self.playing:
            return
        if self.t >= self._dur() - 0.05:
            self.t = 0.0
            self._reset_score()
        self._want_play = True
        if self.mode == "wait":
            self._begin()
            return
        sig = self._sig()
        if self.audio is not None and self._audio_sig == sig:
            self._begin()
            return
        self._render(sig)

    def _sig(self):
        practice = tuple(self.practice_indices()) if self.mode != "watch" else ()
        return (self.mode, round(self.speed, 2), practice, tuple(t.muted for t in self.song.tracks),
                tuple(sorted(self.instr.items())))

    def _render(self, sig):
        if self.render and self.render.isRunning():
            return
        s = self.song.clone()
        if self.mode != "watch":
            for i in self.practice_indices():        # you play those; the band plays the rest
                s.tracks[i].muted = True
        self.render = SongRender(s, dict(self.instr), 1.0 / self.speed, self)
        self.render.progress.connect(lambda f: self.render_bar.setValue(int(f * 100)))
        self.render.done.connect(lambda a, sig=sig: self._rendered(a, sig))
        self.render_bar.setValue(0)
        self.render_bar.show()
        self.status.setText("Getting the band ready…")
        self.render.start()

    def _rendered(self, audio, sig):
        self.render_bar.hide()
        if audio is None:
            self.problem.emit("Sorry – I couldn't make the sound for this song.")
            self._want_play = False
            return
        self.audio, self._audio_sig = audio, sig
        if self._want_play and not self.playing:
            self._begin()

    def _begin(self):
        self._want_play = False
        self.playing = True
        self._last = time.monotonic()
        self._waiting = False
        self._since.clear()
        self._wi = bisect.bisect_left([g[0] for g in self._groups], self.t - 0.01)
        if self.mode != "wait" and self.audio is not None:
            self.engine.play(self.audio, self.t / self.speed)
        self.play_btn.setText("⏸  Pause")
        self.status.setText(self._status_text())

    def pause(self):
        self.playing = False
        self._want_play = False
        if self.engine.playing:
            self.engine.stop(emit=False)
        self.play_btn.setText("▶  Play")
        self.keys.set_targets({}, {})

    def stop(self):
        self.pause()

    def seek(self, sec: float):
        was = self.playing
        self.t = max(0.0, min(sec, self._dur()))
        self._groups_rebuild()
        self._waiting = False
        if was and self.mode != "wait" and self.audio is not None:
            self.engine.play(self.audio, self.t / self.speed)
        self._refresh_pos()

    def _speed_changed(self, v: int):
        self.speed = v / 100.0
        self.speed_lbl.setText(f"{v}%")

    def _speed_commit(self):
        was = self.playing
        self.pause()
        self.audio = None
        if was:
            self.play()

    def _loop_click(self):
        if self.loop_a is None:
            self.loop_a = self.t
            self.loop_btn.setText("🔁 Mark end (B)")
            self.loop_btn.setChecked(True)
        elif self.loop_b is None:
            b = self.t
            if b <= self.loop_a + 0.5:
                b = min(self._dur(), self.loop_a + 4.0)
            self.loop_b = b
            self.loop_btn.setText("🔁 Looping — click to clear")
        else:
            self.loop_a = self.loop_b = None
            self.loop_btn.setText("🔁 Loop section")
            self.loop_btn.setChecked(False)

    # ============================================================== the clock
    def _tick(self):
        now = time.monotonic()
        dt = now - self._last
        self._last = now
        if not self.song or not self.playing:
            return
        if self.mode == "wait":
            self._tick_wait(dt)
        else:
            if self.engine.playing:
                self.t = self.engine.position() * self.speed
            else:
                self.t += dt * self.speed
                if self.audio is not None and self.t < self._dur() and not self.engine.playing and self.t > 0.5:
                    pass
        if self.loop_b is not None and self.t >= self.loop_b:
            self.seek(self.loop_a)
            self._reset_score_keep()
            return
        if self.t >= self._dur() + 0.2:
            self.pause()
            self._finished()
            self._refresh_pos()
            return
        if self.mode == "follow":
            self._score_misses()
        self._refresh_pos()

    def _reset_score_keep(self):
        self._scored = set()
        self.hits = self.misses = 0

    def _tick_wait(self, dt: float):
        if self._waiting:
            return
        nxt = self._groups[self._wi][0] if self._wi < len(self._groups) else None
        step = dt * self.speed
        if nxt is not None and self.t + step >= nxt:
            self.t = nxt
            self._waiting = True
            self._since = set(p for p in self._held)
            self._check_wait()
        else:
            self.t += step

    def _check_wait(self):
        if not self._waiting or self._wi >= len(self._groups):
            return
        need = self._groups[self._wi][1]
        if need <= (self._since | self._held):
            self.hits += len(need)
            self._wi += 1
            self._waiting = False
            self._since.clear()

    # ============================================================== the keys
    def key_down(self, pitch: int, vel: int = 90):
        self._held.add(pitch)
        self.liveNote.emit(pitch, vel)
        if not self.playing:
            return
        if self.mode == "wait" and self._waiting:
            need = self._groups[self._wi][1] if self._wi < len(self._groups) else set()
            if pitch in need:
                self._since.add(pitch)
            else:
                self.misses += 1
            self._check_wait()
        elif self.mode == "follow":
            self._score_hit(pitch)

    def key_up(self, pitch: int):
        self._held.discard(pitch)
        self.liveNoteOff.emit(pitch)

    def external_key(self, pitch: int, on: bool, vel: int = 90):
        """Notes from a real MIDI keyboard."""
        self.keys.set_pressed(pitch, on)
        if on:
            self.liveNote.emit(pitch, vel)
            self._held.add(pitch)
            if self.playing and self.mode == "wait" and self._waiting:
                need = self._groups[self._wi][1] if self._wi < len(self._groups) else set()
                if pitch in need:
                    self._since.add(pitch)
                else:
                    self.misses += 1
                self._check_wait()
            elif self.playing and self.mode == "follow":
                self._score_hit(pitch)
        else:
            self._held.discard(pitch)
            self.liveNoteOff.emit(pitch)

    WINDOW = 0.28

    def _score_hit(self, pitch: int):
        times = [g[0] for g in self._groups]
        lo = bisect.bisect_left(times, self.t - self.WINDOW)
        for gi in range(lo, len(self._groups)):
            ts, ps = self._groups[gi]
            if ts > self.t + self.WINDOW:
                break
            if pitch in ps and (gi, pitch) not in self._scored:
                self._scored.add((gi, pitch))
                self.hits += 1
                return
        self.misses += 1

    def _score_misses(self):
        pass

    # ================================================================ view
    def _refresh_pos(self):
        s = self.song
        self.fall.t = self.t
        self.fall.update()
        if not s:
            return
        d = self._dur()
        self.pos_slider.blockSignals(True)
        self.pos_slider.setValue(int(1000 * self.t / d) if d else 0)
        self.pos_slider.blockSignals(False)
        self.time_lbl.setText(f"{int(self.t // 60)}:{int(self.t % 60):02d} / {int(d // 60)}:{int(d % 60):02d}")
        # lit keys
        now, nxt = {}, {}
        idx = self.practice_indices() if self.mode != "watch" else [i for i, t in enumerate(s.tracks)
                                                                        if t.visible and not t.is_drum]
        for i in idx:
            tr = s.tracks[i]
            h = tr.hand
            for n in tr.notes:
                t0, t1 = s.beat_to_sec(n.start), s.beat_to_sec(n.end)
                if t0 > self.t + 0.7:
                    if tr.notes[-1] is n:
                        break
                    if t0 > self.t + 1.5:
                        break
                    continue
                if t1 < self.t - 0.02 and not (self.mode == "wait" and self._waiting and abs(t0 - self.t) < 0.05):
                    continue
                if t0 <= self.t + 0.03 and (t1 >= self.t or (self.mode == "wait" and self._waiting)):
                    now[n.pitch] = h
                elif t0 <= self.t + 0.7:
                    nxt.setdefault(n.pitch, h)
        self.keys.set_targets(now, {p: h for p, h in nxt.items() if p not in now})
        if self.playing and self.mode != "watch":
            self.status.setText(self._status_text())

    def _status_text(self) -> str:
        if self.mode == "watch":
            return "Watching… keys light up as the notes arrive."
        tot = max(1, self.total)
        if self.mode == "wait":
            if self._waiting:
                return f"<b style='color:{T.GOLD}'>Your turn!</b> Press the lit keys.   ✔ {self.hits}   ✖ {self.misses}"
            return f"Get ready…   ✔ {self.hits}   ✖ {self.misses}"
        return f"✔ <b style='color:{T.GOOD}'>{self.hits}</b> notes hit of {tot}   ·   ✖ {self.misses} extra presses"

    def _finished(self):
        if self.mode == "watch":
            self.status.setText("That's the whole song!")
            return
        tot = max(1, self.total)
        pct = int(100 * self.hits / tot)
        stars = "⭐" * (1 + (pct >= 50) + (pct >= 75) + (pct >= 90))
        self.status.setText(f"{stars}  You hit <b>{self.hits}</b> of {tot} notes ({pct}%)"
                            + ("  –  amazing!" if pct >= 90 else "  –  try it slower for a cleaner run." if pct < 60 else ""))

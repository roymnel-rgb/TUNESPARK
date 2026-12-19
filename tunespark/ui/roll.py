"""The drawing board: a piano roll built for beginners.

* rows that belong to the key are lit, the home note glows gold
* "Magic Snap" nudges every click onto a key note, so nothing sounds wrong
* once chords exist, the chord notes are painted green under each chord
* a lane across the top shows the chords; click one to swap it
"""
from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QEventPoint
from PySide6.QtGui import (QBrush, QColor, QCursor, QFont, QLinearGradient, QMouseEvent, QPainter, QPainterPath,
                           QPen)
from PySide6.QtWidgets import QAbstractScrollArea

from ..model import Note, Project
from ..theory import note_name, pitch_name
from . import theme as T

KEY_W = 62
HEAD_H = 64
RULER_H = 22
ROW_H = 15
LOW, HIGH = 36, 96          # C2 .. C7
BLACK = {1, 3, 6, 8, 10}
EDGE = 8                    # how close to a note's right edge counts as 'resize'
_DESKTOP = dict(KEY_W=62, HEAD_H=64, RULER_H=22, ROW_H=15, EDGE=8)
_TOUCH = dict(KEY_W=84, HEAD_H=84, RULER_H=34, ROW_H=26, EDGE=26)


def set_touch_metrics(on: bool):
    """Bigger rows, handles and lanes for fingers (the roll reads these at paint time)."""
    g = globals()
    g.update(_TOUCH if on else _DESKTOP)


class PianoRoll(QAbstractScrollArea):
    editStarted = Signal()                 # call before a gesture changes things (undo snapshot)
    edited = Signal()                      # notes changed (end of a gesture)
    notePlaced = Signal(int)               # pitch just placed/auditioned
    chordClicked = Signal(int, object)     # chord index (-1 none), global QPoint
    seekRequested = Signal(float)
    zoomChanged = Signal(int)
    gestureCancelled = Signal()            # a 2nd finger landed: the half-made edit was undone

    def __init__(self, project: Project, parent=None):
        super().__init__(parent)
        self.project = project
        self.ppb = 46.0
        self.tool = "draw"
        self.snap = 0.5
        self.default_len = 1.0
        self.magic = True
        self.playhead: float | None = None
        self.highlight: set[int] = set()
        self.selected: int | None = None
        self._drag = None
        self._hover: tuple[float, int] | None = None
        self._pulse = 0.0
        self.show_names = True
        self.live: set[int] = set()            # keys held down on a real keyboard
        self.step_cursor: float | None = None  # where the next keyboard note will land
        self.recording = False
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.viewport().setAttribute(Qt.WA_AcceptTouchEvents, True)
        self._tstate = "idle"                  # idle | pending | one | two
        self._tpos = QPointF()
        self._tstart = QPointF()
        self._pinch = None
        self._tpress = QTimer(self, singleShot=True, interval=90)
        self._tpress.timeout.connect(self._touch_flush_press)
        self._tlong = QTimer(self, singleShot=True, interval=560)
        self._tlong.timeout.connect(self._touch_long_press)
        self._lp_done = False
        self.setFocusPolicy(Qt.StrongFocus)
        self.horizontalScrollBar().valueChanged.connect(lambda *_: self.viewport().update())
        self.verticalScrollBar().valueChanged.connect(lambda *_: self.viewport().update())
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(60)
        self._update_scroll()
        self.center_on(64)

    # ----------------------------------------------------------- geometry
    def set_project(self, p: Project):
        self.project = p
        self.highlight = set()
        self.selected = None
        self._update_scroll()
        self.viewport().update()

    def _update_scroll(self):
        vp = self.viewport()
        content_w = KEY_W + self.project.total_beats * self.ppb + 60
        self.horizontalScrollBar().setRange(0, max(0, int(content_w - vp.width())))
        self.horizontalScrollBar().setPageStep(vp.width())
        rows_h = (HIGH - LOW + 1) * ROW_H
        self.verticalScrollBar().setRange(0, max(0, int(rows_h - (vp.height() - HEAD_H))))
        self.verticalScrollBar().setPageStep(vp.height() - HEAD_H)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._update_scroll()

    def fit_zoom(self):
        """Zoom so the whole song fits the window (within sensible limits)."""
        avail = self.viewport().width() - KEY_W - 30
        if avail > 100:
            self.set_zoom(max(28.0, min(80.0, avail / max(1.0, self.project.total_beats))))
            self.zoomChanged.emit(int(self.ppb))

    def center_on(self, pitch: int):
        y = (HIGH - pitch) * ROW_H - (self.viewport().height() - HEAD_H) / 2
        self.verticalScrollBar().setValue(int(max(0, y)))

    def fit_to_notes(self):
        if not self.project.notes:
            self.center_on(64)
            return
        lo = min(n.pitch for n in self.project.notes)
        hi = max(n.pitch for n in self.project.notes)
        self.center_on((lo + hi) // 2)

    def x_of(self, beat: float) -> float:
        return KEY_W + beat * self.ppb - self.horizontalScrollBar().value()

    def beat_of(self, x: float) -> float:
        return (x + self.horizontalScrollBar().value() - KEY_W) / self.ppb

    def y_of(self, pitch: int) -> float:
        return HEAD_H + (HIGH - pitch) * ROW_H - self.verticalScrollBar().value()

    def pitch_of(self, y: float) -> int:
        return HIGH - int((y - HEAD_H + self.verticalScrollBar().value()) // ROW_H)

    def snap_beat(self, b: float, floor: bool = True) -> float:
        s = self.snap
        v = math.floor(b / s + 1e-9) * s if floor else round(b / s) * s
        return max(0.0, min(v, self.project.total_beats - s))

    def set_zoom(self, ppb: float):
        self.ppb = max(18.0, min(110.0, ppb))
        self._update_scroll()
        self.viewport().update()

    def ensure_visible_beat(self, beat: float):
        vp_w = self.viewport().width()
        x = self.x_of(beat)
        if x > vp_w - 60 or x < KEY_W:
            self.horizontalScrollBar().setValue(int(max(0, beat * self.ppb - 40)))

    def ensure_visible_pitch(self, pitch: int):
        top, bottom = self.y_of(pitch), self.y_of(pitch) + ROW_H
        h = self.viewport().height()
        if top < HEAD_H + 20 or bottom > h - 20:
            self.center_on(pitch)

    def _tick(self):
        if self.highlight or self.step_cursor is not None or self.recording:
            self._pulse = (self._pulse + 0.18) % (2 * math.pi)
            self.viewport().update()

    # ------------------------------------------------------------ notes
    def note_at(self, x: float, y: float) -> Note | None:
        b = self.beat_of(x)
        p = self.pitch_of(y)
        for n in reversed(self.project.notes):
            if n.pitch == p and n.start - 1e-6 <= b <= n.end + 1e-6:
                return n
        return None

    def _magic_pitch(self, pitch: int) -> int:
        pitch = max(LOW, min(HIGH, pitch))
        if self.magic:
            return self.project.key.nearest_in_scale(pitch)
        return pitch

    def _next_start(self, after: float, ignore: Note | None = None) -> float:
        """Start of the next note after `after` (or the end of the song)."""
        cands = [n.start for n in self.project.notes if n is not ignore and n.start > after + 1e-6]
        return min(cands) if cands else self.project.total_beats

    def _clear_overlaps(self, new: Note):
        """The tune is one melody line: a new note trims or replaces whatever it overlaps."""
        for n in list(self.project.notes):
            if n is new:
                continue
            if n.start < new.start - 1e-6 < n.end - 1e-6 and n.end > new.start + 1e-6:
                n.dur = new.start - n.start
                if n.dur < 0.05:
                    self.project.notes.remove(n)
            elif new.start - 1e-6 <= n.start < new.end - 1e-6:
                self.project.notes.remove(n)
        self.project.notes.sort(key=lambda x: (x.start, x.pitch))


    # ------------------------------------------------------------ touch
    def _mouse(self, kind, pos: QPointF, button=Qt.LeftButton):
        vp = self.viewport()
        gp = QPointF(vp.mapToGlobal(pos.toPoint()))
        down = button != Qt.NoButton and kind != QEvent.MouseButtonRelease
        ev = QMouseEvent(kind, pos, gp, button if kind != QEvent.MouseMove else Qt.NoButton,
                         Qt.LeftButton if down else Qt.NoButton, Qt.NoModifier)
        {QEvent.MouseButtonPress: self.mousePressEvent, QEvent.MouseMove: self.mouseMoveEvent,
         QEvent.MouseButtonRelease: self.mouseReleaseEvent}[kind](ev)

    def viewportEvent(self, e):
        if e.type() in (QEvent.TouchBegin, QEvent.TouchUpdate, QEvent.TouchEnd, QEvent.TouchCancel):
            self._touch(e)
            e.accept()
            return True
        return super().viewportEvent(e)

    def _touch_flush_press(self):
        if self._tstate == "pending":
            self._tstate = "one"
            self._lp_done = False
            self._mouse(QEvent.MouseButtonPress, self._tstart)
            self._tlong.start()

    def _touch_long_press(self):
        """Press and hold on a note = delete it (the touch version of right-click)."""
        if self._tstate != "one" or self._lp_done:
            return
        if (self._tpos - self._tstart).manhattanLength() > 14:
            return
        n = self.note_at(self._tstart.x(), self._tstart.y())
        if n is None:
            return
        self._cancel_drag()
        self._lp_done = True
        self._mouse(QEvent.MouseButtonPress, self._tstart, Qt.RightButton)

    def _cancel_drag(self):
        d = self._drag
        if d is None:
            return
        self._drag = None
        if d["mode"] == "create" and d["note"] in self.project.notes:
            self.project.notes.remove(d["note"])
        elif d["mode"] in ("move", "resize") and "orig" in d:
            n = d["note"]
            n.start, n.dur, n.pitch = d["orig"]
        if d["mode"] in ("create", "move", "resize", "doodle", "erase"):
            self.gestureCancelled.emit()
        self.viewport().update()

    def _touch(self, e):
        et = e.type()
        pts = [p for p in e.points() if p.state() != QEventPoint.State.Released]
        ended = et in (QEvent.TouchEnd, QEvent.TouchCancel) or not pts
        if len(pts) >= 2:
            if self._tstate in ("one", "pending"):
                self._tpress.stop()
                self._tlong.stop()
                if self._tstate == "one":
                    self._cancel_drag()
            self._tstate = "two"
            a, b = pts[0].position(), pts[1].position()
            cx, cy = (a.x() + b.x()) / 2, (a.y() + b.y()) / 2
            dist = max(abs(a.x() - b.x()), 40.0)
            if self._pinch is None:
                self._pinch = {"ppb": self.ppb, "dist": dist, "beat": self.beat_of(cx), "cy": cy,
                               "v0": self.verticalScrollBar().value()}
            else:
                pc = self._pinch
                self.set_zoom(pc["ppb"] * dist / pc["dist"])
                self.zoomChanged.emit(int(self.ppb))
                self.horizontalScrollBar().setValue(int(KEY_W + pc["beat"] * self.ppb - cx))
                self.verticalScrollBar().setValue(int(pc["v0"] - (cy - pc["cy"])))
            if ended:
                self._reset_touch()
            return
        if self._tstate == "two":
            if ended or not pts:
                self._reset_touch()
            return                      # one finger left over from a pinch: ignore until all are up
        if et == QEvent.TouchBegin or self._tstate == "idle":
            if not pts:
                return
            self._tstart = self._tpos = pts[0].position()
            self._tstate = "pending"
            self._tpress.start()
            return
        if pts:
            self._tpos = pts[0].position()
        if self._tstate == "pending":
            if ended:
                self._tpress.stop()
                self._tstate = "one"
                self._mouse(QEvent.MouseButtonPress, self._tstart)
                self._mouse(QEvent.MouseButtonRelease, self._tstart)
                self._reset_touch()
            elif (self._tpos - self._tstart).manhattanLength() > 7:
                self._tpress.stop()
                self._touch_flush_press()
                self._mouse(QEvent.MouseMove, self._tpos)
            return
        if self._tstate == "one":
            if ended:
                self._tlong.stop()
                if not self._lp_done:
                    self._mouse(QEvent.MouseButtonRelease, self._tpos)
                else:
                    self._mouse(QEvent.MouseButtonRelease, self._tpos, Qt.RightButton)
                self._reset_touch()
            else:
                self._mouse(QEvent.MouseMove, self._tpos)

    def _reset_touch(self):
        self._tstate = "idle"
        self._pinch = None
        self._tpress.stop()
        self._tlong.stop()
        self._lp_done = False

    # ------------------------------------------------------------ mouse
    def mousePressEvent(self, e):
        if self.recording:
            return
        pos = e.position()
        x, y = pos.x(), pos.y()
        self.setFocus()
        if y < RULER_H and x >= KEY_W:
            self.seekRequested.emit(max(0.0, self.beat_of(x)))
            return
        if y < HEAD_H and x >= KEY_W:
            idx = -1
            b = self.beat_of(x)
            for i, c in enumerate(sorted(self.project.chords, key=lambda c: c.start)):
                if c.start <= b < c.end:
                    idx = i
            self.chordClicked.emit(idx, e.globalPosition().toPoint())
            return
        if x < KEY_W and y >= HEAD_H:
            p = self.pitch_of(y)
            self.notePlaced.emit(self._magic_pitch(p) if self.magic else p)
            return
        if y < HEAD_H or x < KEY_W:
            return
        if e.button() == Qt.RightButton:
            n = self.note_at(x, y)
            if n:
                self.editStarted.emit()
                self.project.notes.remove(n)
                self.edited.emit()
                self.viewport().update()
            return
        if e.button() != Qt.LeftButton:
            return
        n = self.note_at(x, y)
        if self.tool == "erase":
            self.editStarted.emit()
            self._drag = {"mode": "erase"}
            if n:
                self.project.notes.remove(n)
                self.viewport().update()
            return
        if self.tool == "pan":
            self._drag = {"mode": "pan", "x0": x, "y0": y, "h0": self.horizontalScrollBar().value(),
                          "v0": self.verticalScrollBar().value()}
            self.setCursor(Qt.ClosedHandCursor)
            return
        if self.tool == "doodle":
            self.editStarted.emit()
            self._drag = {"mode": "doodle", "last": None}
            self._doodle(x, y)
            return
        # --- draw tool ---
        if n:
            self.editStarted.emit()
            self.selected = n.id
            edge = self.x_of(n.end) - x
            orig = (n.start, n.dur, n.pitch)
            if edge < EDGE and n.dur * self.ppb > 16:
                self._drag = {"mode": "resize", "note": n, "orig": orig}
            else:
                self._drag = {"mode": "move", "note": n, "dx": self.beat_of(x) - n.start,
                              "dp": self.pitch_of(y) - n.pitch, "moved": False, "orig": orig}
            self.notePlaced.emit(n.pitch)
        else:
            self.editStarted.emit()
            start = self.snap_beat(self.beat_of(x))
            pitch = self._magic_pitch(self.pitch_of(y))
            dur = min(self.default_len, self._next_start(start) - start)
            if dur < self.snap * 0.5:
                self._drag = None
                return
            note = Note(start, max(dur, self.snap), pitch, 92, self.project.new_id())
            self.project.notes.append(note)
            self.selected = note.id
            self._drag = {"mode": "create", "note": note, "x0": x}
            self._clear_overlaps(note)
            self.notePlaced.emit(pitch)
        self.viewport().update()

    def _doodle(self, x, y):
        b = self.snap_beat(self.beat_of(x))
        pitch = self._magic_pitch(self.pitch_of(y))
        last = self._drag["last"]
        if last is not None and abs(last.end - b - 0.0) < 1e-6 + self.snap and last.pitch == pitch \
                and b >= last.start:
            # same row: stretch the previous note into a longer one
            new_end = b + self.snap
            if new_end > last.end + 1e-6:
                last.dur = new_end - last.start
            return
        if last is not None and abs(last.start - b) < 1e-6:
            if last.pitch != pitch:
                last.pitch = pitch
                self.notePlaced.emit(pitch)
            return
        note = Note(b, self.snap, pitch, 92, self.project.new_id())
        self.project.notes.append(note)
        self._clear_overlaps(note)
        self._drag["last"] = note
        self.notePlaced.emit(pitch)

    def mouseMoveEvent(self, e):
        pos = e.position()
        x, y = pos.x(), pos.y()
        d = self._drag
        if d is None:
            if x >= KEY_W and y >= HEAD_H:
                n = self.note_at(x, y)
                if n and self.x_of(n.end) - x < EDGE and self.tool == "draw" and n.dur * self.ppb > 16:
                    self.setCursor(Qt.SizeHorCursor)
                elif n and self.tool == "draw":
                    self.setCursor(Qt.OpenHandCursor)
                elif self.tool == "erase":
                    self.setCursor(Qt.ForbiddenCursor)
                else:
                    self.setCursor(Qt.CrossCursor)
                self._hover = (self.snap_beat(self.beat_of(x)), self._magic_pitch(self.pitch_of(y)))
            else:
                self.setCursor(Qt.ArrowCursor)
                self._hover = None
            self.viewport().update()
            return
        mode = d["mode"]
        if mode == "pan":
            self.horizontalScrollBar().setValue(int(d["h0"] - (x - d["x0"])))
            self.verticalScrollBar().setValue(int(d["v0"] - (y - d["y0"])))
            return
        if mode == "create":
            n = d["note"]
            b = self.snap_beat(self.beat_of(x), floor=False)
            new_end = max(n.start + self.snap, b if b > n.start else n.start + self.snap)
            if abs(x - d["x0"]) > 6:
                limit = self._next_start(n.start, ignore=n)
                n.dur = max(self.snap, min(new_end, limit) - n.start)
        elif mode == "resize":
            n = d["note"]
            b = self.snap_beat(self.beat_of(x), floor=False)
            limit = self._next_start(n.start, ignore=n)
            n.dur = max(self.snap, min(b, limit) - n.start)
        elif mode == "move":
            n = d["note"]
            ns = self.snap_beat(self.beat_of(x) - d["dx"], floor=False)
            ns = max(0.0, min(ns, self.project.total_beats - n.dur))
            np_ = self._magic_pitch(self.pitch_of(y) - d["dp"])
            if np_ != n.pitch:
                self.notePlaced.emit(np_)
            if ns != n.start or np_ != n.pitch:
                d["moved"] = True
            n.start, n.pitch = ns, np_
            self.setCursor(Qt.ClosedHandCursor)
        elif mode == "doodle":
            self._doodle(x, y)
        elif mode == "erase":
            n = self.note_at(x, y)
            if n:
                self.project.notes.remove(n)
        self.viewport().update()

    def mouseReleaseEvent(self, e):
        d = self._drag
        self._drag = None
        if d is None:
            return
        if d["mode"] == "pan":
            self.setCursor(Qt.OpenHandCursor)
            return
        if d["mode"] in ("move", "resize", "create"):
            self._clear_overlaps(d["note"])
        if d["mode"] == "create":
            self.default_len = d["note"].dur
        self.project.notes.sort(key=lambda x: (x.start, x.pitch))
        self.edited.emit()
        self.viewport().update()

    def leaveEvent(self, e):
        self._hover = None
        self.viewport().update()

    def wheelEvent(self, e):
        mods = e.modifiers()
        dy = e.angleDelta().y()
        if mods & Qt.ControlModifier:
            self.set_zoom(self.ppb * (1.1 if dy > 0 else 0.9))
        elif mods & Qt.ShiftModifier:
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - dy)
        else:
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - dy // 3)
            dx = e.angleDelta().x()
            if dx:
                self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - dx)

    def keyPressEvent(self, e):
        if self.recording:
            return
        n = next((n for n in self.project.notes if n.id == self.selected), None)
        if n is None:
            return super().keyPressEvent(e)
        k = e.key()
        if k in (Qt.Key_Delete, Qt.Key_Backspace):
            self.editStarted.emit()
            self.project.notes.remove(n)
            self.selected = None
        elif k in (Qt.Key_Up, Qt.Key_Down):
            self.editStarted.emit()
            step = 1 if k == Qt.Key_Up else -1
            n.pitch = max(LOW, min(HIGH, self.project.key.scale_step(n.pitch, step) if self.magic else n.pitch + step))
            self.notePlaced.emit(n.pitch)
        elif k in (Qt.Key_Left, Qt.Key_Right):
            self.editStarted.emit()
            n.start = max(0.0, min(self.project.total_beats - n.dur, n.start + (self.snap if k == Qt.Key_Right else -self.snap)))
            self._clear_overlaps(n)
        else:
            return super().keyPressEvent(e)
        self.edited.emit()
        self.viewport().update()

    # ------------------------------------------------------------ paint
    def paintEvent(self, ev):
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.viewport().width(), self.viewport().height()
        proj = self.project
        key = proj.key
        flats = key.flats
        p.fillRect(0, 0, w, h, QColor(T.BG))
        grid = QRectF(KEY_W, HEAD_H, w - KEY_W, h - HEAD_H)
        p.save()
        p.setClipRect(grid)

        scale = set(key.scale)
        # --- rows ---
        for pitch in range(LOW, HIGH + 1):
            y = self.y_of(pitch)
            if y > h or y + ROW_H < HEAD_H:
                continue
            pc = pitch % 12
            if pc == key.root:
                col = QColor(255, 200, 61, 38)
            elif pc in scale:
                col = QColor(111, 155, 255, 18)
            else:
                col = QColor(0, 0, 0, 80)
            p.fillRect(QRectF(KEY_W, y, w, ROW_H), col)
            p.setPen(QPen(QColor(255, 255, 255, 14), 1))
            p.drawLine(KEY_W, int(y), w, int(y))
        # --- chord-tone highlights ---
        for ce in proj.chords:
            x0, x1 = self.x_of(ce.start), self.x_of(ce.end)
            if x1 < KEY_W or x0 > w:
                continue
            pcs = set(ce.chord.pcs)
            for pitch in range(LOW, HIGH + 1):
                if pitch % 12 in pcs:
                    y = self.y_of(pitch)
                    if y > h or y + ROW_H < HEAD_H:
                        continue
                    p.fillRect(QRectF(x0, y, x1 - x0, ROW_H), QColor(53, 212, 154, 36))
        # --- vertical lines ---
        bpb = proj.beats_per_bar
        beat = 0.0
        total = proj.total_beats
        while beat <= total + 1e-6:
            x = self.x_of(beat)
            if -2 <= x <= w + 2:
                if abs(beat % bpb) < 1e-6:
                    p.setPen(QPen(QColor(255, 255, 255, 80), 1.3))
                else:
                    p.setPen(QPen(QColor(255, 255, 255, 34), 1))
                p.drawLine(QPointF(x, HEAD_H), QPointF(x, h))
            beat += 1.0
        if self.snap < 1.0:
            p.setPen(QPen(QColor(255, 255, 255, 12), 1))
            b = 0.0
            while b <= total:
                x = self.x_of(b)
                if KEY_W <= x <= w and abs(b - round(b)) > 1e-6:
                    p.drawLine(QPointF(x, HEAD_H), QPointF(x, h))
                b += self.snap
        # end-of-song shade
        xe = self.x_of(total)
        if xe < w:
            p.fillRect(QRectF(xe, HEAD_H, w - xe, h - HEAD_H), QColor(0, 0, 0, 120))
        # --- notes ---
        font = QFont(self.font())
        font.setPixelSize(10)
        font.setBold(True)
        p.setFont(font)
        for n in proj.notes:
            self._paint_note(p, n, key, flats)
        # keys held down on the real keyboard
        for lp in self.live:
            y = self.y_of(lp)
            if HEAD_H - ROW_H < y < h:
                p.fillRect(QRectF(KEY_W, y, w, ROW_H), QColor(255, 200, 61, 60))
        # hover ghost
        if self._hover and self._drag is None and self.tool != "erase":
            b, pitch = self._hover
            r = QRectF(self.x_of(b), self.y_of(pitch) + 1, self.snap * self.ppb, ROW_H - 2)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 40))
            p.drawRoundedRect(r, 4, 4)
        # empty-state hint
        if not proj.notes:
            p.setPen(QColor(255, 255, 255, 120))
            f2 = QFont(self.font())
            f2.setPixelSize(20)
            f2.setBold(True)
            p.setFont(f2)
            p.drawText(QRectF(KEY_W, HEAD_H, w - KEY_W, h - HEAD_H), Qt.AlignCenter,
                       "Click on the grid to place your first note!\n(drag sideways to make it longer)")
        # playhead
        if self.playhead is not None:
            x = self.x_of(self.playhead)
            if KEY_W <= x <= w:
                p.setPen(QPen(QColor(47, 224, 176, 60), 8))
                p.drawLine(QPointF(x, HEAD_H), QPointF(x, h))
                p.setPen(QPen(QColor(T.ACCENT2), 2))
                p.drawLine(QPointF(x, HEAD_H), QPointF(x, h))
        # where the next keyboard note goes
        if self.step_cursor is not None:
            x = self.x_of(self.step_cursor)
            if KEY_W <= x <= w:
                glow = 0.5 + 0.5 * math.sin(self._pulse * 2)
                p.setPen(QPen(QColor(255, 200, 61, int(70 + 80 * glow)), 7))
                p.drawLine(QPointF(x, HEAD_H), QPointF(x, h))
                pen = QPen(QColor(T.GOLD), 2)
                pen.setStyle(Qt.DashLine)
                p.setPen(pen)
                p.drawLine(QPointF(x, HEAD_H), QPointF(x, h))
        p.restore()

        self._paint_header(p, w, key, flats)
        if self.step_cursor is not None:
            x = self.x_of(self.step_cursor)
            if KEY_W <= x <= w:
                tri = QPainterPath()
                tri.moveTo(x - 7, HEAD_H - 11)
                tri.lineTo(x + 7, HEAD_H - 11)
                tri.lineTo(x, HEAD_H - 1)
                tri.closeSubpath()
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.GOLD))
                p.drawPath(tri)
        self._paint_keys(p, h, key, flats)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.PANEL))
        p.drawRect(0, 0, KEY_W, HEAD_H)
        p.setPen(QColor(T.MUTED))
        f3 = QFont(self.font())
        f3.setPixelSize(10)
        p.setFont(f3)
        p.drawText(QRectF(0, 0, KEY_W, HEAD_H), Qt.AlignCenter, f"{key.label}\n♩={proj.bpm}")
        if self.recording:
            blink = 0.55 + 0.45 * math.sin(self._pulse * 3)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(255, 93, 115, int(120 + 135 * blink)), 4))
            p.drawRect(2, 2, w - 4, h - 4)
            f4 = QFont(self.font())
            f4.setPixelSize(13)
            f4.setBold(True)
            p.setFont(f4)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 93, 115, 230))
            p.drawRoundedRect(QRectF(w - 92, HEAD_H + 8, 78, 24), 12, 12)
            p.setPen(QColor("white"))
            p.drawText(QRectF(w - 92, HEAD_H + 8, 78, 24), Qt.AlignCenter, "● REC")
        p.end()

    def _note_color(self, n: Note, key) -> QColor:
        pc = n.pitch % 12
        if pc not in key.allowed_pcs():
            return QColor(T.DANGER)
        ce = self.project.chord_at(n.start + 1e-6) if self.project.chords else None
        if ce and pc in ce.chord.pcs:
            return QColor(T.GOOD)
        if pc == key.root:
            return QColor(T.GOLD)
        return QColor(T.BLUE)

    def _paint_note(self, p: QPainter, n: Note, key, flats):
        x0, x1 = self.x_of(n.start), self.x_of(n.end)
        y = self.y_of(n.pitch)
        if x1 < KEY_W or x0 > self.viewport().width() or y > self.viewport().height() or y + ROW_H < HEAD_H:
            return
        r = QRectF(x0 + 0.5, y + 1, max(4.0, x1 - x0 - 1), ROW_H - 2)
        base = self._note_color(n, key)
        grad = QLinearGradient(r.topLeft(), r.bottomLeft())
        grad.setColorAt(0, base.lighter(125))
        grad.setColorAt(1, base.darker(115))
        p.setPen(QPen(base.darker(150), 1))
        p.setBrush(QBrush(grad))
        p.drawRoundedRect(r, 5, 5)
        if n.id in self.highlight:
            a = 0.5 + 0.5 * math.sin(self._pulse)
            p.setPen(QPen(QColor(255, 176, 32, int(120 + 135 * a)), 3))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(-3, -3, 3, 3), 7, 7)
        elif n.id == self.selected:
            p.setPen(QPen(QColor(255, 255, 255, 230), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(-1, -1, 1, 1), 6, 6)
        if r.width() > 22 and self.show_names:
            p.setPen(QColor(10, 12, 24, 230))
            p.drawText(r.adjusted(6, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, note_name(n.pitch, flats))

    def _paint_header(self, p: QPainter, w: int, key, flats):
        proj = self.project
        p.fillRect(KEY_W, 0, w - KEY_W, HEAD_H, QColor(T.PANEL))
        p.save()
        p.setClipRect(QRectF(KEY_W, 0, w - KEY_W, HEAD_H))
        f = QFont(self.font())
        f.setPixelSize(11)
        p.setFont(f)
        bpb = proj.beats_per_bar
        for bar in range(proj.bars + 1):
            x = self.x_of(bar * bpb)
            if x < KEY_W - 60 or x > w:
                continue
            p.setPen(QPen(QColor(255, 255, 255, 60), 1))
            p.drawLine(QPointF(x, 0), QPointF(x, HEAD_H))
            if bar < proj.bars:
                p.setPen(QColor(T.MUTED))
                p.drawText(QPointF(x + 6, 15), str(bar + 1))
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.drawLine(KEY_W, RULER_H, w, RULER_H)
        # chord lane
        fb = QFont(self.font())
        fb.setPixelSize(17)
        fb.setBold(True)
        fs = QFont(self.font())
        fs.setPixelSize(10)
        if not proj.chords:
            p.setPen(QColor(255, 255, 255, 70))
            p.setFont(f)
            p.drawText(QRectF(KEY_W + 8, RULER_H, w, HEAD_H - RULER_H), Qt.AlignVCenter | Qt.AlignLeft,
                       "Chords will appear here (Step 3: ‘Add chords for me’)")
        for ce in sorted(proj.chords, key=lambda c: c.start):
            x0, x1 = self.x_of(ce.start), self.x_of(ce.end)
            if x1 < KEY_W or x0 > w:
                continue
            r = QRectF(x0 + 2, RULER_H + 4, x1 - x0 - 4, HEAD_H - RULER_H - 8)
            path = QPainterPath()
            path.addRoundedRect(r, 8, 8)
            g = QLinearGradient(r.topLeft(), r.bottomLeft())
            g.setColorAt(0, QColor(139, 108, 255, 230))
            g.setColorAt(1, QColor(91, 140, 255, 200))
            p.fillPath(path, QBrush(g))
            p.setPen(QColor("white"))
            p.setFont(fb)
            p.drawText(r.adjusted(8, 0, 0, -9), Qt.AlignVCenter | Qt.AlignLeft, ce.chord.name(flats))
            p.setFont(fs)
            p.setPen(QColor(255, 255, 255, 200))
            lock = " 🔒" if ce.locked else ""
            p.drawText(r.adjusted(8, 15, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, key.numeral(ce.chord) + lock)
        if self.playhead is not None:
            x = self.x_of(self.playhead)
            p.setPen(QPen(QColor(T.ACCENT2), 2))
            p.drawLine(QPointF(x, 0), QPointF(x, HEAD_H))
        p.restore()

    def _paint_keys(self, p: QPainter, h: int, key, flats):
        p.save()
        p.setClipRect(QRectF(0, HEAD_H, KEY_W, h - HEAD_H))
        p.fillRect(0, HEAD_H, KEY_W, h - HEAD_H, QColor(T.PANEL))
        f = QFont(self.font())
        f.setPixelSize(10)
        f.setBold(True)
        p.setFont(f)
        scale = set(key.scale)
        for pitch in range(LOW, HIGH + 1):
            y = self.y_of(pitch)
            if y > h or y + ROW_H < HEAD_H:
                continue
            pc = pitch % 12
            r = QRectF(2, y + 0.5, KEY_W - 4, ROW_H - 1)
            if pc in BLACK:
                p.setBrush(QColor(28, 30, 44))
                p.setPen(QPen(QColor(60, 64, 90), 1))
                r.setWidth(KEY_W - 14)
            else:
                p.setBrush(QColor(236, 238, 248))
                p.setPen(QPen(QColor(120, 125, 150), 1))
            p.drawRoundedRect(r, 3, 3)
            if pitch in self.live:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.GOOD))
                p.drawRoundedRect(r, 3, 3)
            if pc == key.root:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(T.GOLD))
                p.drawRoundedRect(QRectF(KEY_W - 16, y + 3, 11, ROW_H - 6), 3, 3)
            if pc in scale or pc == key.root:
                p.setPen(QColor(20, 22, 40) if pc not in BLACK else QColor(210, 214, 240))
                label = pitch_name(pitch, flats) if pc == key.root else note_name(pitch, flats)
                p.drawText(QRectF(6, y, KEY_W - 22, ROW_H), Qt.AlignVCenter | Qt.AlignLeft, label)
        p.restore()

"""On-screen piano: multi-touch, mouse glide, lights up keys you should play."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QEventPoint
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from . import theme as T

_WHITE = (0, 2, 4, 5, 7, 9, 11)
_NAMES = ("C", "D", "E", "F", "G", "A", "B")
HAND_COLORS = {"R": "#ffc83d", "L": "#45d4ff", "": "#b9a4ff"}


def is_black(p: int) -> bool:
    return p % 12 in (1, 3, 6, 8, 10)


class PianoKeys(QWidget):
    noteOn = Signal(int, int)       # pitch, velocity
    noteOff = Signal(int)

    def __init__(self, lo: int = 48, hi: int = 84, parent=None):
        super().__init__(parent)
        self.lo, self.hi = lo, hi            # inclusive visible range (snapped to white keys)
        self.setAttribute(Qt.WA_AcceptTouchEvents, True)
        self.setMouseTracking(False)
        self.setMinimumHeight(90)
        self.targets: dict[int, str] = {}      # pitch -> hand ('R','L','')   (keys to strike now)
        self.upcoming: dict[int, str] = {}     # softer hint of what's next
        self.down: dict[int, int] = {}         # pitch -> source count (touch ids / mouse / midi)
        self.scale_pcs: set[int] = set()
        self.show_names = True
        self.hit_flash: dict[int, QColor] = {}
        self._touch: dict[int, int] = {}       # touch id -> pitch
        self._mouse: int | None = None
        self.interactive = True

    # ------------------------------------------------------------------ range
    def set_range(self, lo: int, hi: int):
        while is_black(lo):
            lo -= 1
        while is_black(hi):
            hi += 1
        self.lo, self.hi = max(21, lo), min(108, hi)
        self.update()

    def shift_octaves(self, n: int):
        span = self.hi - self.lo
        lo = max(21, min(108 - span, self.lo + 12 * n))
        self.set_range(lo, lo + span)

    def ensure_visible(self, pitch: int):
        if pitch < self.lo or pitch > self.hi:
            span = self.hi - self.lo
            lo = max(21, min(108 - span, pitch - span // 2))
            lo -= lo % 12 if lo % 12 != 0 else 0
            self.set_range(lo, lo + span)

    def fit_octaves(self, n_octaves: float):
        span = int(round(n_octaves * 12))
        lo = self.lo - (self.lo % 12)
        self.set_range(lo, min(108, lo + span))

    # ------------------------------------------------------------------ state
    def set_targets(self, now: dict[int, str], upcoming: dict[int, str] | None = None):
        if now != self.targets or (upcoming or {}) != self.upcoming:
            self.targets, self.upcoming = dict(now), dict(upcoming or {})
            self.update()

    def set_pressed(self, pitch: int, on: bool):
        c = self.down.get(pitch, 0) + (1 if on else -1)
        if c <= 0:
            self.down.pop(pitch, None)
        else:
            self.down[pitch] = c
        self.update()

    def clear_pressed(self):
        self.down.clear()
        self.update()

    # --------------------------------------------------------------- geometry
    def _white_keys(self) -> list[int]:
        return [p for p in range(self.lo, self.hi + 1) if not is_black(p)]

    def _layout(self):
        whites = self._white_keys()
        n = max(1, len(whites))
        w = self.width() / n
        h = self.height()
        rects: dict[int, QRectF] = {}
        for i, p in enumerate(whites):
            rects[p] = QRectF(i * w, 0, w, h)
        bw, bh = w * 0.6, h * 0.62
        blacks: dict[int, QRectF] = {}
        for p in range(self.lo, self.hi + 1):
            if is_black(p) and p - 1 in rects:
                x = rects[p - 1].right() - bw / 2
                blacks[p] = QRectF(x, 0, bw, bh)
        return rects, blacks

    def pitch_at(self, pt: QPointF) -> tuple[int, int] | None:
        rects, blacks = self._layout()
        for p, r in blacks.items():
            if r.contains(pt):
                return p, int(max(50, min(120, 70 + 60 * pt.y() / r.height())))
        for p, r in rects.items():
            if r.contains(pt):
                return p, int(max(50, min(120, 62 + 62 * pt.y() / r.height())))
        return None

    # ----------------------------------------------------------------- paint
    def paintEvent(self, _):
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        rects, blacks = self._layout()
        f = QFont(self.font())
        f.setPixelSize(max(9, int(self.width() / max(1, len(rects)) * 0.34)))
        g.setFont(f)
        for p, r in rects.items():
            col = QColor("#f4f4fb")
            hand = self.targets.get(p)
            if p in self.down:
                col = QColor(T.ACCENT2)
            elif hand is not None:
                col = QColor(HAND_COLORS.get(hand, HAND_COLORS[""]))
            elif p in self.upcoming:
                col = QColor(HAND_COLORS.get(self.upcoming[p], HAND_COLORS[""])).lighter(170)
                col.setAlpha(190)
            g.setPen(QPen(QColor("#9096b3"), 1))
            g.setBrush(col)
            g.drawRoundedRect(r.adjusted(0.5, -8, -0.5, -1), 6, 6)
            if p % 12 == 0 or (self.show_names and r.width() > 26):
                g.setPen(QColor("#4a4f6b"))
                nm = _NAMES[_WHITE.index(p % 12)] + (str(p // 12 - 1) if p % 12 == 0 else "")
                g.drawText(r.adjusted(0, 0, 0, -6), Qt.AlignHCenter | Qt.AlignBottom, nm)
            if self.scale_pcs and p % 12 in self.scale_pcs and p not in self.targets and p not in self.down:
                g.setPen(Qt.NoPen)
                g.setBrush(QColor(T.ACCENT).lighter(140))
                g.drawEllipse(QPointF(r.center().x(), r.bottom() - r.width() * 0.62), 3, 3)
        for p, r in blacks.items():
            col = QColor("#1a1c28")
            hand = self.targets.get(p)
            if p in self.down:
                col = QColor(T.ACCENT2).darker(120)
            elif hand is not None:
                col = QColor(HAND_COLORS.get(hand, HAND_COLORS[""])).darker(115)
            elif p in self.upcoming:
                col = QColor(HAND_COLORS.get(self.upcoming[p], HAND_COLORS[""])).darker(210)
            g.setPen(QPen(QColor("#05060a"), 1))
            g.setBrush(col)
            g.drawRoundedRect(r.adjusted(0, -8, 0, 0), 4, 4)
        g.end()

    # ---------------------------------------------------------------- input
    def _press(self, pitch: int, vel: int):
        self.set_pressed(pitch, True)
        self.noteOn.emit(pitch, vel)

    def _release(self, pitch: int):
        self.set_pressed(pitch, False)
        self.noteOff.emit(pitch)

    def mousePressEvent(self, e):
        if not self.interactive or self._touch:
            return
        hit = self.pitch_at(e.position())
        if hit:
            self._mouse = hit[0]
            self._press(*hit)

    def mouseMoveEvent(self, e):
        if self._mouse is None:
            return
        hit = self.pitch_at(e.position())
        if hit and hit[0] != self._mouse:
            self._release(self._mouse)
            self._mouse = hit[0]
            self._press(*hit)

    def mouseReleaseEvent(self, e):
        if self._mouse is not None:
            self._release(self._mouse)
            self._mouse = None

    def event(self, e):
        t = e.type()
        if t in (QEvent.TouchBegin, QEvent.TouchUpdate, QEvent.TouchEnd, QEvent.TouchCancel):
            if self.interactive:
                self._touch_event(e)
            e.accept()
            return True
        return super().event(e)

    def _touch_event(self, e):
        seen = set()
        for tp in e.points():
            tid = tp.id()
            st = tp.state()
            if st == QEventPoint.State.Released:
                p = self._touch.pop(tid, None)
                if p is not None:
                    self._release(p)
                continue
            seen.add(tid)
            hit = self.pitch_at(tp.position())
            cur = self._touch.get(tid)
            if hit is None:
                continue
            if cur is None:
                self._touch[tid] = hit[0]
                self._press(*hit)
            elif cur != hit[0]:                # finger glided onto the next key
                self._release(cur)
                self._touch[tid] = hit[0]
                self._press(*hit)
        if e.type() in (QEvent.TouchEnd, QEvent.TouchCancel):
            for tid, p in list(self._touch.items()):
                self._release(p)
            self._touch.clear()


class ScreenKeys(QWidget):
    """PianoKeys with scroll arrows – the on-screen keyboard used when composing."""
    noteOn = Signal(int, int)
    noteOff = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QHBoxLayout, QPushButton
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        self.keys = PianoKeys(48, 83)
        self.keys.setFixedHeight(112)
        self.left = QPushButton("◀")
        self.right = QPushButton("▶")
        for b, d in ((self.left, -1), (self.right, 1)):
            b.setFixedWidth(44)
            b.setToolTip("Scroll the keyboard by an octave")
            b.clicked.connect(lambda _=False, d=d: self.keys.shift_octaves(d))
        h.addWidget(self.left)
        h.addWidget(self.keys, 1)
        h.addWidget(self.right)
        self.keys.noteOn.connect(self.noteOn)
        self.keys.noteOff.connect(self.noteOff)

    def set_touch(self, on: bool):
        self.keys.setFixedHeight(150 if on else 112)
        for b in (self.left, self.right):
            b.setFixedWidth(60 if on else 44)

"""Confetti, big celebration banners and small achievement toasts."""
from __future__ import annotations

import math
import random
import time

from PySide6.QtCore import QEvent, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from . import theme as T

_COLORS = ["#ff5d73", "#ffc83d", "#2fe0b0", "#8b6cff", "#5b8cff", "#ff8fd8", "#ffffff"]


class Overlay(QWidget):
    """Transparent layer on top of the main window; never steals the mouse."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        parent.installEventFilter(self)
        self.particles: list[dict] = []
        self.banner_data: dict | None = None
        self.toasts: list[dict] = []
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._step)
        self._last = time.monotonic()
        self.resize(parent.size())
        self.raise_()
        self.show()

    def eventFilter(self, obj, ev):
        if obj is self.parent() and ev.type() in (QEvent.Resize, QEvent.Show):
            self.resize(obj.size())
            self.raise_()
        return False

    # ---------------------------------------------------------------- API
    def confetti(self, n: int = 220):
        w, h = self.width(), self.height()
        for i in range(n):
            side = i % 3
            if side == 0:       # from the top
                x, y, vx, vy = random.uniform(0, w), random.uniform(-h * 0.3, 0), random.uniform(-80, 80), random.uniform(80, 260)
            else:               # cannons from the bottom corners
                x = 0 if side == 1 else w
                y = h
                ang = random.uniform(math.radians(55), math.radians(80))
                sp = random.uniform(700, 1250)
                vx = math.cos(ang) * sp * (1 if side == 1 else -1)
                vy = -math.sin(ang) * sp
            self.particles.append(dict(x=x, y=y, vx=vx, vy=vy, rot=random.uniform(0, 6.28), vr=random.uniform(-9, 9),
                                       size=random.uniform(6, 13), color=QColor(random.choice(_COLORS)),
                                       life=random.uniform(2.6, 4.4), age=0.0, shape=random.choice((0, 1, 2))))
        self._start()

    def banner(self, title: str, subtitle: str = "", stars: int = 0, seconds: float = 4.2):
        self.banner_data = dict(title=title, subtitle=subtitle, stars=stars, age=0.0, life=seconds)
        self._start()

    def toast(self, text: str, seconds: float = 3.6):
        if any(t["text"] == text for t in self.toasts):
            return
        self.toasts.append(dict(text=text, age=0.0, life=seconds))
        self.toasts = self.toasts[-3:]
        self._start()

    # ------------------------------------------------------------ engine
    def _start(self):
        self._last = time.monotonic()
        if not self.timer.isActive():
            self.timer.start(16)
        self.raise_()

    def _step(self):
        now = time.monotonic()
        dt = min(0.05, now - self._last)
        self._last = now
        for p in self.particles:
            p["age"] += dt
            p["vy"] += 620 * dt
            p["vx"] *= (1 - 0.9 * dt)
            p["vy"] *= (1 - 0.35 * dt)
            p["x"] += p["vx"] * dt
            p["y"] += p["vy"] * dt
            p["rot"] += p["vr"] * dt
        self.particles = [p for p in self.particles if p["age"] < p["life"] and p["y"] < self.height() + 40]
        if self.banner_data:
            self.banner_data["age"] += dt
            if self.banner_data["age"] > self.banner_data["life"]:
                self.banner_data = None
        for t in self.toasts:
            t["age"] += dt
        self.toasts = [t for t in self.toasts if t["age"] < t["life"]]
        if not (self.particles or self.banner_data or self.toasts):
            self.timer.stop()
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        for q in self.particles:
            fade = 1.0 if q["age"] < q["life"] - 0.6 else max(0.0, (q["life"] - q["age"]) / 0.6)
            c = QColor(q["color"])
            c.setAlphaF(fade)
            p.save()
            p.translate(q["x"], q["y"])
            p.rotate(math.degrees(q["rot"]))
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            s = q["size"]
            if q["shape"] == 0:
                p.drawRect(QRectF(-s / 2, -s / 4, s, s / 2))
            elif q["shape"] == 1:
                p.drawEllipse(QRectF(-s / 3, -s / 3, s * 0.66, s * 0.66))
            else:
                path = QPainterPath()
                path.moveTo(0, -s / 2)
                path.lineTo(s / 2, s / 2)
                path.lineTo(-s / 2, s / 2)
                path.closeSubpath()
                p.drawPath(path)
            p.restore()
        self._paint_banner(p)
        self._paint_toasts(p)
        p.end()

    def _paint_banner(self, p: QPainter):
        b = self.banner_data
        if not b:
            return
        a, life = b["age"], b["life"]
        alpha = min(1.0, a / 0.3) * min(1.0, (life - a) / 0.5)
        pop = 1.0 + 0.08 * math.exp(-a * 5) * math.sin(a * 18)
        w = min(self.width() - 60, 640)
        h = 170 if b["stars"] else 140
        cx, cy = self.width() / 2, self.height() * 0.36
        p.save()
        p.translate(cx, cy)
        p.scale(pop, pop)
        p.setOpacity(max(0.0, alpha))
        r = QRectF(-w / 2, -h / 2, w, h)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor(T.ACCENT))
        g.setColorAt(1, QColor("#3f7bff"))
        path = QPainterPath()
        path.addRoundedRect(r, 26, 26)
        p.fillPath(path, QBrush(g))
        p.setPen(QPen(QColor(255, 255, 255, 120), 2))
        p.drawPath(path)
        f = QFont(self.font())
        f.setPixelSize(30)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("white"))
        p.drawText(QRectF(-w / 2 + 20, -h / 2 + 14, w - 40, 60), Qt.AlignCenter | Qt.TextWordWrap, b["title"])
        f.setPixelSize(15)
        f.setBold(False)
        p.setFont(f)
        p.setPen(QColor(255, 255, 255, 235))
        p.drawText(QRectF(-w / 2 + 24, -h / 2 + 72, w - 48, 52), Qt.AlignCenter | Qt.TextWordWrap, b["subtitle"])
        if b["stars"]:
            f.setPixelSize(26)
            p.setFont(f)
            p.setPen(QColor(T.GOLD))
            s = "★" * b["stars"] + "☆" * (5 - b["stars"])
            p.drawText(QRectF(-w / 2, h / 2 - 48, w, 40), Qt.AlignCenter, s)
        p.restore()

    def _paint_toasts(self, p: QPainter):
        f = QFont(self.font())
        f.setPixelSize(14)
        f.setBold(True)
        p.setFont(f)
        y = self.height() - 70
        for t in reversed(self.toasts):
            a, life = t["age"], t["life"]
            alpha = min(1.0, a / 0.25) * min(1.0, (life - a) / 0.4)
            slide = (1 - min(1.0, a / 0.25)) * 30
            text = "🏅  " + t["text"]
            fm = p.fontMetrics()
            w = fm.horizontalAdvance(text) + 36
            r = QRectF(24 - slide, y - 36, w, 40)
            p.setOpacity(max(0.0, alpha))
            path = QPainterPath()
            path.addRoundedRect(r, 20, 20)
            p.fillPath(path, QColor(32, 36, 60, 245))
            p.setPen(QPen(QColor(T.ACCENT2), 2))
            p.drawPath(path)
            p.setPen(QColor("white"))
            p.drawText(r, Qt.AlignCenter, text)
            y -= 50
        p.setOpacity(1.0)

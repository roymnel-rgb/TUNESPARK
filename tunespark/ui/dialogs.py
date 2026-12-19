"""Instrument picker, welcome screen and the 'song card'."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QPushButton, QSlider, QVBoxLayout, QWidget, QGridLayout)

from .. import instruments as I
from .. import synth
from ..model import Project, TRACK_LABELS


def _slider(minv=0, maxv=100, val=50) -> QSlider:
    s = QSlider(Qt.Horizontal)
    s.setRange(minv, maxv)
    s.setValue(val)
    return s


class InstrumentPicker(QDialog):
    """Browse sounds by family, hear each one as you click it."""

    def __init__(self, parent, project: Project, track: str, engine):
        super().__init__(parent)
        self.project, self.track, self.engine = project, track, engine
        ts = project.tracks[track]
        self.setWindowTitle(f"Choose a sound for: {TRACK_LABELS[track]}")
        self.resize(760, 560)
        self.selected = ts.instrument
        lay = QVBoxLayout(self)
        intro = QLabel("Click a sound to hear it. The three sliders shape any sound: "
                       "<b>Brightness</b> (dull ↔ sparkly), <b>Movement</b> (still ↔ shimmering) "
                       "and <b>Space</b> (dry ↔ big hall).")
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        lay.addWidget(intro)
        row = QHBoxLayout()
        self.cats = QListWidget()
        self.cats.setMaximumWidth(210)
        self.items = QListWidget()
        row.addWidget(self.cats)
        row.addWidget(self.items, 1)
        lay.addLayout(row, 1)
        for name, emoji, desc in I.CATEGORIES:
            if (track == "drums") != (name == "Drums"):
                continue
            it = QListWidgetItem(f"{emoji}  {name}")
            it.setData(Qt.UserRole, name)
            it.setToolTip(desc)
            self.cats.addItem(it)
        grid = QGridLayout()
        self.sl = {}
        init = {"brightness": ts.brightness, "movement": ts.movement,
                "space": ts.space if ts.space is not None else I.get(ts.instrument)["space"]}
        for i, (k, label) in enumerate((("brightness", "Brightness"), ("movement", "Movement"), ("space", "Space"))):
            grid.addWidget(QLabel(label), 0, i * 2)
            self.sl[k] = _slider(0, 100, int(init[k] * 100))
            self.sl[k].setMinimumWidth(120)
            grid.addWidget(self.sl[k], 0, i * 2 + 1)
        lay.addLayout(grid)
        btns = QHBoxLayout()
        self.listen = QPushButton("▶  Hear it")
        ok = QPushButton("Use this sound")
        ok.setObjectName("primary")
        cancel = QPushButton("Cancel")
        btns.addWidget(self.listen)
        btns.addStretch(1)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        lay.addLayout(btns)
        self.cats.currentItemChanged.connect(self._fill)
        self.items.currentItemChanged.connect(self._chosen)
        self.listen.clicked.connect(self._audition)
        for s in self.sl.values():
            s.sliderReleased.connect(self._audition)
        ok.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        # open on the current instrument's family
        cur = I.get(ts.instrument)["cat"]
        for i in range(self.cats.count()):
            if self.cats.item(i).data(Qt.UserRole) == cur:
                self.cats.setCurrentRow(i)
        if self.cats.currentRow() < 0:
            self.cats.setCurrentRow(0)
        self._select_current()

    def _fill(self, item, _prev=None):
        if not item:
            return
        cat = item.data(Qt.UserRole)
        self.items.blockSignals(True)
        self.items.clear()
        for ins in I.by_category(cat):
            it = QListWidgetItem(f"{ins['name']}\n{ins['desc']}")
            it.setData(Qt.UserRole, ins["id"])
            self.items.addItem(it)
        self.items.blockSignals(False)
        self._select_current()

    def _select_current(self):
        for i in range(self.items.count()):
            if self.items.item(i).data(Qt.UserRole) == self.selected:
                self.items.blockSignals(True)
                self.items.setCurrentRow(i)
                self.items.blockSignals(False)

    def _chosen(self, item, _prev=None):
        if not item:
            return
        self.selected = item.data(Qt.UserRole)
        self.sl["space"].setValue(int(I.get(self.selected)["space"] * 100))
        self._audition()

    def _audition(self):
        audio = synth.preview_instrument(self.selected, self.sl["brightness"].value() / 100,
                                         self.sl["movement"].value() / 100, self.sl["space"].value() / 100)
        self.engine.preview(audio)

    def result_values(self):
        return (self.selected, self.sl["brightness"].value() / 100, self.sl["movement"].value() / 100,
                self.sl["space"].value() / 100)


class WelcomeDialog(QDialog):
    START, EXAMPLE = 1, 2

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Welcome to TuneSpark")
        self.setMinimumWidth(640)
        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        t = QLabel("Welcome to TuneSpark ✨")
        t.setObjectName("big")
        lay.addWidget(t)
        s = QLabel("You're about to write a real song. No music lessons needed – I'll be your co-writer.")
        s.setObjectName("muted")
        s.setWordWrap(True)
        lay.addWidget(s)
        steps = [
            ("1", "Set the mood", "Pick a key and a speed (or just keep the defaults)."),
            ("2", "Draw your tune", "Click the grid to place notes. Every note you can click is a ‘safe’ one."),
            ("3", "Add chords", "One button builds chords that fit your tune. Then pick a style."),
            ("4", "Pick your band", "Choose a vibe and sounds: synths, pianos, strings, drums and more."),
            ("5", "Share it", "Save as MP3 or a MIDI file for any music program."),
            ("🎼", "Play along", "Open a MIDI file and the keys light up. Or scan sheet music, chord charts, even audio (Import menu)."),
        ]
        for n, head, body in steps:
            f = QFrame()
            f.setObjectName("card")
            h = QHBoxLayout(f)
            b = QLabel(n)
            b.setObjectName("h1")
            b.setFixedWidth(34)
            h.addWidget(b)
            v = QVBoxLayout()
            a = QLabel(f"<b>{head}</b>")
            c = QLabel(body)
            c.setObjectName("muted")
            c.setWordWrap(True)
            v.addWidget(a)
            v.addWidget(c)
            h.addLayout(v, 1)
            lay.addWidget(f)
        row = QHBoxLayout()
        ex = QPushButton("Show me with an example tune")
        go = QPushButton("Let's write my song  →")
        go.setObjectName("primary")
        row.addWidget(ex)
        row.addStretch(1)
        row.addWidget(go)
        lay.addLayout(row)
        self.choice = self.START
        ex.clicked.connect(lambda: (setattr(self, "choice", self.EXAMPLE), self.accept()))
        go.clicked.connect(self.accept)


class SongCard(QDialog):
    def __init__(self, parent, project: Project, stars: int, badges: list[str], headline: str):
        super().__init__(parent)
        self.setWindowTitle("Your song")
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        t = QLabel(f"🎵 {project.title}")
        t.setObjectName("big")
        t.setWordWrap(True)
        lay.addWidget(t)
        st = QLabel("★" * stars + "☆" * (5 - stars) + f"   {headline}")
        st.setStyleSheet("color:#ffc83d; font-size:16px; font-weight:700;")
        st.setWordWrap(True)
        lay.addWidget(st)
        mins = int(project.seconds // 60)
        secs = int(project.seconds % 60)
        facts = QLabel(
            f"<table cellspacing=8>"
            f"<tr><td>Key</td><td><b>{project.key.label}</b></td></tr>"
            f"<tr><td>Tempo</td><td><b>{project.bpm} BPM</b></td></tr>"
            f"<tr><td>Length</td><td><b>{project.bars} bars ({mins}:{secs:02d})</b></td></tr>"
            f"<tr><td>Notes you wrote</td><td><b>{len(project.notes)}</b></td></tr>"
            f"<tr><td>Chords</td><td><b>{len(project.chords)}</b></td></tr></table>")
        lay.addWidget(facts)
        if badges:
            lay.addWidget(QLabel("<b>Badges earned</b>"))
            bl = QLabel("   ".join(f"🏅 {b}" for b in badges))
            bl.setWordWrap(True)
            lay.addWidget(bl)
        ok = QPushButton("Keep creating")
        ok.setObjectName("primary")
        ok.clicked.connect(self.accept)
        lay.addWidget(ok)

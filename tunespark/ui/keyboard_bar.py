"""The 🎹 panel under the piano roll: pick your keyboard and how you want to play."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton,
                               QSpinBox, QVBoxLayout, QWidget)

from . import theme as T

MODES = (("note", "🎹  Note by note", "Press a key and the note lands on the grid. Take your time!"),
         ("record", "⏺  Record live", "Play the tune in real time, with a count-in and the band."),
         ("chords", "🎼  Pick chords", "Hold a chord on your keyboard and I'll lock it in."))
LENGTHS = (("Quarter note", 1.0), ("Eighth note", 0.5), ("Half note", 2.0), ("Dotted quarter", 1.5),
           ("Whole note", 4.0), ("Auto – as long as I hold the key", -1.0))
SNAPS = (("Eighth notes", 0.5), ("Sixteenth notes", 0.25), ("Quarter notes", 1.0), ("Off (keep it loose)", 0.0))


def _muted(text: str) -> QLabel:
    l = QLabel(text)
    l.setWordWrap(True)
    l.setStyleSheet(f"color:{T.MUTED};font-size:11px;")
    return l


class KeyboardBar(QFrame):
    modeChanged = Signal(str)
    recordToggled = Signal()
    startClicked = Signal()
    undoLastClicked = Signal()
    deviceChosen = Signal(object, bool)      # PortInfo | None, auto
    refreshClicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("panel")
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 8, 12, 8)
        v.setSpacing(6)

        # ---- device row
        self.status = QLabel()
        self.status.setTextFormat(Qt.RichText)
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        self._r1_widgets = []
        r1 = QHBoxLayout()
        self.combo = QComboBox()
        self.combo.setMinimumWidth(200)
        self.combo.activated.connect(self._picked)
        r1.addWidget(self.combo, 1)
        self.refresh_btn = QPushButton("Rescan")
        self.refresh_btn.setToolTip("Look for keyboards again")
        self.refresh_btn.clicked.connect(self.refreshClicked)
        r1.addWidget(self.refresh_btn)
        r1.addSpacing(8)
        self._oct_label = QLabel("Octave")
        r1.addWidget(self._oct_label)
        self.octave_spin = QSpinBox()
        self.octave_spin.setRange(-2, 2)
        self.octave_spin.setPrefix("+")
        self.octave_spin.setToolTip("Shift everything you play up or down by octaves.\n"
                                    "Handy on a small keyboard so you can reach high or low notes.")
        self.octave_spin.valueChanged.connect(lambda v: self.octave_spin.setPrefix("+" if v >= 0 else ""))
        r1.addWidget(self.octave_spin)
        self.hear_cb = QCheckBox("Hear TuneSpark's sound")
        self.hear_cb.setChecked(True)
        self.hear_cb.setToolTip("Play your keys through the instrument you picked for 'Your Tune'.\n"
                                "Turn off if you'd rather hear your keyboard's own speakers (no delay).")
        r1.addWidget(self.hear_cb)
        v.addLayout(r1)
        self._r1_widgets = [self.status, self.combo, self.refresh_btn, self._oct_label, self.octave_spin, self.hear_cb]
        self.simple = False

        # ---- mode row
        r2 = QHBoxLayout()
        self.mode_group = QButtonGroup(self)
        self.mode_btns: dict[str, QPushButton] = {}
        for key, text, tip in MODES:
            b = QPushButton(text)
            b.setObjectName("tool")
            b.setCheckable(True)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, k=key: self.set_mode(k, emit=True))
            self.mode_group.addButton(b)
            self.mode_btns[key] = b
            r2.addWidget(b)
        r2.addStretch(1)
        self.live_chord = QLabel("")
        self.live_chord.setStyleSheet(f"color:{T.GOLD};font-weight:800;font-size:15px;")
        r2.addWidget(self.live_chord)
        v.addLayout(r2)

        # ---- per-mode options
        self.pages = [self._page_note(), self._page_record(), self._page_chords()]
        for pg in self.pages:                      # show/hide (a stacked widget would reserve the tallest page's height)
            v.addWidget(pg)
        self.mode = "note"
        self.mode_btns["note"].setChecked(True)
        self.set_mode("note")
        self.set_device(None, [], True, "")

    # ------------------------------------------------------------ pages
    def _page_note(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(QLabel("Note length"))
        self.length_combo = QComboBox()
        for t, val in LENGTHS:
            self.length_combo.addItem(t, val)
        h.addWidget(self.length_combo)
        start = QPushButton("⏮ Start")
        start.setToolTip("Move the gold cursor back to the beginning")
        start.clicked.connect(self.startClicked)
        h.addWidget(start)
        undo = QPushButton("⌫ Undo last note")
        undo.clicked.connect(self.undoLastClicked)
        h.addWidget(undo)
        h.addWidget(_muted("Sustain pedal = rest.  Click the ruler to move the cursor."), 1)
        return w

    def _page_record(self) -> QWidget:
        w = QWidget()
        g = QVBoxLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(4)
        h = QHBoxLayout()
        self.rec_btn = QPushButton("⏺  Record")
        self.rec_btn.setCursor(Qt.PointingHandCursor)
        self.rec_btn.setMinimumWidth(130)
        self.rec_btn.setStyleSheet(
            f"QPushButton{{background:{T.DANGER};color:white;font-weight:800;border:none;border-radius:16px;"
            "padding:7px 18px;font-size:14px;}"
            "QPushButton:hover{background:#ff7a8d;}QPushButton:disabled{background:#5a3a44;color:#aaa;}")
        self.rec_btn.clicked.connect(self.recordToggled)
        h.addWidget(self.rec_btn)
        self.count_cb = QCheckBox("Count-in")
        self.count_cb.setChecked(True)
        self.metro_cb = QCheckBox("Metronome")
        self.metro_cb.setChecked(True)
        self.band_cb = QCheckBox("Play the band along")
        self.band_cb.setChecked(True)
        for c in (self.count_cb, self.metro_cb, self.band_cb):
            h.addWidget(c)
        h.addStretch(1)
        g.addLayout(h)
        h2 = QHBoxLayout()
        h2.addWidget(QLabel("Tidy timing to"))
        self.snap_combo = QComboBox()
        for t, val in SNAPS:
            self.snap_combo.addItem(t, val)
        h2.addWidget(self.snap_combo)
        h2.addSpacing(10)
        h2.addWidget(QLabel("Sound delay"))
        self.nudge_spin = QSpinBox()
        self.nudge_spin.setRange(0, 400)
        self.nudge_spin.setSingleStep(10)
        self.nudge_spin.setValue(80)
        self.nudge_spin.setSuffix(" ms")
        self.nudge_spin.setToolTip("How long sound takes to reach your ears on this computer.\n"
                                   "If your recorded notes land slightly late, raise it; too early, lower it.")
        h2.addWidget(self.nudge_spin)
        h2.addWidget(_muted("Record over a part of your tune to replace just that part."), 1)
        g.addLayout(h2)
        self.rec_status = QLabel("")
        self.rec_status.setStyleSheet(f"color:{T.DANGER};font-weight:700;")
        self.rec_status.hide()
        g.addWidget(self.rec_status)
        return w

    def _page_chords(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(_muted("Hold a chord on your keyboard, then let go. I name it and lock it in "
                           "for the bar under the gold cursor, then move on to the next bar."), 1)
        start = QPushButton("⏮ Start")
        start.clicked.connect(self.startClicked)
        h.addWidget(start)
        return w

    # ------------------------------------------------------------ properties
    @property
    def octave(self) -> int:
        return self.octave_spin.value()

    @property
    def hear(self) -> bool:
        return self.hear_cb.isChecked()

    @property
    def length(self) -> float | None:
        v = self.length_combo.currentData()
        return None if v is not None and v < 0 else v

    @property
    def snap(self) -> float | None:
        v = self.snap_combo.currentData()
        return v or None

    @property
    def count_in(self) -> bool:
        return self.count_cb.isChecked()

    @property
    def metronome(self) -> bool:
        return self.metro_cb.isChecked()

    @property
    def with_band(self) -> bool:
        return self.band_cb.isChecked() and self.band_cb.isEnabled()

    @property
    def nudge_ms(self) -> int:
        return self.nudge_spin.value()

    # ------------------------------------------------------------ state
    def set_mode(self, mode: str, emit: bool = False):
        self.mode = mode
        self.mode_btns[mode].setChecked(True)
        idx = [m[0] for m in MODES].index(mode)
        for i, pg in enumerate(self.pages):
            pg.setVisible(i == idx)
        if emit:
            self.modeChanged.emit(mode)

    def set_recording(self, on: bool):
        self.rec_btn.setText("■  Stop" if on else "⏺  Record")
        for w in (self.count_cb, self.metro_cb, self.band_cb, self.snap_combo, self.nudge_spin, self.octave_spin,
                  *self.mode_btns.values()):
            w.setEnabled(not on)
        if not on:
            self.set_rec_text("")
            self.band_cb.setEnabled(self._band_ok)

    _band_ok = True

    def set_band_available(self, ok: bool):
        self._band_ok = ok
        self.band_cb.setEnabled(ok)
        self.band_cb.setToolTip("" if ok else "Add chords in step 3 and the band can play along while you record.")

    def set_rec_text(self, text: str):
        self.rec_status.setText(text)
        self.rec_status.setVisible(bool(text))

    def set_simple(self, on: bool):
        """Only the on-screen piano is in use: hide the MIDI-device row to save height."""
        self.simple = on
        for w in self._r1_widgets:
            w.setVisible(not on)

    def set_live_chord(self, text: str):
        self.live_chord.setText(text)

    def set_device(self, port, ports: list, auto: bool, problem: str):
        """Refresh the status line and the device menu."""
        if problem:
            short = "No MIDI keyboard connection on this device – the 🎹 On-screen keys still work."
            self.status.setText(f"<span style='color:{T.WARN}'>⚠ {short}</span>")
            self.status.setToolTip(problem)
            self.combo.setEnabled(False)
            self.refresh_btn.setEnabled(False)
            return
        self.combo.setEnabled(True)
        self.refresh_btn.setEnabled(True)
        self.combo.blockSignals(True)
        self.combo.clear()
        self.combo.addItem("Find my keyboard automatically", ("auto", None))
        for p in ports:
            self.combo.addItem(p.label, ("port", p))
        self.combo.addItem("Don't use a keyboard", ("off", None))
        if not auto:
            self.combo.setCurrentIndex(self.combo.count() - 1)
        elif port is not None:
            for i in range(self.combo.count()):
                d = self.combo.itemData(i)
                if d[0] == "port" and d[1].id == port.id:
                    self.combo.setCurrentIndex(i)
        else:
            self.combo.setCurrentIndex(0)
        self.combo.blockSignals(False)
        if port is not None:
            self.status.setText(f"<span style='color:{T.GOOD}'>●</span> <b>Connected:</b> {port.label}")
        elif not auto:
            self.status.setText(f"<span style='color:{T.MUTED}'>○ Keyboard input is off.</span>")
        else:
            self.status.setText(f"<span style='color:{T.MUTED}'>○ No keyboard found.</span> "
                                "Plug it into the computer with a USB cable and switch it on.")

    def _picked(self, i: int):
        kind, port = self.combo.itemData(i)
        if kind == "auto":
            self.deviceChosen.emit(None, True)
        elif kind == "off":
            self.deviceChosen.emit(None, False)
        else:
            self.deviceChosen.emit(port, True)

    # ------------------------------------------------------------ persistence
    def state(self) -> dict:
        return {"mode": self.mode, "octave": self.octave, "hear": self.hear,
                "length": self.length_combo.currentIndex(), "snap": self.snap_combo.currentIndex(),
                "count_in": self.count_in, "metronome": self.metronome, "band": self.band_cb.isChecked(),
                "nudge": self.nudge_ms}

    def restore(self, d: dict):
        def num(k, default):
            try:
                return int(d.get(k, default))
            except (TypeError, ValueError):
                return default
        def flag(k, default):
            v = d.get(k, default)
            return v if isinstance(v, bool) else str(v).lower() == "true"
        self.octave_spin.setValue(max(-2, min(2, num("octave", 0))))
        self.hear_cb.setChecked(flag("hear", True))
        self.length_combo.setCurrentIndex(max(0, min(self.length_combo.count() - 1, num("length", 0))))
        self.snap_combo.setCurrentIndex(max(0, min(self.snap_combo.count() - 1, num("snap", 0))))
        self.count_cb.setChecked(flag("count_in", True))
        self.metro_cb.setChecked(flag("metronome", True))
        self.band_cb.setChecked(flag("band", True))
        self.nudge_spin.setValue(max(0, min(400, num("nudge", 80))))
        mode = d.get("mode", "note")
        self.set_mode(mode if mode in self.mode_btns else "note")

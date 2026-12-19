"""TuneSpark main window: five friendly steps around one drawing board."""
from __future__ import annotations

import re
import time
from pathlib import Path

from PySide6.QtCore import QSettings, QStandardPaths, QThread, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QProgressBar,
                               QPushButton, QScrollArea, QSlider, QSplitter, QStackedWidget, QVBoxLayout, QWidget)

from .. import analysis, audio_export, chords as chordlib, ideas, instruments as I, metronome, midi_export, synth, takes
from ..midi_in import MidiManager
from ..model import Project, TRACKS, TRACK_LABELS
from ..player import AudioEngine, RenderThread
from ..theory import NOTE_SHARP, detect_key
from . import theme as T
from .celebrate import Overlay
from .dialogs import InstrumentPicker, SongCard, WelcomeDialog
from . import touch
from .keyboard_bar import KeyboardBar
from .learn import LearnPage
from .piano_keys import ScreenKeys
from .roll import PianoRoll

STEPS = [("1", "Set the mood"), ("2", "Draw your tune"), ("3", "Add chords"), ("4", "Pick your band"), ("5", "Share")]

BADGES = {
    "first_note": ("First Note", "Every song starts with a single note!"),
    "melody_maker": ("Melody Maker", "You wrote 8 notes. That's a real melody!"),
    "key_keeper": ("Key Keeper", "Every note belongs to the key. Smooth!"),
    "finisher": ("Finisher", "Your tune fills the whole song."),
    "fixer": ("Quick Fixer", "You fixed a note like a pro."),
    "theory_pro": ("Rule Follower", "Your tune follows the rules of a real song!"),
    "chords": ("Chord Wizard", "Your tune now has chords."),
    "full_band": ("Band Leader", "You heard your song with a full band!"),
    "sound": ("Sound Designer", "You chose your own sounds."),
    "idea": ("Spark Catcher", "You asked for an idea and ran with it."),
    "exported": ("Published!", "Your song left the building."),
    "keys": ("Live Player", "You played your tune on a real keyboard!"),
}


class _Warmup(QThread):
    """Pre-renders the keyboard's notes so they sound instantly when pressed."""

    def __init__(self, project: Project, parent=None):
        super().__init__(parent)
        self.project = project.clone()

    def run(self):
        for pitch in range(48, 85):
            if self.isInterruptionRequested():
                return
            synth.preview_note(self.project, "melody", pitch, 0.8, 96)

TEMPO_WORDS = [(70, "Slow & dreamy"), (95, "Relaxed"), (120, "Medium"), (150, "Upbeat"), (999, "Fast!")]


def _label(text="", name=None, wrap=True) -> QLabel:
    l = QLabel(text)
    if name:
        l.setObjectName(name)
    l.setWordWrap(wrap)
    return l


def _safe_name(title: str) -> str:
    s = re.sub(r"[^\w\- ]+", "", title).strip().replace(" ", "_")
    return s or "my_song"


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("TuneSpark", "TuneSpark")
        self.badges: set[str] = set(filter(None, str(self.settings.value("badges", "")).split(",")))
        self.project = Project()
        self.version = 0
        self.audio = None
        self.audio_version = -1
        self.render_thread: RenderThread | None = None
        self._pending_cb: list = []
        self.undo_stack: list[str] = []
        self.redo_stack: list[str] = []
        self.file_path: Path | None = None
        self.flags = {"setup": False, "sounds": False, "exported": False}
        self.report: analysis.Report | None = None
        self.auto_match = True
        self.engine = AudioEngine(self)
        self.engine.positionChanged.connect(self._on_position)
        self.engine.finished.connect(self._on_stopped)
        self.engine.problem.connect(lambda m: self.overlay.toast(m, 7))
        self._last_preview = 0.0
        self.setWindowTitle("TuneSpark")
        self.resize(1400, 860)
        self.setMinimumSize(720, 560)

        self.midi = MidiManager(self)
        self.step = takes.StepEntry()
        self.chordcap = takes.ChordCapture()
        self.rec: dict | None = None
        self._loop_was = False
        self._warm: _Warmup | None = None
        self._warm_sig = None

        self.roll = PianoRoll(self.project)
        self._build_ui()
        self.overlay = Overlay(self)
        self._build_menu()
        self.roll.editStarted.connect(self.push_undo)
        self.roll.edited.connect(self._on_edited)
        self.roll.notePlaced.connect(self._preview_pitch)
        self.roll.chordClicked.connect(self._chord_menu)
        self.roll.seekRequested.connect(self._seek)
        self.roll.gestureCancelled.connect(self._cancel_gesture)
        self.setAcceptDrops(True)

        self.analysis_timer = QTimer(self, singleShot=True, interval=700)
        self.analysis_timer.timeout.connect(self.refresh_report)
        self.rechord_timer = QTimer(self, singleShot=True, interval=500)
        self.rechord_timer.timeout.connect(self._rematch_chords)
        self.live_timer = QTimer(self, singleShot=True, interval=700)
        self.live_timer.timeout.connect(self._refresh_loop_audio)
        self.autosave_timer = QTimer(self, interval=20000)
        self.autosave_timer.timeout.connect(self.autosave)
        self.autosave_timer.start()

        QShortcut(QKeySequence(Qt.Key_Space), self, activated=self.toggle_play)
        self._restore_autosave()
        self._init_midi()
        self.sync_controls()
        self.refresh_all()
        self.go_step(1 if not self.project.notes else 1)
        pref = str(self.settings.value("touch", "auto"))
        self.set_touch(touch.detect_touch() if pref == "auto" else pref == "on", save=False)
        QTimer.singleShot(0, self.roll.fit_zoom)
        if not self.settings.value("welcomed", False, type=bool):
            QTimer.singleShot(250, self.show_welcome)

    # ================================================================ UI
    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        self.mode_stack = QStackedWidget()
        outer.addWidget(self.mode_stack)
        compose = QWidget()
        v = QVBoxLayout(compose)
        v.setContentsMargins(14, 10, 14, 10)
        v.setSpacing(10)

        # ---- top bar
        top = QHBoxLayout()
        logo = _label("✨ TuneSpark", "h2", wrap=False)
        logo.setStyleSheet(f"font-size:20px;font-weight:800;color:{T.ACCENT2};")
        top.addWidget(logo)
        top.addSpacing(18)
        self.step_group = QButtonGroup(self)
        self.step_btns: list[QPushButton] = []
        for i, (n, name) in enumerate(STEPS, start=1):
            b = QPushButton(f"{n}  {name}")
            b.setObjectName("step")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=i: self.go_step(k))
            self.step_group.addButton(b, i)
            self.step_btns.append(b)
            top.addWidget(b)
        top.addStretch(1)
        self.compose_btn = QPushButton("✍️ Compose")
        self.play_along_btn = QPushButton("🎼 Play-along")
        for b, k in ((self.compose_btn, 0), (self.play_along_btn, 1)):
            b.setObjectName("tool")
            b.setCheckable(True)
            b.setToolTip("Write your own song" if k == 0 else "Open a MIDI file, scanned music or a recording and play it on the keyboard")
            b.clicked.connect(lambda _=False, k=k: self.set_mode_page(k))
            top.addWidget(b)
        self.compose_btn.setChecked(True)
        top.addSpacing(12)
        self.progress_label = _label("Song progress", "muted", wrap=False)
        self.progress = QProgressBar()
        self.progress.setRange(0, 5)
        self.progress.setFixedWidth(150)
        self.progress.setTextVisible(False)
        top.addWidget(self.progress_label)
        top.addWidget(self.progress)
        v.addLayout(top)

        # ---- body
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(6)
        lv.addLayout(self._build_roll_toolbar())
        self.kb = KeyboardBar()
        self.kb.hide()
        lv.addWidget(self.kb)
        self.screen_keys = ScreenKeys()
        self.screen_keys.hide()
        self.screen_keys.noteOn.connect(self._screen_on)
        self.screen_keys.noteOff.connect(self._screen_off)
        lv.addWidget(self.roll, 1)
        lv.addWidget(self.screen_keys)
        hint = _label("Click = new note   ·   drag sideways = longer   ·   drag a note = move it   ·   "
                      "right-click = delete   ·   Space = play / stop   ·   Ctrl+wheel = zoom", "muted")
        hint.setStyleSheet(f"color:{T.MUTED};font-size:11px;")
        lv.addWidget(hint)
        split.addWidget(left)

        panel = QFrame()
        panel.setObjectName("panel")
        pv = QVBoxLayout(panel)
        pv.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        pv.addWidget(self.stack)
        for builder in (self._panel_setup, self._panel_tune, self._panel_chords, self._panel_sounds, self._panel_share):
            page = builder()
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setWidget(page)
            sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.stack.addWidget(sc)
        split.addWidget(panel)
        split.setSizes([860, 500])
        split.setStretchFactor(0, 1)
        panel.setMinimumWidth(440)
        panel.setMaximumWidth(560)
        self.split, self.side_panel = split, panel
        v.addWidget(split, 1)
        v.addWidget(self._build_transport())
        self.mode_stack.addWidget(compose)
        wrap = QWidget()
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(14, 10, 14, 10)
        self.learn = LearnPage(self.engine)
        wl.addWidget(self.learn)
        self.mode_stack.addWidget(wrap)
        self.learn.openRequested.connect(self.open_song_file)
        self.learn.editRequested.connect(self._learn_to_project)
        self.learn.exportRequested.connect(self._learn_export)
        self.learn.backRequested.connect(lambda: self.set_mode_page(0))
        self.learn.liveNote.connect(self._learn_live)
        self.learn.problem.connect(lambda m: self.overlay.toast(m, 6))

    def _build_roll_toolbar(self):
        row = QHBoxLayout()
        self.tool_group = QButtonGroup(self)
        for key, text, tip in (("draw", "✏️  Draw", "Click to place notes. Drag sideways to make them longer."),
                               ("doodle", "🖌️  Doodle", "Hold the mouse and scribble a melody. I'll snap it to the grid!"),
                               ("erase", "🧽  Erase", "Click or drag over notes to remove them."),
                               ("pan", "✋  Move view", "Drag to slide the view around (handy on a touch screen).")):
            b = QPushButton(text)
            b.setObjectName("tool")
            b.setCheckable(True)
            b.setToolTip(tip)
            b.setChecked(key == "draw")
            b.clicked.connect(lambda _=False, k=key: self._set_tool(k))
            self.tool_group.addButton(b)
            row.addWidget(b)
        row.addSpacing(10)
        self.magic_cb = QCheckBox("✨ Magic Snap")
        self.magic_cb.setChecked(True)
        self.magic_cb.setToolTip("Only lets you pick notes that belong to the key, so nothing sounds 'wrong'.")
        self.magic_cb.toggled.connect(lambda c: setattr(self.roll, "magic", c))
        row.addWidget(self.magic_cb)
        row.addSpacing(10)
        self.grid_combo = QComboBox()
        for text, val in (("Eighth notes", 0.5), ("Quarter notes", 1.0), ("Sixteenth notes", 0.25)):
            self.grid_combo.addItem(text, val)
        self.grid_combo.setToolTip("Grid: how small a step the notes snap to")
        self.grid_combo.currentIndexChanged.connect(self._on_grid)
        row.addWidget(self.grid_combo)
        self.names_cb = QCheckBox("Names")
        self.names_cb.setChecked(True)
        self.names_cb.toggled.connect(lambda c: (setattr(self.roll, "show_names", c), self.roll.viewport().update()))
        row.addWidget(self.names_cb)
        self.kb_btn = QPushButton("🎹 Keys")
        self.kb_btn.setCheckable(True)
        self.kb_btn.setToolTip("Play your tune on a real MIDI keyboard (Yamaha, Casio, Roland, Korg…)")
        self.kb_btn.toggled.connect(self._toggle_kb_bar)
        row.addSpacing(6)
        row.addWidget(self.kb_btn)
        self.screen_btn = QPushButton("🎹 On-screen")
        self.screen_btn.setCheckable(True)
        self.screen_btn.setToolTip("Play notes with an on-screen piano (mouse or touch). Works with Note by note, Record live and Pick chords.")
        self.screen_btn.toggled.connect(self._toggle_screen_keys)
        row.addWidget(self.screen_btn)
        row.addStretch(1)
        self.zoom_label = QLabel("Zoom")
        row.addWidget(self.zoom_label)
        z = QSlider(Qt.Horizontal)
        z.setRange(20, 110)
        z.setValue(46)
        z.setFixedWidth(80)
        z.valueChanged.connect(self.roll.set_zoom)
        self.roll.zoomChanged.connect(lambda v: (z.blockSignals(True), z.setValue(v), z.blockSignals(False)))
        row.addWidget(z)
        self.undo_btn = QPushButton("↶")
        self.undo_btn.setToolTip("Undo (Ctrl+Z)")
        self.undo_btn.setFixedWidth(40)
        self.undo_btn.clicked.connect(self.undo)
        self.redo_btn = QPushButton("↷")
        self.redo_btn.setToolTip("Redo (Ctrl+Shift+Z)")
        self.redo_btn.setFixedWidth(40)
        self.redo_btn.clicked.connect(self.redo)
        row.addWidget(self.undo_btn)
        row.addWidget(self.redo_btn)
        return row

    def _build_transport(self):
        bar = QFrame()
        bar.setObjectName("panel")
        h = QHBoxLayout(bar)
        h.setContentsMargins(14, 8, 14, 8)
        self.play_btn = QPushButton("▶")
        self.play_btn.setObjectName("play")
        self.play_btn.setToolTip("Play / stop (Space)")
        self.play_btn.clicked.connect(self.toggle_play)
        h.addWidget(self.play_btn)
        self.loop_cb = QCheckBox("Loop")
        self.loop_cb.toggled.connect(lambda c: setattr(self.engine, "loop", c))
        h.addWidget(self.loop_cb)
        self.time_label = _label("0:00 / 0:00", "h2", wrap=False)
        self.time_label.setMinimumWidth(130)
        h.addWidget(self.time_label)
        self.pos_label = _label("Bar 1 · Beat 1", "muted", wrap=False)
        h.addWidget(self.pos_label)
        self.render_bar = QProgressBar()
        self.render_bar.setRange(0, 100)
        self.render_bar.setFixedWidth(200)
        self.render_bar.setTextVisible(False)
        self.render_bar.hide()
        self.render_label = _label("Tuning up the band…", "muted", wrap=False)
        self.render_label.hide()
        h.addWidget(self.render_label)
        h.addWidget(self.render_bar)
        h.addStretch(1)
        self.summary_label = _label("", "muted", wrap=False)
        h.addWidget(self.summary_label)
        return bar

    # ---------------------------------------------------------- panels
    def _panel(self, title: str, subtitle: str):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        lay.addWidget(_label(title, "h1"))
        s = _label(subtitle, "muted")
        lay.addWidget(s)
        return w, lay

    def _card(self) -> tuple[QFrame, QVBoxLayout]:
        f = QFrame()
        f.setObjectName("card")
        l = QVBoxLayout(f)
        l.setContentsMargins(14, 12, 14, 12)
        l.setSpacing(8)
        return f, l

    def _next_button(self, text: str, step: int) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("primary")
        b.clicked.connect(lambda: self.go_step(step))
        return b

    # step 1 ------------------------------------------------------------
    def _panel_setup(self):
        w, lay = self._panel("Set the mood",
                             "Choose how your song will feel. Not sure? Keep the defaults – every choice can be changed later.")
        c, cl = self._card()
        cl.addWidget(_label("Song name"))
        self.title_edit = QLineEdit(self.project.title)
        self.title_edit.textEdited.connect(self._title_edited)
        cl.addWidget(self.title_edit)
        lay.addWidget(c)

        c, cl = self._card()
        cl.addWidget(_label("<b>Key</b>  – the ‘home’ note and the family of notes that sound good together"))
        row = QHBoxLayout()
        self.key_combo = QComboBox()
        for i, n in enumerate(NOTE_SHARP):
            self.key_combo.addItem(n, i)
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Major – bright & happy", "major")
        self.mode_combo.addItem("Minor – moody & emotional", "minor")
        row.addWidget(self.key_combo)
        row.addWidget(self.mode_combo, 1)
        cl.addLayout(row)
        self.move_cb = QCheckBox("Move my tune along when I change the key")
        self.move_cb.setChecked(True)
        cl.addWidget(self.move_cb)
        self.detect_btn = QPushButton("🔎  I'm not sure – work out the key from my tune")
        self.detect_btn.clicked.connect(self._detect_key)
        cl.addWidget(self.detect_btn)
        self.detect_label = _label("", "muted")
        cl.addWidget(self.detect_label)
        lay.addWidget(c)

        c, cl = self._card()
        cl.addWidget(_label("<b>Speed</b>"))
        self.bpm_slider = QSlider(Qt.Horizontal)
        self.bpm_slider.setRange(50, 200)
        cl.addWidget(self.bpm_slider)
        self.bpm_label = _label("", "muted")
        cl.addWidget(self.bpm_label)
        cl.addWidget(_label("<b>Feel</b>"))
        self.meter_combo = QComboBox()
        self.meter_combo.addItem("4 beats per bar – most pop, rock & dance songs", 4)
        self.meter_combo.addItem("3 beats per bar – waltz feel", 3)
        cl.addWidget(self.meter_combo)
        cl.addWidget(_label("<b>Length</b>"))
        self.bars_combo = QComboBox()
        for n, t in ((4, "4 bars – a tiny hook"), (8, "8 bars – a short tune (good start!)"), (12, "12 bars"),
                     (16, "16 bars – verse + chorus"), (24, "24 bars"), (32, "32 bars – a full song")):
            self.bars_combo.addItem(t, n)
        cl.addWidget(self.bars_combo)
        lay.addWidget(c)

        for sig in (self.key_combo.currentIndexChanged, self.mode_combo.currentIndexChanged):
            sig.connect(self._on_key_changed)
        self.bpm_slider.valueChanged.connect(self._on_bpm)
        self.meter_combo.currentIndexChanged.connect(self._on_length)
        self.bars_combo.currentIndexChanged.connect(self._on_length)

        c, cl = self._card()
        cl.addWidget(_label("<b>Want to see how it works first?</b>"))
        r = QHBoxLayout()
        for text, name in (("Joyful Tune", "ode"), ("Little Star", "twinkle")):
            b = QPushButton(f"▶ Try ‘{text}’")
            b.clicked.connect(lambda _=False, n=name: self._load_example(n))
            r.addWidget(b)
        cl.addLayout(r)
        lay.addWidget(c)
        lay.addStretch(1)
        lay.addWidget(self._next_button("Next: draw your tune  →", 2))
        return w

    # step 2 ------------------------------------------------------------
    def _panel_tune(self):
        w, lay = self._panel("Draw your tune",
                             "Click on the grid to place notes. The gold row is the home note; "
                             "blue rows are the other friendly notes in your key.")
        self.encourage = _label("", "h2")
        self.encourage.setStyleSheet(f"color:{T.ACCENT2};font-weight:700;")
        lay.addWidget(self.encourage)
        row = QHBoxLayout()
        b = QPushButton("💡 Give me a starting idea")
        b.setToolTip("Adds a short, rule-following phrase you can build on or change.")
        b.clicked.connect(self._spark)
        c = QPushButton("🗑 Clear tune")
        c.clicked.connect(self.clear_tune)
        row.addWidget(b)
        row.addWidget(c)
        lay.addLayout(row)

        c, cl = self._card()
        self.score_label = _label("", "h2")
        cl.addWidget(self.score_label)
        self.headline_label = _label("", "muted")
        cl.addWidget(self.headline_label)
        lay.addWidget(c)
        lay.addWidget(_label("<b>Coach says…</b>"))
        self.tips_box = QVBoxLayout()
        self.tips_box.setSpacing(8)
        lay.addLayout(self.tips_box)
        lay.addStretch(1)
        lay.addWidget(self._next_button("Next: add chords  →", 3))
        return w

    # step 3 ------------------------------------------------------------
    def _panel_chords(self):
        w, lay = self._panel("Add chords",
                             "Chords are groups of notes played together underneath your tune. "
                             "One click and I'll find chords that fit it.")
        go = QPushButton("✨  Add chords for me")
        go.setObjectName("primary")
        go.clicked.connect(self._add_chords)
        lay.addWidget(go)
        self.chords_text = _label("", "h2")
        self.chords_text.setStyleSheet(f"color:{T.ACCENT2};")
        lay.addWidget(self.chords_text)
        lay.addWidget(_label("Tip: click any chord in the lane above the grid to swap it. "
                             "I'll show which ones fit your melody best and let you hear each one.", "muted"))
        c, cl = self._card()
        cl.addWidget(_label("<b>How often should the chord change?</b>"))
        self.rate_combo = QComboBox()
        self.rate_combo.addItem("Every bar (steady)", "bar")
        self.rate_combo.addItem("Twice per bar (busy)", "half")
        self.rate_combo.addItem("Every 2 bars (spacious)", "two")
        self.rate_combo.currentIndexChanged.connect(self._on_rate)
        cl.addWidget(self.rate_combo)
        self.rich_cb = QCheckBox("Richer, jazzier chords (7ths)")
        self.rich_cb.toggled.connect(self._on_rich)
        cl.addWidget(self.rich_cb)
        self.match_cb = QCheckBox("Keep chords matched as I change my tune")
        self.match_cb.setChecked(True)
        self.match_cb.toggled.connect(lambda c: setattr(self, "auto_match", c))
        cl.addWidget(self.match_cb)
        lay.addWidget(c)

        for title, attr, table in (("How should the chords be played?", "accomp_combo", chordlib.ACCOMP_STYLES),
                                   ("Bass line", "bass_combo", chordlib.BASS_STYLES),
                                   ("Drum beat", "drum_combo", chordlib.DRUM_STYLES)):
            c, cl = self._card()
            cl.addWidget(_label(f"<b>{title}</b>"))
            combo = QComboBox()
            for k, (name, _d) in table.items():
                combo.addItem(name, k)
            setattr(self, attr, combo)
            desc = _label("", "muted")
            setattr(self, attr + "_desc", desc)
            combo.currentIndexChanged.connect(lambda _=0, a=attr, t=table: self._on_style(a, t))
            cl.addWidget(combo)
            cl.addWidget(desc)
            lay.addWidget(c)
        lay.addStretch(1)
        lay.addWidget(self._next_button("Next: pick your band  →", 4))
        return w

    # step 4 ------------------------------------------------------------
    def _panel_sounds(self):
        w, lay = self._panel("Pick your band",
                             "Choose a ready-made vibe in one click, then fine-tune any instrument you like.")
        grid = QGridLayout()
        grid.setSpacing(8)
        self.vibe_group = QButtonGroup(self)
        for i, v in enumerate(I.VIBES):
            b = QPushButton(f"{v['emoji']}  {v['name']}")
            b.setToolTip(v["desc"])
            b.setObjectName("vibe")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, vv=v: self._apply_vibe(vv))
            self.vibe_group.addButton(b)
            grid.addWidget(b, i // 2, i % 2)
        lay.addLayout(grid)
        self.vibe_desc = _label("Tap a vibe to set the tempo, instruments, bass and drums all at once.", "muted")
        lay.addWidget(self.vibe_desc)

        lay.addWidget(_label("<b>Or choose every instrument yourself</b>"))
        self.track_sel = QButtonGroup(self)
        row = QHBoxLayout()
        self.track_btns = {}
        for t, icon in zip(TRACKS, ("🎤", "🎹", "🔊", "🥁")):
            b = QPushButton(f"{icon} {TRACK_LABELS[t]}")
            b.setObjectName("tool")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, tt=t: self._select_track(tt))
            self.track_sel.addButton(b)
            self.track_btns[t] = b
            row.addWidget(b)
        lay.addLayout(row)
        c, cl = self._card()
        self.inst_name = _label("", "h2")
        self.inst_desc = _label("", "muted")
        cl.addWidget(self.inst_name)
        cl.addWidget(self.inst_desc)
        br = QHBoxLayout()
        choose = QPushButton("🎛  Browse sounds…")
        choose.clicked.connect(self._pick_instrument)
        hear = QPushButton("▶  Hear it")
        hear.clicked.connect(self._hear_track)
        br.addWidget(choose, 1)
        br.addWidget(hear)
        cl.addLayout(br)
        self.mix_sl = {}
        for key, label in (("volume", "Volume"), ("brightness", "Brightness  (dull ↔ sparkly)"),
                           ("movement", "Movement  (still ↔ shimmering)"), ("space", "Space  (dry ↔ big hall)")):
            cl.addWidget(_label(label, "muted"))
            s = QSlider(Qt.Horizontal)
            s.setRange(0, 100)
            s.valueChanged.connect(lambda val, k=key: self._on_mix(k, val))
            self.mix_sl[key] = s
            cl.addWidget(s)
        self.mute_cb = QCheckBox("Mute this part")
        self.mute_cb.toggled.connect(self._on_mute)
        cl.addWidget(self.mute_cb)
        lay.addWidget(c)
        lay.addStretch(1)
        lay.addWidget(self._next_button("Next: share my song  →", 5))
        self.cur_track = "melody"
        self.track_btns["melody"].setChecked(True)
        return w

    # step 5 ------------------------------------------------------------
    def _panel_share(self):
        w, lay = self._panel("Share your song", "You wrote this. Save it, send it, or open it in any music program.")
        c, cl = self._card()
        self.card_title = _label("", "h1")
        self.card_stars = _label("", "h2")
        self.card_stars.setStyleSheet(f"color:{T.GOLD};")
        self.card_facts = _label("", "muted")
        cl.addWidget(self.card_title)
        cl.addWidget(self.card_stars)
        cl.addWidget(self.card_facts)
        lay.addWidget(c)
        celebrate = QPushButton("🎉  Celebrate my song!")
        celebrate.setObjectName("primary")
        celebrate.clicked.connect(self._celebrate_song)
        lay.addWidget(celebrate)
        for text, fn, tip in (("🎧  Save as MP3", self.export_mp3, "Ready to share with friends and family."),
                              ("🎹  Save as MIDI file", self.export_midi, "Open in GarageBand, LMMS, MuseScore, Ardour, Reaper…"),
                              ("💾  Save as WAV (best quality)", self.export_wav, "Uncompressed audio."),
                              ("📁  Save project (so I can keep editing)", self.save_project, ""),
                              ("📂  Open a project…", self.open_project, "")):
            b = QPushButton(text)
            if tip:
                b.setToolTip(tip)
            b.clicked.connect(lambda _=False, f=fn: f())
            lay.addWidget(b)
        lay.addWidget(_label("<b>Your badges</b>"))
        self.badges_label = _label("", "muted")
        lay.addWidget(self.badges_label)
        lay.addStretch(1)
        return w

    # =================================================================== menu
    def _build_menu(self):
        mb = self.menuBar()
        f = mb.addMenu("&File")
        for text, key, fn in (("&New song", "Ctrl+N", self.new_project), ("&Open…", "Ctrl+O", self.open_project),
                              ("&Save", "Ctrl+S", self.save_project), ("Save &as…", "Ctrl+Shift+S", lambda: self.save_project(True)),
                              (None, None, None),
                              ("Export &MP3…", "Ctrl+E", self.export_mp3), ("Export M&IDI…", "Ctrl+M", self.export_midi),
                              ("Export &WAV…", None, self.export_wav), (None, None, None), ("&Quit", "Ctrl+Q", self.close)):
            if text is None:
                f.addSeparator()
                continue
            a = QAction(text, self)
            if key:
                a.setShortcut(QKeySequence(key))
            a.triggered.connect(lambda _=False, fn=fn: fn())
            f.addAction(a)
        imp = mb.addMenu("&Import")
        for text, key, fn in (("Open a song to play along (MIDI / MusicXML)…", "Ctrl+Shift+O", self.open_song_file),
                              ("Audio → MIDI (from a recording)…", None, lambda: self.import_audio()),
                              ("Scan sheet music…", None, lambda: self.import_sheet()),
                              ("Scan a chord sheet…", None, lambda: self.import_chord_sheet())):
            a = QAction(text, self)
            if key:
                a.setShortcut(QKeySequence(key))
            a.triggered.connect(lambda _=False, fn=fn: fn())
            imp.addAction(a)
        e = mb.addMenu("&Edit")
        for text, key, fn in (("&Undo", "Ctrl+Z", self.undo), ("&Redo", "Ctrl+Shift+Z", self.redo),
                              ("Clear &tune", None, self.clear_tune)):
            a = QAction(text, self)
            if key:
                a.setShortcut(QKeySequence(key))
            a.triggered.connect(lambda _=False, fn=fn: fn())
            e.addAction(a)
        QShortcut(QKeySequence("Ctrl+Y"), self, activated=self.redo)
        vm = mb.addMenu("&View")
        self.touch_action = QAction("Touch mode (bigger buttons for tablets)", self, checkable=True)
        self.touch_action.toggled.connect(lambda on: self.set_touch(on))
        vm.addAction(self.touch_action)
        fs = QAction("Full screen", self)
        fs.setShortcut(QKeySequence("F11"))
        fs.triggered.connect(self.toggle_fullscreen)
        vm.addAction(fs)
        h = mb.addMenu("&Help")
        a = QAction("Welcome tour", self)
        a.triggered.connect(self.show_welcome)
        h.addAction(a)
        a = QAction("About TuneSpark", self)
        a.triggered.connect(lambda: QMessageBox.about(
            self, "About TuneSpark",
            "<b>TuneSpark</b> – write your own songs, even if you've never played an instrument.<br><br>"
            "Draw a tune, get chords that fit, pick a band, export MP3 or MIDI.<br>"
            "All sounds are made by TuneSpark's built-in synthesizer."))
        h.addAction(a)

    # ============================================================== plumbing
    def go_step(self, n: int):
        self.stack.setCurrentIndex(n - 1)
        self.step_btns[n - 1].setChecked(True)
        if n == 2:
            self.refresh_report()
        if n == 5:
            self.refresh_share()
        if n >= 2:
            self.flags["setup"] = True
        self.refresh_progress()

    def _set_tool(self, k):
        self.roll.tool = k

    def _on_grid(self):
        self.roll.snap = float(self.grid_combo.currentData())
        self.roll.viewport().update()

    def sync_controls(self):
        p = self.project
        widgets = [self.title_edit, self.key_combo, self.mode_combo, self.bpm_slider, self.meter_combo,
                   self.bars_combo, self.rate_combo, self.rich_cb, self.accomp_combo, self.bass_combo, self.drum_combo]
        for wd in widgets:
            wd.blockSignals(True)
        self.title_edit.setText(p.title)
        self.key_combo.setCurrentIndex(p.key_root)
        self.mode_combo.setCurrentIndex(0 if p.key_mode == "major" else 1)
        self.bpm_slider.setValue(p.bpm)
        self.meter_combo.setCurrentIndex(0 if p.beats_per_bar == 4 else 1)
        idx = self.bars_combo.findData(p.bars)
        if idx < 0:
            self.bars_combo.addItem(f"{p.bars} bars", p.bars)
            idx = self.bars_combo.findData(p.bars)
        self.bars_combo.setCurrentIndex(idx)
        b = p.beats_per_bar
        self.rate_combo.setCurrentIndex({b: 0, b / 2: 1, b * 2: 2}.get(p.chord_beats, 0))
        self.rich_cb.setChecked(p.rich_chords)
        for combo, val in ((self.accomp_combo, p.accomp_style), (self.bass_combo, p.bass_style), (self.drum_combo, p.drum_style)):
            i = combo.findData(val)
            combo.setCurrentIndex(max(0, i))
        for wd in widgets:
            wd.blockSignals(False)
        self._update_bpm_label()
        self._on_style("accomp_combo", chordlib.ACCOMP_STYLES)
        self._on_style("bass_combo", chordlib.BASS_STYLES)
        self._on_style("drum_combo", chordlib.DRUM_STYLES)
        self._select_track(self.cur_track)

    def adopt(self, p: Project, keep_view: bool = False):
        self.engine.stop(emit=False)
        self.project = p
        self.roll.set_project(p)
        self.roll.playhead = None
        self.sync_controls()
        if not keep_view:
            self.roll.fit_to_notes()
            self.roll.fit_zoom()
        self.touch()
        self.refresh_all()
        if self.kb.isVisible() and self.kb.mode == "chords":
            self.step.cursor = min(self.step.cursor, self.project.total_beats)
        else:
            self.step.sync_to_end(self.project)
        self._sync_cursor()

    def touch(self):
        self.version += 1

    def changed(self, what: str = "notes"):
        self.touch()
        self.roll._update_scroll()
        self.roll.viewport().update()
        if what in ("notes", "settings") and self.project.chords and self.auto_match:
            self.rechord_timer.start()
        self.analysis_timer.start()
        if self.engine.playing:
            self.live_timer.start()
        self.kb.set_band_available(bool(self.project.chords))
        self.refresh_progress()
        self.refresh_summary()
        self.update_encouragement()
        if self.stack.currentIndex() == 2:
            self.refresh_chords_text()
        self.check_milestones()

    def refresh_all(self):
        self.refresh_report()
        self.refresh_chords_text()
        self.refresh_progress()
        self.refresh_summary()
        self.refresh_share()
        self.update_encouragement()
        self._update_undo_buttons()
        self.setWindowTitle(f"TuneSpark – {self.project.title}")

    def refresh_summary(self):
        if hasattr(self, 'screen_keys') and self.screen_keys.isVisible():
            self.screen_keys.keys.scale_pcs = set(self.project.key.scale)
        p = self.project
        self.summary_label.setText(f"{p.key.label}  ·  {p.bpm} BPM  ·  {p.bars} bars  ·  {len(p.notes)} notes")
        m, s = int(p.seconds // 60), int(p.seconds % 60)
        if not self.engine.playing:
            self.time_label.setText(f"0:00 / {m}:{s:02d}")

    def refresh_progress(self):
        done = {
            1: self.flags["setup"] or bool(self.project.notes),
            2: len(self.project.notes) >= 8,
            3: bool(self.project.chords),
            4: self.flags["sounds"],
            5: self.flags["exported"],
        }
        for i, b in enumerate(self.step_btns, start=1):
            n, name = STEPS[i - 1]
            b.setText(("✓  " if done[i] else f"{n}  ") + name)
        self.progress.setValue(sum(done.values()))

    def update_encouragement(self):
        n = len(self.project.notes)
        if n == 0:
            t = "Place your first note – any one will do!"
        elif n < 4:
            t = f"{n} note{'s' if n > 1 else ''} – great start! Keep going."
        elif n < 8:
            t = f"{n} notes! Just a few more for a real melody."
        elif n < 16:
            t = f"{n} notes – that's a melody. Press Space to hear it!"
        else:
            t = f"{n} notes – your tune is really taking shape!"
        self.encourage.setText(t)

    # ----------------------------------------------------------- undo/redo
    def push_undo(self):
        self.undo_stack.append(self.project.to_json())
        self.undo_stack = self.undo_stack[-80:]
        self.redo_stack.clear()
        self._update_undo_buttons()

    def _update_undo_buttons(self):
        self.undo_btn.setEnabled(bool(self.undo_stack))
        self.redo_btn.setEnabled(bool(self.redo_stack))

    def _on_edited(self):
        cur = self.project.to_json()
        if self.undo_stack and self.undo_stack[-1] == cur:
            self.undo_stack.pop()        # nothing actually changed
            self._update_undo_buttons()
            return
        self.changed("notes")
        self._update_undo_buttons()

    def undo(self):
        if not self.undo_stack:
            return
        self.redo_stack.append(self.project.to_json())
        self.adopt(Project.from_json(self.undo_stack.pop()), keep_view=True)

    def redo(self):
        if not self.redo_stack:
            return
        self.undo_stack.append(self.project.to_json())
        self.adopt(Project.from_json(self.redo_stack.pop()), keep_view=True)

    # ------------------------------------------------------------- step 1 events
    def _title_edited(self, text):
        self.project.title = text or "My Song"
        self.setWindowTitle(f"TuneSpark – {self.project.title}")

    def _update_bpm_label(self):
        bpm = self.project.bpm
        word = next(w for lim, w in TEMPO_WORDS if bpm < lim)
        self.bpm_label.setText(f"{bpm} beats per minute · {word}")

    def _on_bpm(self, v):
        self.project.bpm = int(v)
        self._update_bpm_label()
        self.flags["setup"] = True
        self.changed("settings")

    def _on_key_changed(self):
        self.push_undo()
        p = self.project
        old_root, old_mode = p.key_root, p.key_mode
        new_root = int(self.key_combo.currentData())
        new_mode = str(self.mode_combo.currentData())
        if self.move_cb.isChecked() and new_root != old_root and p.notes:
            shift = ((new_root - old_root + 6) % 12) - 6
            for n in p.notes:
                n.pitch = max(36, min(96, n.pitch + shift))
        p.key_root, p.key_mode = new_root, new_mode
        for c in p.chords:
            c.locked = False
        self.flags["setup"] = True
        self.detect_label.setText("")
        self.changed("settings")

    def _on_length(self):
        p = self.project
        bpb = int(self.meter_combo.currentData())
        bars = int(self.bars_combo.currentData())
        total = bars * bpb
        lost = [n for n in p.notes if n.start >= total - 1e-6]
        if lost:
            r = QMessageBox.question(self, "Shorten the song?",
                                     f"{len(lost)} note(s) are after the new ending and would be removed. Continue?")
            if r != QMessageBox.Yes:
                self.sync_controls()
                return
        self.push_undo()
        p.notes = [n for n in p.notes if n.start < total - 1e-6]
        for n in p.notes:
            n.dur = min(n.dur, total - n.start)
        old_bpb = p.beats_per_bar
        p.beats_per_bar, p.bars = bpb, bars
        if old_bpb != bpb:
            p.chord_beats = float(bpb)
            if p.drum_style in ("rock", "dance") and bpb == 3:
                pass
        p.chords = chordlib.auto_chords(p, respect_locks=False) if p.chords else []
        self.flags["setup"] = True
        self.sync_controls()
        self.changed("settings")

    def _detect_key(self):
        notes = self.project.notes
        if len(notes) < 5:
            self.detect_label.setText("Draw at least 5 notes first, then I can work out your key.")
            return
        key, conf = detect_key(notes)
        cur = self.project.key
        if key == cur:
            self.detect_label.setText(f"Your tune really does sound like {key.label} ✓")
        else:
            self.detect_label.setText(f"Your tune sounds most like {key.label} (I'm {int(conf * 100)}% sure). Switching…")
            self.push_undo()
            self.move_cb.setChecked(False)
            self.project.key_root, self.project.key_mode = key.root, key.mode
            self.sync_controls()
            self.changed("settings")

    def _load_example(self, name):
        p = ideas.example_tune(name)
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.file_path = None
        self.adopt(p)
        self.flags["setup"] = True
        self.go_step(2)
        self.overlay.toast("Press Space to hear it, then try changing notes!")

    # ------------------------------------------------------------- step 2 events
    def _spark(self):
        if self.project.notes:
            last_end = max(n.end for n in self.project.notes)
            start_bar = int(last_end // self.project.beats_per_bar)
            if last_end % self.project.beats_per_bar > 1e-6:
                start_bar += 1
        else:
            start_bar = 0
        if start_bar * self.project.beats_per_bar >= self.project.total_beats - 1:
            self.overlay.toast("The song is full – try making it longer in step 1!")
            return
        self.push_undo()
        n = ideas.spark_phrase(self.project, seed=int(time.time()), start_bar=start_bar, bars=2)
        self.award("idea")
        self.overlay.toast(f"Added a {n}-note idea. Change it however you like!")
        self.roll.fit_to_notes()
        self.changed("notes")

    def clear_tune(self):
        if not self.project.notes:
            return
        self.push_undo()
        self.project.notes.clear()
        self.changed("notes")

    def refresh_report(self):
        self.report = rep = analysis.analyse(self.project)
        self.score_label.setText(("★" * rep.stars + "☆" * (5 - rep.stars) + f"   {rep.score}/100") if rep.stars else "☆☆☆☆☆")
        self.score_label.setStyleSheet(f"color:{T.GOLD};")
        self.headline_label.setText(rep.headline)
        while self.tips_box.count():
            it = self.tips_box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        goods = []
        for tip in rep.tips:
            if tip.level == "good":
                goods.append(tip)
                continue
            self.tips_box.addWidget(self._tip_card(tip))
        if goods:
            c, cl = self._card()
            cl.addWidget(_label("<b>What's working</b>"))
            for g in goods:
                lab = _label(f"<span style='color:{T.GOOD}'>✓</span> <b>{g.title.replace(' ✓', '')}</b><br>"
                             f"<span style='color:{T.MUTED}'>{g.text}</span>")
                cl.addWidget(lab)
            self.tips_box.addWidget(c)
        self.check_milestones()

    def _tip_card(self, tip: analysis.Tip) -> QFrame:
        colors = {"warn": T.WARN, "tip": T.BLUE, "good": T.GOOD}
        icons = {"warn": "⚠️", "tip": "💡", "good": "✅"}
        f = QFrame()
        f.setObjectName("card")
        f.setStyleSheet(f"QFrame#card {{ border-left: 5px solid {colors[tip.level]}; }}")
        l = QVBoxLayout(f)
        l.setContentsMargins(14, 10, 12, 10)
        l.setSpacing(6)
        l.addWidget(_label(f"<b>{icons[tip.level]}  {tip.title}</b>"))
        t = _label(tip.text)
        t.setStyleSheet(f"color:{T.MUTED};")
        l.addWidget(t)
        row = QHBoxLayout()
        if tip.note_ids:
            b = QPushButton("👀 Show me")
            b.clicked.connect(lambda _=False, tp=tip: self._show_tip(tp))
            row.addWidget(b)
        if tip.fix:
            b = QPushButton(f"🔧 {tip.fix_label or 'Fix it for me'}")
            b.setObjectName("fix")
            b.clicked.connect(lambda _=False, tp=tip: self._apply_tip(tp))
            row.addWidget(b)
        row.addStretch(1)
        l.addLayout(row)
        return f

    def _show_tip(self, tip):
        self.roll.highlight = set(tip.note_ids)
        notes = [n for n in self.project.notes if n.id in tip.note_ids]
        if notes:
            first = min(notes, key=lambda n: n.start)
            self.roll.horizontalScrollBar().setValue(int(max(0, first.start * self.roll.ppb - 80)))
            self.roll.center_on(first.pitch)
        QTimer.singleShot(7000, self._clear_highlight)

    def _clear_highlight(self):
        self.roll.highlight = set()
        self.roll.viewport().update()

    def _apply_tip(self, tip):
        self.push_undo()
        n = analysis.apply_fix(self.project, tip)
        self.roll.highlight = set()
        if n:
            self.award("fixer")
            self.overlay.toast(f"Fixed {n} note{'s' if n != 1 else ''} – listen to the difference!")
            self.changed("notes")
        else:
            self.undo_stack.pop()
            self.overlay.toast("Nothing needed changing there.")
        self.refresh_report()

    # ------------------------------------------------------------- step 3 events
    def refresh_chords_text(self):
        p = self.project
        if not p.chords:
            self.chords_text.setText("No chords yet – press the button!")
            return
        flats = p.key.flats
        names = "  →  ".join(c.chord.name(flats) for c in sorted(p.chords, key=lambda c: c.start))
        nums = "  ".join(p.key.numeral(c.chord) for c in sorted(p.chords, key=lambda c: c.start))
        self.chords_text.setTextFormat(Qt.RichText)
        self.chords_text.setText(f"{names}<br><span style='font-size:11px;color:{T.MUTED}'>{nums}</span>")

    def _add_chords(self):
        if len(self.project.notes) < 2:
            self.overlay.toast("Draw a few notes first, then I'll find chords that fit!")
            self.go_step(2)
            return
        self.push_undo()
        first = not self.project.chords
        self.project.chords = chordlib.auto_chords(self.project, respect_locks=False)
        self.award("chords", big=first)
        if first:
            self.overlay.confetti(120)
            self.overlay.banner("Your tune has a harmony!", "Chords added. Press play to hear the band join in.", seconds=3.6)
        self.changed("chords")
        self.refresh_chords_text()
        self.refresh_report()

    def _rematch_chords(self):
        if self.project.chords:
            self.project.chords = chordlib.auto_chords(self.project, respect_locks=True)
            self.touch()
            self.roll.viewport().update()
            self.refresh_chords_text()
            self.analysis_timer.start()

    def _on_rate(self):
        b = self.project.beats_per_bar
        self.project.chord_beats = {"bar": float(b), "half": b / 2, "two": float(b * 2)}[self.rate_combo.currentData()]
        if self.project.chords:
            self.push_undo()
            self.project.chords = chordlib.auto_chords(self.project, respect_locks=False)
        self.changed("chords")

    def _on_rich(self, c):
        self.project.rich_chords = c
        if self.project.chords:
            self.push_undo()
            self.project.chords = chordlib.auto_chords(self.project, respect_locks=False)
        self.changed("chords")

    def _on_style(self, attr, table):
        combo = getattr(self, attr)
        key = combo.currentData()
        getattr(self, attr + "_desc").setText(table[key][1])
        p = self.project
        if attr == "accomp_combo":
            p.accomp_style = key
        elif attr == "bass_combo":
            p.bass_style = key
        else:
            p.drum_style = key
        self.touch()

    def _chord_menu(self, idx: int, pos):
        evs = sorted(self.project.chords, key=lambda c: c.start)
        if idx < 0 or idx >= len(evs):
            if not self.project.chords:
                self.overlay.toast("Go to step 3 and press ‘Add chords for me’ first.")
            return
        ev = evs[idx]
        flats = self.project.key.flats
        menu = QMenu(self)
        title = menu.addAction(f"Chord for bar {int(ev.start // self.project.beats_per_bar) + 1}  –  hover to hear, click to use")
        title.setEnabled(False)
        sugg = chordlib.suggestions(self.project, ev)
        plain = [x for x in sugg if not x["rich"]][:7]
        jazzy = sorted((x for x in sugg if x["rich"]), key=lambda x: -x["fit"])[:3]
        for i, s in enumerate(plain):
            pct = int(max(0, min(1, (s["fit"] + 0.6) / 2.2)) * 100)
            star = "★ " if i == 0 else "   "
            act = menu.addAction(f"{star}{s['name']}   ({s['numeral']})  –  {s['feeling']}   [{pct}% fit]")
            act.setData(s["chord"])
        menu.addSeparator()
        head = menu.addAction("Jazzier versions (7th chords)")
        head.setEnabled(False)
        for s in jazzy:
            pct = int(max(0, min(1, (s["fit"] + 0.6) / 2.2)) * 100)
            act = menu.addAction(f"   {s['name']}   ({s['numeral']})   [{pct}% fit]")
            act.setData(s["chord"])
        menu.addSeparator()
        auto = menu.addAction("↺  Let TuneSpark choose again")
        menu.hovered.connect(lambda a: self._preview_chord(a.data()) if a.data() is not None else None)
        chosen = self._popup_menu(menu, pos)
        if chosen is None:
            return
        self.push_undo()
        if chosen is auto:
            ev.locked = False
            self.project.chords = chordlib.auto_chords(self.project, respect_locks=True)
        elif chosen.data() is not None:
            ch = chosen.data()
            ev.root, ev.quality, ev.locked = ch.root, ch.quality, True
        self.changed("chords")
        self.refresh_chords_text()
        self.refresh_report()

    def _popup_menu(self, menu: QMenu, pos):
        return menu.exec(pos)

    def _preview_chord(self, chord):
        if chord is None:
            return
        import numpy as np
        v = chordlib.voicing(chord, None)
        mix = None
        for p in v:
            a = synth.preview_note(self.project, "chords", p, 1.1, 84)
            mix = a if mix is None else mix + a
        pk = float(np.abs(mix).max())
        if pk > 0.85:
            mix = mix * (0.85 / pk)
        self.engine.preview(mix)

    # ------------------------------------------------------------- step 4 events
    def _apply_vibe(self, v: dict):
        self.push_undo()
        p = self.project
        p.bpm = v["bpm"]
        p.accomp_style, p.bass_style, p.drum_style = v["accomp"], v["bass_style"], v["drum_style"]
        if p.beats_per_bar == 3 and p.drum_style == "dance":
            p.drum_style = "pop"
        for t, key in (("melody", "melody"), ("chords", "chords"), ("bass", "bass"), ("drums", "drums")):
            ts = p.tracks[t]
            ts.instrument = v[key]
            ts.brightness, ts.movement, ts.space, ts.mute = 0.5, 0.5, None, False
        p.vibe = v["id"]
        self.vibe_desc.setText(f"{v['emoji']} <b>{v['name']}</b> – {v['desc']}")
        self.flags["sounds"] = True
        self.sync_controls()
        self.award("sound")
        self.overlay.toast(f"{v['emoji']} {v['name']} vibe applied. Press play!")
        self.changed("settings")

    def _select_track(self, t):
        self.cur_track = t
        self.track_btns[t].setChecked(True)
        ts = self.project.tracks[t]
        ins = I.get(ts.instrument)
        self.inst_name.setText(f"{ins['name']}")
        self.inst_desc.setText(f"{ins['cat']}  ·  {ins['desc']}")
        vals = {"volume": ts.volume, "brightness": ts.brightness, "movement": ts.movement,
                "space": ts.space if ts.space is not None else ins["space"]}
        for k, s in self.mix_sl.items():
            s.blockSignals(True)
            s.setValue(int(vals[k] * 100))
            s.blockSignals(False)
        self.mute_cb.blockSignals(True)
        self.mute_cb.setChecked(ts.mute)
        self.mute_cb.blockSignals(False)

    def _on_mix(self, key, val):
        ts = self.project.tracks[self.cur_track]
        setattr(ts, key, val / 100.0)
        self.flags["sounds"] = True
        self.touch()
        self.refresh_progress()

    def _on_mute(self, c):
        self.project.tracks[self.cur_track].mute = c
        self.touch()

    def _pick_instrument(self):
        dlg = InstrumentPicker(self, self.project, self.cur_track, self.engine)
        if dlg.exec():
            inst, b, m, s = dlg.result_values()
            self.push_undo()
            ts = self.project.tracks[self.cur_track]
            ts.instrument, ts.brightness, ts.movement, ts.space = inst, b, m, s
            self.flags["sounds"] = True
            self.award("sound")
            self._select_track(self.cur_track)
            self.changed("settings")

    def _hear_track(self):
        ts = self.project.tracks[self.cur_track]
        self.engine.preview(synth.preview_instrument(ts.instrument, ts.brightness, ts.movement))

    # ------------------------------------------------------------- step 5
    def refresh_share(self):
        p = self.project
        rep = self.report or analysis.analyse(p)
        self.card_title.setText(f"🎵 {p.title}")
        self.card_stars.setText("★" * rep.stars + "☆" * (5 - rep.stars) if rep.stars else "")
        m, s = int(p.seconds // 60), int(p.seconds % 60)
        self.card_facts.setText(f"{p.key.label}  ·  {p.bpm} BPM  ·  {p.bars} bars ({m}:{s:02d})\n"
                                f"{len(p.notes)} notes written by you  ·  {len(p.chords)} chords")
        got = [f"🏅 {BADGES[b][0]}" for b in BADGES if b in self.badges]
        self.badges_label.setText("   ".join(got) if got else "Nothing yet – make some music and they'll appear!")

    def _celebrate_song(self):
        rep = self.report or analysis.analyse(self.project)
        self.overlay.confetti(260)
        self.overlay.banner("You wrote a song!", f"“{self.project.title}” – made from scratch, by you.", stars=rep.stars, seconds=4.6)
        QTimer.singleShot(700, lambda: SongCard(self, self.project, rep.stars,
                                               [BADGES[b][0] for b in BADGES if b in self.badges], rep.headline).exec())

    # ================================================================ milestones
    def award(self, bid: str, big: bool = False):
        if bid in self.badges:
            return
        self.badges.add(bid)
        self.settings.setValue("badges", ",".join(sorted(self.badges)))
        name, msg = BADGES[bid]
        self.overlay.toast(f"Badge unlocked: {name} – {msg}", 4.5)
        self.refresh_share()

    def check_milestones(self):
        p = self.project
        n = len(p.notes)
        if n >= 1:
            self.award("first_note")
        if n >= 8:
            self.award("melody_maker")
        if n >= 8 and self.report:
            ids = {t.id for t in self.report.tips}
            if "in_key" in ids:
                self.award("key_keeper")
            if not self.report.warns and self.report.score >= 85:
                self.award("theory_pro")
        if p.notes and max(x.end for x in p.notes) >= p.total_beats - p.beats_per_bar:
            self.award("finisher")

    # ================================================================ audio
    def _preview_pitch(self, pitch: int):
        now = time.monotonic()
        if now - self._last_preview < 0.045:
            return
        self._last_preview = now
        self.engine.preview(synth.preview_note(self.project, "melody", int(pitch), 0.45))

    def ensure_audio(self, cb):
        if self.audio is not None and self.audio_version == self.version:
            cb(self.audio)
            return
        self._pending_cb.append(cb)
        if self.render_thread and self.render_thread.isRunning():
            return
        self._render_ver = self.version
        self.render_thread = RenderThread(self.project, self)
        self.render_thread.progress.connect(lambda f: self.render_bar.setValue(int(f * 100)))
        self.render_thread.done.connect(self._render_done)
        self.render_bar.setValue(0)
        self.render_bar.show()
        self.render_label.show()
        self.play_btn.setEnabled(self.engine.playing)
        self.render_thread.start()

    def _render_done(self, audio):
        self.render_bar.hide()
        self.render_label.hide()
        self.play_btn.setEnabled(True)
        cbs, self._pending_cb = self._pending_cb, []
        if audio is None:
            self.overlay.toast("Sorry – I couldn't render the audio. Check the terminal for details.", 6)
            return
        if self._render_ver == self.version:
            self.audio, self.audio_version = audio, self._render_ver
        for cb in cbs:
            cb(audio)

    def _refresh_loop_audio(self):
        """You changed something while the song plays: swap the new mix in at the next loop."""
        if self.engine.playing:
            self.ensure_audio(lambda a: setattr(self.engine, "_audio_ref", a))

    def toggle_play(self):
        if self._learn_active():
            self.learn.toggle()
            return
        if self.rec:
            self._finish_record()
            return
        if self.engine.playing:
            self.engine.stop()
            return
        if self.render_thread and self.render_thread.isRunning():
            return
        if not self.project.notes and not self.project.chords:
            self.overlay.toast("Draw a few notes first – then press play!")
            return
        start = max(0.0, (self.roll.playhead or 0.0) * 60.0 / self.project.bpm) if self.roll.playhead is not None else 0.0
        if start >= self.project.seconds - 0.2:
            start = 0.0
        self._play_from(start)

    def _play_from(self, seconds: float):
        def go(audio):
            self.engine.play(audio, seconds)
            self.play_btn.setText("■")
            if self.project.chords and len(self.project.notes) >= 8 and "full_band" not in self.badges:
                self.award("full_band", big=True)
                self.overlay.confetti(260)
                self.overlay.banner("That's YOUR song, with a full band!",
                                    "You wrote the tune, I added the band. How does it feel?", seconds=4.8)
        self.ensure_audio(go)

    def _seek(self, beat: float):
        beat = max(0.0, min(beat, self.project.total_beats))
        if not self.engine.playing and self.kb.isVisible() and self.kb.mode != "record":
            self.step.move_to(beat, self.roll.snap if self.kb.mode == "note" else self.project.beats_per_bar)
            self._sync_cursor()
        self.roll.playhead = beat
        self.roll.viewport().update()
        if self.engine.playing:
            self._play_from(beat * 60.0 / self.project.bpm)

    def _on_position(self, sec: float):
        if self._learn_active():
            return
        beat = sec * self.project.bpm / 60.0
        if self.rec:
            beat -= self.rec["cin"]
            if beat >= self.project.total_beats:
                self._finish_record()
                return
            self.roll.playhead = max(0.0, beat)
            self.roll.ensure_visible_beat(max(0.0, beat))
            self.roll.viewport().update()
            bpb = self.project.beats_per_bar
            if beat < 0:
                self.kb.set_rec_text(f"Get ready…  {int(-beat) + 1}")
            else:
                self.kb.set_rec_text(f"Recording – bar {int(beat // bpb) + 1}, beat {int(beat % bpb) + 1}.  "
                                     "Press ■ when you're done.")
            return
        self.roll.playhead = beat
        self.roll.ensure_visible_beat(beat)
        self.roll.viewport().update()
        m, s = int(sec // 60), int(sec % 60)
        tm, ts = int(self.project.seconds // 60), int(self.project.seconds % 60)
        self.time_label.setText(f"{m}:{s:02d} / {tm}:{ts:02d}")
        bpb = self.project.beats_per_bar
        self.pos_label.setText(f"Bar {int(beat // bpb) + 1} · Beat {int(beat % bpb) + 1}")

    def _on_stopped(self):
        if self._learn_active():
            return
        if self.rec:
            self._finish_record()
            return
        self.play_btn.setText("▶")
        self.roll.playhead = None
        self.roll.viewport().update()
        self.refresh_summary()

    # ================================================================ MIDI keyboard
    def _init_midi(self):
        m = self.midi
        st = {k: self.settings.value(f"kb/{k}") for k in ("mode", "octave", "hear", "length", "snap",
                                                          "count_in", "metronome", "band", "nudge")}
        self.kb.restore({k: v for k, v in st.items() if v is not None})
        m.preferred = str(self.settings.value("kb/port", "") or "")
        m.auto = self.settings.value("kb/auto", True, type=bool)
        self.kb.modeChanged.connect(self._kb_mode)
        self.kb.recordToggled.connect(self._toggle_record)
        self.kb.startClicked.connect(self._kb_to_start)
        self.kb.undoLastClicked.connect(self._kb_undo_last)
        self.kb.deviceChosen.connect(self._kb_choose)
        self.kb.refreshClicked.connect(m.scan)
        m.portsChanged.connect(lambda _p: self._kb_refresh_status())
        m.connectionChanged.connect(self._midi_connection)
        m.noteOn.connect(self._hw_on)
        m.noteOff.connect(self._hw_off)
        m.pedal.connect(self._midi_pedal)
        self.kb.set_band_available(bool(self.project.chords))
        self._kb_refresh_status()
        m.start()
        self.step.sync_to_end(self.project)

    def _kb_refresh_status(self):
        m = self.midi
        self.kb.set_device(m.current, m.ports, m.auto, "" if m.available else m.problem)

    def _sync_kb_simple(self):
        self.kb.set_simple(self.screen_btn.isChecked() and not self.kb_btn.isChecked())

    def _toggle_kb_bar(self, on: bool):
        self.kb.setVisible(on)
        self._sync_kb_simple()
        self.kb.set_band_available(bool(self.project.chords))
        self._sync_cursor()

    def _kb_choose(self, port, auto: bool):
        self.midi.choose(port, auto)
        self.settings.setValue("kb/auto", auto)
        if auto:
            self.midi.scan()
        self._kb_refresh_status()

    def _kb_mode(self, mode: str):
        self.chordcap = takes.ChordCapture()
        self.kb.set_live_chord("")
        if mode == "chords":
            self.step.move_to(0.0, self.project.beats_per_bar)       # chords start from bar 1
        elif mode == "note":
            self.step.sync_to_end(self.project)                      # tunes carry on after the last note
        self._sync_cursor()
        self.settings.setValue("kb/mode", mode)

    def _kb_to_start(self):
        self.step.move_to(0.0, self.roll.snap)
        self._sync_cursor()

    def _kb_undo_last(self):
        self.undo()

    def _sync_cursor(self):
        show = self.kb.isVisible() and self.kb.mode in ("note", "chords") and not self.rec
        if show:
            c = self.step.cursor
            if self.kb.mode == "chords":
                ce = self.project.chord_at(min(c, self.project.total_beats - 0.01))
                c = ce.start if ce else c
            self.roll.step_cursor = c
            self.roll.ensure_visible_beat(c)
        else:
            self.roll.step_cursor = None
        self.roll.viewport().update()

    def _midi_connection(self, port):
        self._kb_refresh_status()
        self.settings.setValue("kb/port", self.midi.preferred)
        if port is not None:
            if not self.kb_btn.isChecked():
                self.kb_btn.setChecked(True)
            self.overlay.toast(f"🎹 Found your keyboard: {port.label}. Press a key!", 4.5)
            self._warm_keys()
        elif self.kb.isVisible() and self.midi.auto:
            self.overlay.toast("🎹 Keyboard unplugged. Plug it back in and I'll reconnect.", 4)
            self.roll.live.clear()
            self.roll.viewport().update()

    # ---- sound
    def _warm_keys(self):
        ts = self.project.tracks["melody"]
        sig = (ts.instrument, round(ts.brightness, 2), round(ts.movement, 2), ts.space, round(ts.volume, 2))
        if sig == self._warm_sig or (self._warm and self._warm.isRunning()):
            return
        self._warm_sig = sig
        self._warm = _Warmup(self.project, self)
        self._warm.start()

    def _play_live(self, pitch: int, vel: int, track: str = "melody"):
        if track == "melody":
            self._warm_keys()
        audio = synth.preview_note(self.project, track, int(pitch), 0.8, 96) * (0.35 + 0.65 * vel / 127.0)
        self.engine.preview(audio)

    def _beat_at(self, t: float) -> float:
        r = self.rec
        return (t - r["t0"] - self.kb.nudge_ms / 1000.0) * self.project.bpm / 60.0 - r["cin"]

    # ---- incoming keys
    def _midi_on(self, raw: int, vel: int, t: float):
        shown = max(0, min(127, raw + 12 * self.kb.octave))
        self.roll.live.add(shown)
        self.roll.viewport().update()
        if self.kb.hear:
            self._play_live(shown, vel, "chords" if self.kb.mode == "chords" and not self.rec else "melody")
        if self.rec:
            self.rec["take"].note_on(self._beat_at(t), raw, vel)
            return
        mode = self.kb.mode
        if mode == "note":
            p = self.project
            snap = self.roll.snap
            before = p.to_json()
            if self.step.press(p, raw, t, self.kb.length, snap, self.roll.magic, self.kb.octave) == "added":
                self.undo_stack.append(before)
                self.undo_stack = self.undo_stack[-80:]
                self.redo_stack.clear()
                self._after_step_note()
            elif self.step.ended:
                self.step.ended = False
                self.overlay.toast("That's the end of the song! Add more bars in step 1 to keep going.", 4)
            else:
                self.changed("notes")        # chord keys merged into the previous note
        elif mode == "chords":
            self.chordcap.press(shown)
            c = self.chordcap.current()
            self.kb.set_live_chord(c.spoken(self.project.key.flats) if c else "")

    def _after_step_note(self):
        n = self.project.notes and max(self.project.notes, key=lambda x: x.id)
        self.changed("notes")
        self._update_undo_buttons()
        if n:
            self.roll.ensure_visible_pitch(n.pitch)
        self._sync_cursor()

    def _midi_off(self, raw: int, t: float):
        shown = max(0, min(127, raw + 12 * self.kb.octave))
        self.roll.live.discard(shown)
        self.roll.viewport().update()
        if self.rec:
            self.rec["take"].note_off(self._beat_at(t), raw)
            return
        mode = self.kb.mode
        if mode == "note":
            self.step.release(self.project, raw, t, self.kb.length, self.roll.snap, self.project.bpm)
            if self.kb.length is None:
                self.changed("notes")
                self._sync_cursor()
        elif mode == "chords":
            chord = self.chordcap.release(shown)
            self.kb.set_live_chord(self.chordcap.current().spoken(self.project.key.flats)
                                   if self.chordcap.current() else "")
            if chord is not None:
                self._lock_chord(chord)

    def _midi_pedal(self, down: bool, t: float):
        if self.rec:
            self.rec["take"].set_pedal(self._beat_at(t), down)
        elif down and self.kb.mode == "note":
            self.step.rest(self.project, self.kb.length, self.roll.snap)
            self._sync_cursor()

    def _lock_chord(self, chord):
        p = self.project
        if not p.notes:
            self.overlay.toast("Add your tune first (note by note or record it), then pick the chords to go with it.", 5)
            return
        self.push_undo()
        beat = min(self.step.cursor, p.total_beats - 0.01)
        ce = takes.set_chord_at(p, beat, chord)
        if ce is None:
            self.undo_stack.pop()
            return
        self.step.cursor = min(p.total_beats, ce.end)
        self.award("chords")
        self.changed("chords")
        self.refresh_chords_text()
        self._preview_chord(ce.chord)
        bar = int(ce.start // p.beats_per_bar) + 1
        self.overlay.toast(f"Locked {ce.chord.spoken(p.key.flats)} into bar {bar}.", 2.5)
        self._sync_cursor()

    # ---- recording
    def _toggle_record(self):
        if self.rec:
            self._finish_record()
            return
        if not (self.midi.current or self.screen_keys.isVisible()):
            self.overlay.toast("Plug in your keyboard (or switch on the 🎹 On-screen keys) first.", 4)
            return
        if getattr(self, "_rec_thread", None) and self._rec_thread.isRunning():
            return
        p = self.project
        if self.engine.playing:
            self.engine.stop(emit=False)
            self.play_btn.setText("▶")
        cin = p.beats_per_bar if self.kb.count_in else 0
        band = self.kb.with_band and bool(p.chords)

        def start(backing):
            audio = metronome.compose(backing, p.bpm, p.beats_per_bar, p.total_beats, cin, self.kb.metronome)
            self._start_take(audio, cin)

        if not band:
            start(None)
            return
        quiet = p.clone()
        quiet.tracks["melody"].mute = True          # you are the melody now
        self._rec_thread = RenderThread(quiet, self)
        self._rec_thread.progress.connect(lambda f: self.render_bar.setValue(int(f * 100)))

        def done(audio):
            self.render_bar.hide()
            self.render_label.hide()
            self.render_label.setText("Tuning up the band…")
            if audio is None:
                self.overlay.toast("Sorry, I couldn't get the band ready. Try again without 'Play the band along'.", 6)
                return
            start(audio)

        self._rec_thread.done.connect(done)
        self.render_bar.setValue(0)
        self.render_bar.show()
        self.render_label.setText("Getting the band ready…")
        self.render_label.show()
        self._rec_thread.start()

    def _start_take(self, audio, cin: int):
        self._loop_was = self.engine.loop
        self.engine.loop = False
        self.rec = {"take": takes.TakeRecorder(), "cin": cin, "t0": 0.0}
        self.engine.play(audio, 0.0)
        if not self.engine.playing:
            self.rec = None
            self.engine.loop = self._loop_was
            return
        self.rec["t0"] = self.engine.t0
        self.play_btn.setText("■")
        self.kb.set_recording(True)
        self.roll.recording = True
        self.roll.playhead = 0.0
        self._sync_cursor()
        self.roll.viewport().update()

    def _finish_record(self):
        r, self.rec = self.rec, None
        if r is None:
            return
        p = self.project
        end = min(p.total_beats, max(0.0, (time.monotonic() - r["t0"] - self.kb.nudge_ms / 1000.0)
                                     * p.bpm / 60.0 - r["cin"]))
        self.engine.stop(emit=False)
        self.engine.loop = self._loop_was
        self.play_btn.setText("▶")
        self.roll.playhead = None
        self.roll.recording = False
        self.kb.set_recording(False)
        raw = r["take"].finish(end)
        notes, nudged = takes.clean_take(raw, p, self.kb.snap, self.roll.magic, self.kb.octave)
        self._sync_cursor()
        if not notes:
            self.overlay.toast("I didn't catch any notes. Check that your keyboard is connected "
                               "and try again – press Record, wait for the count-in, then play!", 6)
            return
        self.push_undo()
        takes.merge_take(p, notes)
        self.step.sync_to_end(p)
        self.roll.fit_to_notes()
        self.changed("notes")
        self._update_undo_buttons()
        first = "keys" not in self.badges
        self.award("keys", big=first)
        self.overlay.confetti(160 if first else 80)
        self.overlay.banner("You played that yourself!",
                            f"{len(notes)} notes recorded. Press play to hear it with the band – "
                            "or press Record to try another take.", seconds=4.2)
        if nudged:
            QTimer.singleShot(1200, lambda: self.overlay.toast(
                f"I nudged {nudged} note{'s' if nudged != 1 else ''} into the key. "
                "Untick Magic Snap if you want them exactly as you played them.", 6))
        self._sync_cursor()

    # ================================================================ files
    def _default_dir(self) -> str:
        d = QStandardPaths.writableLocation(QStandardPaths.MusicLocation) or str(Path.home())
        return d

    def _ask_save(self, title, ext, filt) -> str | None:
        last = Path(str(self.settings.value("last_dir", self._default_dir())))
        start = str(last / f"{_safe_name(self.project.title)}.{ext}")
        path, _ = QFileDialog.getSaveFileName(self, title, start, filt)
        if not path:
            return None
        if not path.lower().endswith("." + ext):
            path += "." + ext
        self.settings.setValue("last_dir", str(Path(path).parent))
        return path

    def _after_export(self, path: str, what: str):
        self.flags["exported"] = True
        self.refresh_progress()
        first = "exported" not in self.badges
        self.award("exported")
        self.overlay.confetti(200 if first else 90)
        self.overlay.banner("Saved!", f"{what} is ready: {Path(path).name}", seconds=3.4)
        box = QMessageBox(self)
        box.setWindowTitle("Saved")
        box.setText(f"{what} saved to:\n{path}")
        open_btn = box.addButton("Show in folder", QMessageBox.ActionRole)
        box.addButton("OK", QMessageBox.AcceptRole)
        QTimer.singleShot(900, lambda: (box.exec(), box.clickedButton() is open_btn and
                                        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))))

    def export_mp3(self):
        if not self.project.notes:
            self.overlay.toast("Draw a tune first – there's nothing to export yet!")
            return
        path = self._ask_save("Save as MP3", "mp3", "MP3 audio (*.mp3)")
        if not path:
            return

        def go(audio):
            try:
                audio_export.write_mp3(audio, path, 192, self.project.title)
            except Exception as ex:
                QMessageBox.warning(self, "Couldn't save MP3", str(ex))
                return
            self._after_export(path, "Your MP3")
        self.ensure_audio(go)

    def export_wav(self):
        if not self.project.notes:
            self.overlay.toast("Draw a tune first – there's nothing to export yet!")
            return
        path = self._ask_save("Save as WAV", "wav", "WAV audio (*.wav)")
        if not path:
            return

        def go(audio):
            try:
                audio_export.write_wav(audio, path)
            except Exception as ex:
                QMessageBox.warning(self, "Couldn't save WAV", str(ex))
                return
            self._after_export(path, "Your WAV file")
        self.ensure_audio(go)

    def export_midi(self):
        if not self.project.notes:
            self.overlay.toast("Draw a tune first – there's nothing to export yet!")
            return
        path = self._ask_save("Save as MIDI", "mid", "MIDI file (*.mid *.midi)")
        if not path:
            return
        try:
            midi_export.export_midi(self.project, path)
        except Exception as ex:
            QMessageBox.warning(self, "Couldn't save MIDI", str(ex))
            return
        self._after_export(path, "Your MIDI file")

    def save_project(self, as_new: bool = False):
        if self.file_path is None or as_new:
            path = self._ask_save("Save project", "tspark", "TuneSpark project (*.tspark)")
            if not path:
                return
            self.file_path = Path(path)
        self.project.save(self.file_path)
        self.overlay.toast(f"Project saved: {self.file_path.name}")

    def open_project(self):
        last = str(self.settings.value("last_dir", self._default_dir()))
        path, _ = QFileDialog.getOpenFileName(self, "Open project", last, "TuneSpark project (*.tspark);;All files (*)")
        if not path:
            return
        try:
            p = Project.load(path)
        except Exception as ex:
            QMessageBox.warning(self, "Couldn't open that file", str(ex))
            return
        self.file_path = Path(path)
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.adopt(p)
        self.go_step(2)

    def new_project(self):
        if self.project.notes:
            r = QMessageBox.question(self, "Start a new song?", "Your current song will be replaced (it's autosaved, though).")
            if r != QMessageBox.Yes:
                return
            self.autosave()
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.file_path = None
        self.adopt(Project())
        self.go_step(1)

    # ---- autosave
    def _autosave_path(self) -> Path:
        d = Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation) or Path.home() / ".tunespark")
        d.mkdir(parents=True, exist_ok=True)
        return d / "autosave.tspark"

    def autosave(self):
        try:
            if self.project.notes:
                self.project.save(self._autosave_path())
        except Exception:
            pass

    def _restore_autosave(self):
        try:
            path = self._autosave_path()
            if path.exists() and not QApplication.instance().property("fresh"):
                p = Project.load(path)
                if p.notes:
                    self.project = p
                    self.roll.set_project(p)
                    self.roll.fit_to_notes()
                    self.flags["setup"] = True
                    QTimer.singleShot(600, lambda: self.overlay.toast("Welcome back! I kept your last song."))
        except Exception:
            pass

    def show_welcome(self):
        d = WelcomeDialog(self)
        d.exec()
        self.settings.setValue("welcomed", True)
        if d.choice == WelcomeDialog.EXAMPLE:
            self._load_example("ode")
        else:
            self.go_step(1)

    # ================================================================ import / play-along / touch
    def _learn_active(self) -> bool:
        return self.mode_stack.currentIndex() == 1

    def set_mode_page(self, k: int):
        if k == 1:
            if self.engine.playing:
                self.engine.stop(emit=False)
                self.play_btn.setText("▶")
                self.roll.playhead = None
                self.roll.viewport().update()
        else:
            self.learn.pause()
        self.mode_stack.setCurrentIndex(k)
        self.compose_btn.setChecked(k == 0)
        self.play_along_btn.setChecked(k == 1)

    def open_song_file(self):
        last = str(self.settings.value("import/song", self._default_dir()))
        path, _ = QFileDialog.getOpenFileName(
            self, "Open a song to play along", last,
            "Songs (*.mid *.midi *.kar *.musicxml *.xml *.mxl);;MIDI (*.mid *.midi *.kar);;MusicXML (*.musicxml *.xml *.mxl);;All files (*)")
        if path:
            self.settings.setValue("import/song", str(Path(path).parent))
            self.load_song_path(path)

    def load_song_path(self, path: str):
        from ..song import MidiImportError, song_from_midi
        from ..musicxml import MusicXmlError, song_from_musicxml
        ext = Path(path).suffix.lower()
        try:
            if ext in (".mxl", ".musicxml", ".xml"):
                song = song_from_musicxml(path, title=Path(path).stem)
            else:
                song = song_from_midi(path, title=Path(path).stem)
        except (MidiImportError, MusicXmlError) as ex:
            QMessageBox.warning(self, "Couldn't open that song", str(ex))
            return
        except Exception as ex:
            QMessageBox.warning(self, "Couldn't open that song", f"Something went wrong reading that file.\n{ex}")
            return
        self.show_song(song)

    def show_song(self, song):
        self.learn.load(song)
        self.set_mode_page(1)
        self.overlay.toast(f"🎼 {song.title}: {song.note_count} notes. Press ▶ – the keys light up as you go!", 5)

    def _learn_to_project(self):
        from ..song import song_to_project
        song = self.learn.song
        if song is None:
            return
        try:
            p, info = song_to_project(song)
        except ValueError as ex:
            QMessageBox.information(self, "Can't edit this one", str(ex))
            return
        if self.project.notes:
            r = QMessageBox.question(self, "Replace your current song?",
                                     "Your current song will be replaced by this tune (it's autosaved, and you can undo).")
            if r != QMessageBox.Yes:
                return
        self.push_undo()
        self.adopt(p)
        self.set_mode_page(0)
        self.go_step(2)
        extra = f" The other {info['other_tracks']} part(s) weren't copied." if info["other_tracks"] else ""
        self.overlay.toast(f"✏️ Opened the melody from “{info['track']}” ({info['notes']} notes).{extra}", 6)

    def _learn_export(self):
        song = self.learn.song
        if song is None:
            return
        last = Path(str(self.settings.value("last_dir", self._default_dir())))
        path, _ = QFileDialog.getSaveFileName(self, "Save as MIDI", str(last / f"{_safe_name(song.title)}.mid"), "MIDI file (*.mid *.midi)")
        if not path:
            return
        if not path.lower().endswith((".mid", ".midi")):
            path += ".mid"
        try:
            song.save_midi(path)
        except Exception as ex:
            QMessageBox.warning(self, "Couldn't save MIDI", str(ex))
            return
        self.overlay.toast(f"Saved {Path(path).name}", 3)

    def _learn_live(self, pitch: int, vel: int):
        import numpy as np
        a = synth.render_note("soft_piano", int(pitch), 0.9, int(vel), 0.5, 0.5) * (0.3 + 0.7 * vel / 127.0)
        self.engine.preview(np.stack([a, a], axis=1).astype(np.float32))

    # ---- on-screen + hardware keys
    def _screen_on(self, pitch: int, vel: int):
        self._midi_on(pitch - 12 * self.kb.octave, vel, time.monotonic())

    def _screen_off(self, pitch: int):
        self._midi_off(pitch - 12 * self.kb.octave, time.monotonic())

    def _hw_on(self, raw: int, vel: int, t: float):
        if self._learn_active():
            self.learn.external_key(raw, True, vel)
            return
        if self.screen_keys.isVisible():
            self.screen_keys.keys.set_pressed(max(0, min(127, raw + 12 * self.kb.octave)), True)
        self._midi_on(raw, vel, t)

    def _hw_off(self, raw: int, t: float):
        if self._learn_active():
            self.learn.external_key(raw, False)
            return
        if self.screen_keys.isVisible():
            self.screen_keys.keys.set_pressed(max(0, min(127, raw + 12 * self.kb.octave)), False)
        self._midi_off(raw, t)

    def _toggle_screen_keys(self, on: bool):
        self.screen_keys.setVisible(on)
        if on and not self.kb_btn.isChecked():
            self.kb_btn.blockSignals(True)
            self.kb_btn.setChecked(True)
            self.kb_btn.blockSignals(False)
            self._toggle_kb_bar(True)
            self.kb_btn.blockSignals(True); self.kb_btn.setChecked(False); self.kb_btn.blockSignals(False)
        self._sync_kb_simple()
        self.screen_keys.keys.scale_pcs = set(self.project.key.scale) if on else set()
        self.screen_keys.keys.clear_pressed()

    # ---- the three importers
    def import_audio(self, path: str = ""):
        from .import_dialogs import AudioToMidiDialog
        d = AudioToMidiDialog(self, path)
        if d.exec() and d.song is not None:
            self._after_import(d.song, d.action)

    def import_sheet(self, path: str = ""):
        from .import_dialogs import ScanSheetDialog
        d = ScanSheetDialog(self, path)
        if d.exec() and d.song is not None:
            self._after_import(d.song, d.action)

    def import_chord_sheet(self, path: str = ""):
        from .import_dialogs import ChordSheetDialog
        d = ChordSheetDialog(self, path)
        if not d.exec():
            return
        if d.action == "edit" and d.project is not None:
            self.push_undo()
            self.adopt(d.project)
            self.set_mode_page(0)
            self.go_step(3)
            inf = d.info_dict
            msg = f"✏️ {inf['chords']} chords are in – add a melody on top, or press play."
            if inf.get("cut"):
                msg += f" ({inf['cut']} chords were past 64 bars and left out.)"
            self.overlay.toast(msg, 6)
        elif d.action == "learn" and d.song is not None:
            self.show_song(d.song)

    def _after_import(self, song, action: str):
        self.learn.load(song)
        if action == "learn":
            self.show_song(song)
        elif action == "edit":
            self._learn_to_project()
        elif action == "save":
            self._learn_export()
            self.set_mode_page(1)

    # ---- drag & drop
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if not urls:
            return
        path = urls[0]
        ext = Path(path).suffix.lower()
        if ext in (".mid", ".midi", ".kar", ".mxl", ".musicxml", ".xml"):
            self.load_song_path(path)
        elif ext in (".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".opus", ".wma"):
            self.import_audio(path)
        elif ext in (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp", ".pdf"):
            box = QMessageBox(self)
            box.setWindowTitle("What is it?")
            box.setText("Is this sheet music or a chord chart?")
            a = box.addButton("🎼 Sheet music", QMessageBox.AcceptRole)
            b = box.addButton("🎤 Chord chart", QMessageBox.AcceptRole)
            box.addButton("Cancel", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is a:
                self.import_sheet(path)
            elif box.clickedButton() is b:
                self.import_chord_sheet(path)
        else:
            self.overlay.toast("I can open MIDI, MusicXML, audio files, and pictures of music.", 4)

    # ---- touch / tablet
    def set_touch(self, on: bool, save: bool = True):
        self.touch_on = on
        if save:
            self.settings.setValue("touch", "on" if on else "off")
        touch.apply(self, on)
        self._compact_on = None
        self._relayout()
        if hasattr(self, "touch_action"):
            self.touch_action.blockSignals(True)
            self.touch_action.setChecked(on)
            self.touch_action.blockSignals(False)

    def toggle_fullscreen(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def _relayout(self):
        compact = self.width() < 1000 or (getattr(self, "touch_on", False) and self.width() < 1340)
        if compact != getattr(self, "_compact_on", None):
            self._compact_on = compact
            self._compact(compact)

    def _compact(self, narrow: bool):
        """Shorter labels on narrow screens so the top rows fit."""
        short = ["Mood", "Tune", "Chords", "Band", "Share"]
        for b, (n, name), sh in zip(self.step_btns, STEPS, short):
            b.setText(f"{n} {sh}" if narrow else f"{n}  {name}")
        self.compose_btn.setText("✍️" if narrow else "✍️ Compose")
        self.play_along_btn.setText("🎼" if narrow else "🎼 Play-along")
        for b in self.tool_group.buttons():
            if not hasattr(b, "_full"):
                b._full = b.text()
            b.setText(b._full.split()[0] if narrow else b._full)
        for cb, full, sm in ((self.magic_cb, "✨ Magic Snap", "✨ Snap"), (self.names_cb, "Names", "Abc")):
            cb.setText(sm if narrow else full)
        self.kb_btn.setText("🔌 MIDI" if narrow else "🎹 Keys")
        self.screen_btn.setText("🎹 Piano" if narrow else "🎹 On-screen")
        self.names_cb.setVisible(not narrow)
        self.zoom_label.setVisible(not narrow)
        for i, (full, sm) in enumerate((("Eighth notes", "1/8"), ("Quarter notes", "1/4"), ("Sixteenth notes", "1/16"))):
            self.grid_combo.setItemText(i, sm if narrow else full)

    def _cancel_gesture(self):
        if self.undo_stack:
            self.undo_stack.pop()
        self._update_undo_buttons()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not hasattr(self, "split"):
            return
        narrow = self.width() < 1000
        if narrow != getattr(self, "_narrow", None):
            self._narrow = narrow
            touch.narrow_layout(self, narrow)
        compact = narrow or (getattr(self, "touch_on", False) and self.width() < 1340)
        if compact != getattr(self, "_compact_on", None):
            self._compact_on = compact
            self._compact(compact)

    def closeEvent(self, e):
        for k, v in self.kb.state().items():
            self.settings.setValue(f"kb/{k}", v)
        rt = getattr(self, "_rec_thread", None)
        if rt and rt.isRunning():
            rt.cancel()
            rt.wait(2000)
        self.midi.stop()
        if self._warm and self._warm.isRunning():
            self._warm.requestInterruption()
            self._warm.wait(1500)
        self.engine.shutdown()
        self.autosave()
        if self.render_thread and self.render_thread.isRunning():
            self.render_thread.cancel()
            self.render_thread.wait(2000)
        super().closeEvent(e)

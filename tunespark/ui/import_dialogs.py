"""Import dialogs: audio -> MIDI, sheet-music scan, chord-sheet scan."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QThread, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSlider,
                               QSpinBox, QStackedWidget, QTabWidget, QVBoxLayout, QWidget)

from ..song import Song
from . import theme as T


class Worker(QThread):
    say = Signal(str)
    frac = Signal(float)
    ok = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def cancelled(self) -> bool:
        return self._cancel

    def run(self):
        try:
            r = self.fn(self)
        except Exception as ex:
            if type(ex).__name__ == "Cancelled":
                self.failed.emit("")
            else:
                import traceback
                traceback.print_exc()
                self.failed.emit(str(ex) or type(ex).__name__)
            return
        if not self._cancel:
            self.ok.emit(r)


def _label(text, name=None, wrap=True):
    l = QLabel(text)
    l.setWordWrap(wrap)
    if name:
        l.setObjectName(name)
    return l


def _pick_file(parent, title, filt, key) -> str:
    s = QSettings("TuneSpark", "TuneSpark")
    last = str(s.value(f"import/{key}", str(Path.home())))
    path, _ = QFileDialog.getOpenFileName(parent, title, last, filt)
    if path:
        s.setValue(f"import/{key}", str(Path(path).parent))
    return path


class _Base(QDialog):
    def __init__(self, parent, title: str):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.worker: Worker | None = None
        self.song: Song | None = None
        self.project = None
        self.action = ""                      # "learn" | "edit" | "save"
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(18, 16, 18, 16)
        self.v.setSpacing(10)
        h = _label(title, "h1")
        self.v.addWidget(h)

    def _bar(self):
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(10)
        self.bar.hide()
        self.state = _label("", "muted")
        self.v.addWidget(self.bar)
        self.v.addWidget(self.state)

    def _run(self, fn, done):
        if self.worker and self.worker.isRunning():
            return
        self.worker = Worker(fn, self)
        self.worker.say.connect(self.state.setText)
        self.worker.frac.connect(lambda f: (self.bar.setRange(0, 100), self.bar.setValue(int(f * 100))))
        self.worker.ok.connect(done)
        self.worker.failed.connect(self._failed)
        self.bar.setValue(0)
        self.bar.show()
        self.worker.start()

    def _failed(self, msg: str):
        self.bar.hide()
        self._busy(False)
        self.state.setText(f"<span style='color:{T.WARN}'>{msg}</span>" if msg else "Stopped.")

    def _busy(self, on: bool):
        pass

    def reject(self):
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(4000)
        super().reject()

    def done_with(self, action: str):
        self.action = action
        self.accept()


# ======================================================================================= audio -> MIDI
class AudioToMidiDialog(_Base):
    def __init__(self, parent, path: str = ""):
        super().__init__(parent, "🎧  Audio → MIDI")
        self.v.addWidget(_label("Turn a recording (MP3, WAV, FLAC, M4A…) into notes you can play along with, edit or "
                                "export. It works best with one instrument at a time – piano, guitar or a single melody "
                                "– and is least reliable with dense full-band mixes.", "muted"))
        r = QHBoxLayout()
        self.file_lbl = QLabel(path or "No file chosen")
        self.file_lbl.setWordWrap(True)
        self.path = path
        b = QPushButton("Choose audio file…")
        b.clicked.connect(self._choose)
        r.addWidget(self.file_lbl, 1)
        r.addWidget(b)
        self.v.addLayout(r)

        from ..transcribe import PRESET_LABELS
        self.preset = QComboBox()
        for k, lab in PRESET_LABELS.items():
            self.preset.addItem(lab, k)
        row = QHBoxLayout()
        row.addWidget(QLabel("What am I listening to?"))
        row.addWidget(self.preset, 1)
        self.v.addLayout(row)

        row = QHBoxLayout()
        row.addWidget(QLabel("Notes to catch"))
        self.sens = QSlider(Qt.Horizontal)
        self.sens.setRange(0, 100)
        self.sens.setValue(50)
        self.sens.setToolTip("Left: only the surest notes.  Right: catch everything (more false notes).")
        row.addWidget(QLabel("only sure ones"))
        row.addWidget(self.sens, 1)
        row.addWidget(QLabel("everything"))
        self.v.addLayout(row)

        row = QHBoxLayout()
        self.quant = QComboBox()
        for lab, k in (("Keep exactly as played", "off"), ("Tidy to eighth notes", "1/8"),
                       ("Tidy to sixteenth notes", "1/16"), ("Tidy to quarter notes", "1/4")):
            self.quant.addItem(lab, k)
        row.addWidget(QLabel("Timing"))
        row.addWidget(self.quant, 1)
        self.v.addLayout(row)

        row = QHBoxLayout()
        self.bpm_known = QCheckBox("I know the tempo:")
        self.bpm = QSpinBox()
        self.bpm.setRange(40, 240)
        self.bpm.setValue(100)
        self.bpm.setEnabled(False)
        self.bpm_known.toggled.connect(self.bpm.setEnabled)
        row.addWidget(self.bpm_known)
        row.addWidget(self.bpm)
        row.addStretch(1)
        self.hands = QCheckBox("Split into left / right hand")
        self.hands.setChecked(True)
        row.addWidget(self.hands)
        self.v.addLayout(row)

        self.go = QPushButton("🎧  Find the notes")
        self.go.setObjectName("primary")
        self.go.clicked.connect(self._start)
        self.v.addWidget(self.go)
        self._bar()
        self.result_box = QFrame(objectName="card")
        rv = QVBoxLayout(self.result_box)
        self.result_lbl = _label("")
        self.result_lbl.setTextFormat(Qt.RichText)
        rv.addWidget(self.result_lbl)
        br = QHBoxLayout()
        for text, act in (("🎼 Play along", "learn"), ("✏️ Edit the tune", "edit"), ("💾 Save MIDI", "save")):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, a=act: self.done_with(a))
            br.addWidget(b)
        rv.addLayout(br)
        self.result_box.hide()
        self.v.addWidget(self.result_box)
        self.resize(560, 10)
        if path:
            self._choose(path)

    def _choose(self, path=None):
        if not isinstance(path, str) or not path:
            path = _pick_file(self, "Choose a recording", "Audio (*.mp3 *.wav *.flac *.ogg *.m4a *.aac *.opus *.wma);;All files (*)", "audio")
        if path:
            self.path = path
            self.file_lbl.setText(os.path.basename(path))

    def _busy(self, on):
        self.go.setEnabled(not on)

    def _start(self):
        if not self.path:
            self._choose()
            if not self.path:
                return
        from ..transcribe import Options, transcribe_file
        o = Options(preset=self.preset.currentData(), sensitivity=self.sens.value() / 100.0,
                    quantize=self.quant.currentData(), split_hands=self.hands.isChecked(),
                    bpm=float(self.bpm.value()) if self.bpm_known.isChecked() else None)
        self.result_box.hide()
        self._busy(True)
        path = self.path

        def job(w: Worker):
            return transcribe_file(path, o, progress=lambda f, m: (w.frac.emit(f), w.say.emit(m)), cancel=w.cancelled)
        self._run(job, self._done)

    def _done(self, res):
        self._busy(False)
        self.bar.hide()
        self.state.setText("")
        self.song = res.song
        n = res.song.note_count
        t = res.tempo
        tempo_txt = f"{res.song.bpm:.0f} bpm" + ("" if (t is None or t.confident) else " <span style='color:%s'>(a guess)</span>" % T.WARN)
        warn = ""
        if n == 0:
            warn = f"<br><span style='color:{T.WARN}'>I couldn't hear any clear notes. Try a higher 'notes to catch' setting.</span>"
        elif n > 40 * max(1.0, res.seconds_audio / 10):
            warn = f"<br><span style='color:{T.WARN}'>That's a lot of notes – it may be a busy mix. Lower 'notes to catch' for a cleaner result.</span>"
        self.result_lbl.setText(f"<b>Found {n} notes</b> in {res.seconds_audio:.0f} s of audio · {tempo_txt} · "
                                f"{res.song.key_label()} · took {res.seconds_taken:.0f} s{warn}")
        self.result_box.show()


# =================================================================================== sheet-music scan
class ScanSheetDialog(_Base):
    def __init__(self, parent, path: str = ""):
        super().__init__(parent, "📷  Scan sheet music")
        from ..scan import sheet
        self.sheet = sheet
        self.v.addWidget(_label("Take a straight-on, well-lit photo of printed sheet music (or choose a scan / PDF) and I'll "
                                "turn it into notes. Printed piano or lead-line music works best; handwriting and very "
                                "busy scores often need fixing afterwards.", "muted"))
        self.path = path
        r = QHBoxLayout()
        self.file_lbl = QLabel(os.path.basename(path) if path else "No picture chosen")
        r.addWidget(self.file_lbl, 1)
        b = QPushButton("Choose picture / PDF…")
        b.clicked.connect(self._choose)
        r.addWidget(b)
        self.v.addLayout(r)
        self.install_box = QFrame(objectName="card")
        iv = QVBoxLayout(self.install_box)
        iv.addWidget(_label("<b>One-time setup:</b> the sheet-music reader (an open-source program called <i>homr</i>, "
                            "AGPL-3.0 licence) isn't installed yet. It downloads about 1 GB once and then works offline."))
        self.install_btn = QPushButton("⬇️  Install the reader")
        self.install_btn.clicked.connect(self._install)
        iv.addWidget(self.install_btn)
        self.v.addWidget(self.install_box)
        self.go = QPushButton("📷  Read the music")
        self.go.setObjectName("primary")
        self.go.clicked.connect(self._start)
        self.v.addWidget(self.go)
        self._bar()
        self.result_box = QFrame(objectName="card")
        rv = QVBoxLayout(self.result_box)
        self.result_lbl = _label("")
        self.result_lbl.setTextFormat(Qt.RichText)
        rv.addWidget(self.result_lbl)
        br = QHBoxLayout()
        for text, act in (("🎼 Play along", "learn"), ("✏️ Edit the tune", "edit"), ("💾 Save MIDI", "save")):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, a=act: self.done_with(a))
            br.addWidget(b)
        rv.addLayout(br)
        self.result_box.hide()
        self.v.addWidget(self.result_box)
        self.resize(560, 10)
        self._refresh()

    def _refresh(self):
        ok = self.sheet.scanner_installed()
        self.install_box.setVisible(not ok)
        self.go.setEnabled(ok)

    def _choose(self):
        p = _pick_file(self, "Choose sheet music", "Pictures and PDFs (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp *.pdf);;All files (*)", "sheet")
        if p:
            self.path = p
            self.file_lbl.setText(os.path.basename(p))

    def _busy(self, on):
        self.go.setEnabled(not on and self.sheet.scanner_installed())
        self.install_btn.setEnabled(not on)

    def _install(self):
        self._busy(True)
        sheet = self.sheet

        def job(w: Worker):
            w.frac.emit(0.0)
            sheet.install_scanner(progress=w.say.emit, cancel=w.cancelled)
            return True

        def done(_):
            self.bar.hide()
            self.state.setText("✅ Installed! Choose a picture and press 'Read the music'.")
            self._busy(False)
            self._refresh()
        self._run(job, done)
        self.bar.setRange(0, 0)           # busy indicator

    def _start(self):
        if not self.path:
            self._choose()
            if not self.path:
                return
        self.result_box.hide()
        self._busy(True)
        path, sheet = self.path, self.sheet

        def job(w: Worker):
            return sheet.scan(path, progress=w.say.emit, cancel=w.cancelled)
        self._run(job, self._done)
        self.bar.setRange(0, 0)

    def _done(self, res):
        song, warns = res
        self._busy(False)
        self.bar.hide()
        self.state.setText("")
        self.song = song
        w = "".join(f"<br><span style='color:{T.WARN}'>{x}</span>" for x in warns)
        self.result_lbl.setText(f"<b>Read “{song.title}”</b> – {song.note_count} notes in {len(song.tracks)} track(s), "
                                f"{song.key_label()}, {song.ts_num}/{song.ts_den}, {song.bpm:.0f} bpm.{w}<br>"
                                f"<span style='color:{T.MUTED}'>Reading printed music is never perfect – play along and "
                                "listen for wrong notes, then fix them in the editor.</span>")
        self.result_box.show()


# ===================================================================================== chord-sheet scan
class ChordSheetDialog(_Base):
    def __init__(self, parent, path: str = ""):
        super().__init__(parent, "🎤  Scan a chord sheet")
        from ..scan import chordsheet as cs
        self.cs = cs
        self.sheet = None
        self.v.addWidget(_label("Photograph or choose a worship chord chart (chords written above the words). I'll read it, "
                                "line the chords up with the lyrics and let you fix anything before turning it into a "
                                "song. You can also paste the text.", "muted"))
        r = QHBoxLayout()
        self.file_lbl = QLabel(os.path.basename(path) if path else "No picture chosen")
        self.path = path
        r.addWidget(self.file_lbl, 1)
        b = QPushButton("Choose picture / PDF…")
        b.clicked.connect(self._choose)
        r.addWidget(b)
        self.read_btn = QPushButton("🔎 Read it")
        self.read_btn.setObjectName("primary")
        self.read_btn.clicked.connect(self._start)
        r.addWidget(self.read_btn)
        self.v.addLayout(r)
        self._bar()
        from . import theme
        self.edit = QPlainTextEdit()
        self.edit.setPlaceholderText("Paste a chord sheet here, or scan one above.\n\nChords can be above the words:\n\n"
                                     "G        D/F#     Em7\nEvery morning brings a new day\n\n"
                                     "…or inline, ChordPro style:   [G]Every mor[D/F#]ning")
        f = self.edit.font()
        f.setFamily("DejaVu Sans Mono")
        f.setStyleHint(f.StyleHint.Monospace)
        self.edit.setFont(f)
        self.edit.setMinimumHeight(240)
        self.edit.textChanged.connect(self._text_changed)
        self.v.addWidget(self.edit, 1)
        pr = QHBoxLayout()
        self.convert_btn = QPushButton("Turn pasted text into chords")
        self.convert_btn.setToolTip("Use this for text with chords above the words (pasted from a website or PDF).")
        self.convert_btn.clicked.connect(self._convert_pasted)
        pr.addWidget(self.convert_btn)
        pr.addStretch(1)
        self.v.addLayout(pr)
        self.info = _label("")
        self.info.setTextFormat(Qt.RichText)
        self.v.addWidget(self.info)
        self.sec_list = QListWidget()
        self.sec_list.setMaximumHeight(110)
        self.sec_list.setToolTip("Tick the parts you want in your song.")
        self.v.addWidget(_label("Parts to include:", "muted"))
        self.v.addWidget(self.sec_list)
        br = QHBoxLayout()
        for text, act in (("✏️ Make my song", "edit"), ("🎼 Play the chords along", "learn")):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, a=act: self._finish(a))
            br.addWidget(b)
        self.v.addLayout(br)
        self.resize(640, 720)
        self._lock = False
        if path:
            self._start()

    # ---- helpers
    def _choose(self):
        p = _pick_file(self, "Choose a chord sheet", "Pictures and PDFs (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp *.pdf);;All files (*)", "chords")
        if p:
            self.path = p
            self.file_lbl.setText(os.path.basename(p))
            self._start()

    def _busy(self, on):
        self.read_btn.setEnabled(not on)

    def _start(self):
        if not self.path:
            self._choose()
            return
        from ..scan import ocr
        if ocr.available() is None:
            self.state.setText("<span style='color:%s'>Reading pictures needs the OCR add-on: "
                               "<b>pip install rapidocr-onnxruntime</b>. You can still paste the text below.</span>" % T.WARN)
            return
        path, cs = self.path, self.cs
        self._busy(True)

        def job(w: Worker):
            import tempfile
            w.say.emit("Reading the page…")
            with tempfile.TemporaryDirectory(prefix="tunespark_ocr_") as td:
                if path.lower().endswith(".pdf"):
                    imgs = ocr.pdf_to_images(path, td)
                else:
                    imgs = [path]
                sheets = []
                for im in imgs:
                    if w.cancelled():
                        return None
                    rows = cs.rows_from_boxes(ocr.ocr_image(im))
                    sheets.append(cs.build_sheet(rows))
            if len(sheets) == 1:
                return cs.to_chordpro(sheets[0]), sheets[0].warnings
            text = "\n".join(cs.to_chordpro(s) for s in sheets)
            return text, sum((s.warnings for s in sheets), [])
        self._run(job, self._read_done)
        self.bar.setRange(0, 0)

    def _read_done(self, res):
        self._busy(False)
        self.bar.hide()
        text, warns = res
        self._lock = True
        self.edit.setPlainText(text)
        self._lock = False
        self.state.setText("".join(f"<span style='color:{T.WARN}'>• {w}</span><br>" for w in warns))
        self._text_changed()

    def _convert_pasted(self):
        cs = self.cs
        t = self.edit.toPlainText()
        if "[" in t and "]" in t:
            return
        sh = cs.build_sheet(cs.rows_from_text(t))
        self._lock = True
        self.edit.setPlainText(cs.to_chordpro(sh))
        self._lock = False
        self.state.setText("".join(f"<span style='color:{T.WARN}'>• {w}</span><br>" for w in sh.warnings))
        self._text_changed()

    def _text_changed(self):
        if self._lock:
            return
        cs = self.cs
        t = self.edit.toPlainText()
        if not t.strip():
            self.sheet = None
            self.info.setText("")
            self.sec_list.clear()
            return
        self.sheet = cs.from_chordpro(t)
        seq, warn = cs.sheet_chords(self.sheet, None, cs.key_root_of(self.sheet)[0])
        bad = sum(1 for _s, ln in ((s, l) for s in self.sheet.sections for l in s.lines) for _i, c in ln.chords if c.startswith("?"))
        keep = {self.sec_list.item(i).text(): self.sec_list.item(i).checkState() for i in range(self.sec_list.count())}
        self.sec_list.clear()
        for s in self.sheet.sections:
            nm = s.name or "(start)"
            if not any(l.chords for l in s.lines):
                continue
            it = QListWidgetItem(nm)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(keep.get(nm, Qt.Checked))
            self.sec_list.addItem(it)
        self.info.setText(f"<b>{len(seq)}</b> chords in {self.sec_list.count()} part(s)"
                          + (f" · key {self.sheet.key}" if self.sheet.key else "")
                          + (f" · <span style='color:{T.WARN}'>{bad} unreadable chord(s) – look for “?”</span>" if bad else "")
                          + (f"<br><span style='color:{T.WARN}'>{warn[0]}</span>" if warn else ""))

    def selected_sections(self):
        names = set()
        for i in range(self.sec_list.count()):
            it = self.sec_list.item(i)
            if it.checkState() == Qt.Checked:
                names.add("" if it.text() == "(start)" else it.text())
        return names

    def _finish(self, act: str):
        if not self.sheet:
            self.state.setText("Nothing to use yet – scan or paste a chord sheet first.")
            return
        from ..scan import chordsong
        try:
            if act == "edit":
                self.project, self.info_dict = chordsong.sheet_to_project(self.sheet, self.selected_sections())
            else:
                self.song, self.info_dict = chordsong.sheet_to_song(self.sheet, self.selected_sections())
        except ValueError as ex:
            self.state.setText(f"<span style='color:{T.WARN}'>{ex}</span>")
            return
        self.done_with(act)

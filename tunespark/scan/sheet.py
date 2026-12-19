"""Sheet-music scanning: photo / scan / PDF  ->  notes.

The heavy lifting is done by `homr` (an open-source optical-music-recognition engine, AGPL-3.0).
Because of its licence TuneSpark does NOT bundle it: it is installed on demand into its own little
Python environment (see `install_scanner`), and TuneSpark talks to it only as a separate program.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from ..musicxml import MusicXmlError, song_from_musicxml
from ..song import Song, SongNote, SongTrack

SCANNER_DIR = Path(os.environ.get("TUNESPARK_SCANNER_DIR", Path.home() / ".local" / "share" / "tunespark" / "scanner"))
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
MAX_PAGES = 12


class ScanError(RuntimeError):
    pass


class Cancelled(Exception):
    pass


# ------------------------------------------------------------------ finding homr
def homr_path() -> str | None:
    cand = [os.environ.get("TUNESPARK_HOMR", ""), str(SCANNER_DIR / "bin" / "homr"),
            str(SCANNER_DIR / "Scripts" / "homr.exe"), shutil.which("homr") or ""]
    for c in cand:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def scanner_installed() -> bool:
    return homr_path() is not None


def _run(cmd, progress=None, cancel=None, timeout=1800, cwd=None) -> tuple[int, str]:
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=cwd, bufsize=1)
    tail: list[str] = []
    import threading, time
    out_lines: list[str] = []

    def reader():
        for line in p.stdout:                              # type: ignore[union-attr]
            line = line.rstrip()
            if line:
                out_lines.append(line[-300:])
                if progress:
                    progress(line[-120:])
    th = threading.Thread(target=reader, daemon=True)
    th.start()
    t0 = time.monotonic()
    while p.poll() is None:
        time.sleep(0.15)
        if cancel and cancel():
            p.kill()
            raise Cancelled()
        if time.monotonic() - t0 > timeout:
            p.kill()
            raise ScanError("That took too long, so I stopped it. Try a smaller or cleaner picture.")
    th.join(1)
    return p.returncode, "\n".join(out_lines[-40:])


def install_scanner(progress=None, cancel=None) -> None:
    """Create a private venv and install homr + download its models (needs internet, ~1 GB)."""
    py = sys.executable
    SCANNER_DIR.parent.mkdir(parents=True, exist_ok=True)
    steps = [
        ([py, "-m", "venv", str(SCANNER_DIR)], "Setting up a private Python…"),
        ([str(SCANNER_DIR / "bin" / "python"), "-m", "pip", "install", "--upgrade", "pip"], "Updating pip…"),
        ([str(SCANNER_DIR / "bin" / "python"), "-m", "pip", "install", "homr[cpu]"], "Downloading the scanner (a few minutes)…"),
        ([str(SCANNER_DIR / "bin" / "homr"), "--init"], "Downloading the music-reading models…"),
    ]
    for cmd, msg in steps:
        if progress:
            progress(msg)
        rc, out = _run(cmd, None, cancel, timeout=3600)
        if rc != 0:
            raise ScanError(f"The installer stopped at '{msg}'.\n{out[-600:]}")


# ------------------------------------------------------------------- pages
def prepare_pages(path: str, workdir: str, dpi: int = 300) -> list[str]:
    """Image / PDF -> list of PNG/JPEG page files inside workdir (EXIF-rotated, not too big)."""
    from PIL import Image, ImageOps
    ext = Path(path).suffix.lower()
    out: list[str] = []
    if ext == ".pdf":
        try:
            import pypdfium2 as pdfium
        except ImportError:
            raise ScanError("Reading PDFs needs the 'pypdfium2' package (pip install pypdfium2).")
        try:
            pdf = pdfium.PdfDocument(path)
        except Exception:
            raise ScanError("I couldn't open that PDF. Is it damaged or password-protected?")
        n = len(pdf)
        for i in range(min(n, MAX_PAGES)):
            img = pdf[i].render(scale=dpi / 72.0).to_pil().convert("RGB")
            f = os.path.join(workdir, f"page{i + 1:02d}.png")
            img.save(f)
            out.append(f)
        if n > MAX_PAGES:
            out.append("")      # sentinel -> caller warns (handled by scan())
        return out
    if ext not in IMAGE_EXT:
        raise ScanError("Please choose a photo/scan (PNG, JPG…) or a PDF.")
    try:
        img = Image.open(path)
        img = ImageOps.exif_transpose(img).convert("RGB")
    except Exception:
        raise ScanError("I couldn't open that picture.")
    w, h = img.size
    if max(w, h) > 4200:                              # homr is slow on huge photos
        s = 4200 / max(w, h)
        img = img.resize((int(w * s), int(h * s)), Image.LANCZOS)
    f = os.path.join(workdir, "page01.png")
    img.save(f)
    return [f]


_TEMPO_TITLE = re.compile(r"^\s*([A-Za-z.♩\u2669\u266a]{1,4})\s*=\s*(\d{2,3})\s*$")


def _fix_title_tempo(song: Song, filename: str):
    """homr reads a tempo marking like '♩.=60' as the title. Turn it back into a tempo."""
    m = _TEMPO_TITLE.match(song.title or "")
    if m:
        unit, val = m.group(1), float(m.group(2))
        song.title = Path(filename).stem[:60] or "Scanned score"
        mult = 1.5 if "." in unit else 1.0
        if song.ts_den == 8 and "." in unit:
            mult = 1.5
        song.tempo_map = [(0.0, max(30.0, min(240.0, val * mult)))]
    elif not song.title or song.title.lower().startswith("untitled"):
        song.title = Path(filename).stem[:60] or "Scanned score"


def append_song(a: Song, b: Song):
    """Put b after a (for multi-page scans). Tracks are matched by position."""
    bpb = a.beats_per_bar
    off = -(-a.total_beats // bpb) * bpb
    for i, tb in enumerate(b.tracks):
        if i < len(a.tracks):
            ta = a.tracks[i]
        else:
            ta = SongTrack(name=tb.name, program=tb.program, hand=tb.hand)
            a.tracks.append(ta)
        ta.notes.extend(SongNote(n.start + off, n.dur, n.pitch, n.vel) for n in tb.notes)


def scan(path: str, progress=None, cancel=None) -> tuple[Song, list[str]]:
    """Read a score. Returns (song, warnings)."""
    exe = homr_path()
    if exe is None:
        raise ScanError("The sheet-music reader isn't installed yet.")
    warnings: list[str] = []
    with tempfile.TemporaryDirectory(prefix="tunespark_scan_") as tmp:
        pages = prepare_pages(path, tmp)
        if pages and pages[-1] == "":
            pages.pop()
            warnings.append(f"Only the first {MAX_PAGES} pages were read.")
        song: Song | None = None
        for i, pg in enumerate(pages):
            if cancel and cancel():
                raise Cancelled()
            if progress:
                progress(f"Reading page {i + 1} of {len(pages)}… (about half a minute per page)")
            pdir = os.path.join(tmp, f"w{i}")
            os.makedirs(pdir)
            local = shutil.copy(pg, pdir)
            rc, out = _run([exe, local], None, cancel, timeout=1500, cwd=pdir)
            xml = next((str(p) for p in Path(pdir).glob("*.musicxml")), None)
            if rc != 0 or not xml:
                warnings.append(f"Page {i + 1}: couldn't find any music on it.")
                continue
            try:
                s = song_from_musicxml(xml, title=None)
            except MusicXmlError as e:
                warnings.append(f"Page {i + 1}: {e}")
                continue
            if song is None:
                song = s
                song.source = "scan"
            else:
                append_song(song, s)
        if song is None:
            raise ScanError("I couldn't read any music from that. A straight-on, well-lit picture of printed music works best.")
        _fix_title_tempo(song, path)
        for t in song.tracks:
            t.sort()
        song.source = "scan"
        return song, warnings

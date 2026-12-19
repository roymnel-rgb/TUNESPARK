# ✨ TuneSpark

Write your own songs on Linux, even if you've never played an instrument.

**Draw a tune → get chords that fit → pick a band → export MP3 or MIDI.**

TuneSpark is a beginner-first songwriting app in the spirit of Drawmusic Chordsong.
Everything you hear is made by TuneSpark's own built-in synthesizer, so there are no
sound fonts or plugins to install.

## Install

**Easiest (adds TuneSpark to your app menu, no sudo):**

```bash
tar xzf tunespark-1.2.tar.gz
cd tunespark
./install.sh
```

**Or run it straight from the folder:**

```bash
./run.sh
```

Needs Python 3.10+ with `venv` (`sudo apt install python3-venv` on Debian/Ubuntu).
The first run downloads PySide6 (Qt) – about 250 MB, one time.

If the window doesn't open on Ubuntu/Debian, add Qt's system libraries:

```bash
sudo apt install libxcb-cursor0 libegl1 libpulse0 libxkbcommon-x11-0 libasound2
```

Uninstall with `./uninstall.sh`.

## How to use it – five friendly steps

| Step | What you do |
|---|---|
| **1 Set the mood** | Pick a key (major = happy, minor = moody), speed and length. Or load an example tune. |
| **2 Draw your tune** | Click the grid to place notes. Drag sideways for longer notes. **Doodle** mode lets you scribble a melody and snaps it to the grid. **Magic Snap** only lets you pick notes that belong to the key. |
| **3 Add chords** | One button builds chords that fit your tune. Click any chord in the lane above the grid to swap it – you can hear each option as you hover and see how well it fits. Choose a strum/arpeggio style, bass line and drum beat. |
| **4 Pick your band** | One-click *vibes* (Sunny Pop, Dreamy Night, Cinematic, Lo-fi…) or choose each instrument yourself from ~65 sounds. Three sliders reshape any sound: **Brightness, Movement, Space**. |
| **5 Share** | Export **MP3**, **WAV** or a multi-track **MIDI** file (with chord markers, key and tempo), or save a `.tspark` project to keep editing. |

### The coach (step 2)

While you draw, TuneSpark checks your tune against simple rules of thumb and explains
in plain English what to change. Most tips have a **Show me** button (highlights the
notes) and a one-click **Fix it for me**:

* notes outside the key (with passing-note tolerance), and the raised 7th in minor
* leaps larger than an octave / sevenths, tritones
* too wide, too narrow, or extreme-register melodies
* the same note repeated too often
* not ending on the home note, or ending too short
* every note the same length; no room to breathe; no repeating idea (motif)
* notes that clash with the chord underneath (once chords exist)

It also tells you what's **working**, awards stars, and unlocks badges, because
finishing a song should feel like an achievement.

### Keyboard & mouse

`Space` play/stop · click = note · drag = longer · drag a note = move · right-click = delete ·
`↑/↓` change selected note · `Ctrl+Z` / `Ctrl+Shift+Z` undo/redo · `Ctrl+wheel` zoom · `Ctrl+S` save · `Ctrl+E` export MP3


## 🎹 Playing with a real MIDI keyboard (Yamaha, Casio, Roland, Korg…)

Plug your keyboard in with a USB cable and switch it on. TuneSpark finds it by itself
(click **🎹 Keys** above the piano roll if the panel isn't showing). It reconnects if you
unplug it, and remembers which keyboard you use. Nothing extra to install: it talks to
Linux's built-in ALSA MIDI system.

| Mode | What it does |
|---|---|
| **🎹 Note by note** | Each key you press lands on the grid at the gold cursor, then the cursor moves on. Pick a note length (or *Auto*, where the note lasts as long as you hold the key). **Sustain pedal = rest.** Press several keys together and the top one is the melody. Click the ruler to move the cursor. `Ctrl+Z` steps back one note. |
| **⏺ Record live** | Press **Record**, wait through the count-in, and play your tune in real time with the metronome and (if you already have chords) the band playing along. Press **■** or let it run to the end. Your timing is tidied to the grid you choose and Magic Snap nudges stray notes into the key. Recording over part of your tune replaces just that part, and one `Ctrl+Z` brings the old version back so you can do another take. |
| **🎼 Pick chords** | Hold a chord, let go: TuneSpark names it ("C major"), locks it into the bar under the cursor and moves on to the next bar. |

Good to know:
* **Octave** shifts everything up/down, handy on a small keyboard.
* **Hear TuneSpark's sound** plays your keys through the instrument you picked for *Your Tune*. Turn it off to hear
  only your keyboard's own speakers (zero delay).
* **Sound delay** (Record tab) compensates for how long audio takes to reach your ears. If recorded notes
  land a little late, raise it; a little early, lower it.
* Only MIDI channels 1-8 are used. Many keyboards send auto-accompaniment and drums on channels 9-16, which
  TuneSpark ignores so your backing styles don't get recorded as notes.
* If no keyboard shows up: `aconnect -l` (package `alsa-utils`) should list it. On PipeWire systems make sure
  `pipewire-alsa` is installed.

## 🎼 New in 1.2

### Play-along (the **🎼 Play-along** button at the top)
Open any **MIDI** (`.mid`, `.kar`) or **MusicXML** (`.musicxml`, `.mxl`) file (Import ▸ Open song, or just drag it in).
TuneSpark turns it into a piano roll of falling notes and **lights up the keys** on an on-screen piano.
* **Watch** – the song plays and the keys light up. **Wait for me** – the song pauses at every note until you press the lit keys
  (on the screen, with the mouse, by touch or on your real MIDI keyboard). **Keep up** – the song keeps going and you're scored.
* Right hand is gold, left hand cyan, backing parts are dim. Pick which tracks to show/hear, loop a section (A–B),
  slow down to 25 %, or choose a different instrument per track.
* **Edit as a tune** sends the main melody into the normal composer; **Save as MIDI** exports it.

### On-screen keyboard and tablets
* **🎹 On-screen** (above the roll) adds a multi-touch piano that works with Note by note, Record live and Pick chords.
* Touch mode switches on automatically on touch screens (View ▸ Touch mode): bigger buttons, tap to add a note, drag to stretch,
  **two fingers to pinch-zoom and scroll**, **long-press a note to delete it**, ✋ Move view tool. The layout adapts to portrait and landscape.

### Import ▸ Audio → MIDI
Drop in an MP3/WAV/FLAC/etc. TuneSpark finds the notes, chords, tempo and bars and gives you a piano roll to play along with, edit or save.
It uses Spotify's open-source *Basic Pitch* neural network (Apache-2.0, bundled, see `assets/models/NOTICE.txt`) with TuneSpark's own
windowing, note decoding, ghost-note/harmonic clean-up, tempo and bar detection.

**How accurate is it?** We can't compare with the commercial *Prism* (it publishes no method or numbers). On our own test set (known
songs rendered with TuneSpark's synth in 7 ensembles, scored with `mir_eval`, notes matched within 50 ms and exact pitch):

| Source | Note F1 |
|---|---|
| Piano | 0.96 |
| Guitar | 0.94 |
| Plucked | 0.93 |
| Flute (single line) | 0.78 |
| Organ | 0.65 |
| Full band | 0.55 |
| Strings | 0.33 |

Tempo was right (within 2 %) on 13 of 14 songs. **Expect good results on solo piano/guitar and clean melodies, much weaker on dense
mixes, bowed strings and bass.** These numbers are on synthetic audio, real recordings are harder. Always check the result and fix what's wrong in the editor.
Tweak *Sensitivity* and the *What is it?* preset in the import window if notes are missing or extra.

### Import ▸ Scan sheet music
Photo or PDF of printed sheet music → notes. This uses the open-source **homr** reader (AGPL-3.0), which isn't bundled: the scan window
offers a one-click install (about 1 GB of downloads), or run `./install_scanner.sh`. Printed, well-lit, straight pages work best; handwriting does not.
Check the result: a scanned page is never 100 %.

### Import ▸ Scan chord sheet
Photo, screenshot or PDF of a worship / band chord chart (or just paste the text) → chords over lyrics, section names, key and tempo.
You get an editable **ChordPro** text box to fix any misreads before it becomes a song. On our 27 test charts: **91 % of chords read exactly,
83 % on the right word**, section headings 100 %; monospace fonts and clean scans do best, tilted/small/low-quality photos worse. Chord-only lines,
`| C  G/B | Am |` bar lines, slash chords, sus/add/maj7 and Nashville numbers are understood.

## Sounds

The instrument families follow those of a PolyBrute 12-style polysynth
(Bass, Brass & Winds, Electric Piano, Keys, Organ, Pad, Strings, Lead, Sequence,
Sound Effects) plus four drum kits. They are original patches for TuneSpark's own
engine (subtractive, FM, additive and plucked-string synthesis with a ladder-style
filter, wavefolder, chorus and reverb) – not copies of Arturia presets, and not the
PolyBrute's analogue circuitry.

## Project layout

```
tunespark/theory.py      keys, chords, key detection
tunespark/analysis.py    the coach: rules, tips, one-click fixes
tunespark/chords.py      melody→chords (Viterbi), accompaniment, bass, drums
tunespark/instruments.py the sound library and "vibes"
tunespark/synth.py       the synthesizer + mixer + reverb
tunespark/midi_export.py standard MIDI file writer
tunespark/midi_in.py     MIDI keyboard input (ALSA via ctypes, auto-connect)
tunespark/takes.py       recording, quantising, step entry, chord capture
tunespark/audio_export.py WAV / MP3 (LAME via `lameenc`, ffmpeg fallback)
tunespark/song.py        multi-track song model, MIDI import/export
tunespark/musicxml.py    MusicXML reader
tunespark/songsynth.py   plays imported songs
tunespark/transcribe/    audio → MIDI (Basic Pitch model + our own decoding)
tunespark/scan/          sheet-music (homr) and chord-sheet (OCR) scanning
tunespark/ui/            Qt interface (learn.py = play-along, piano_keys.py, touch.py)
tests/                   `python -m pytest tests` · tests/bench_*.py = the accuracy benchmarks (need `pip install mir_eval`)
```

## Troubleshooting

* **No sound** – TuneSpark plays through Qt Multimedia (PulseAudio / PipeWire). If that
  fails it falls back to `pw-play`, `paplay`, `aplay` or `ffplay`. MP3/WAV/MIDI export always works.
* **"I can't reach Linux's MIDI system"** – `sudo apt install libasound2` (Fedora: `alsa-lib`) and restart.
* **"MP3 encoder missing"** – `pip install lameenc` (inside the TuneSpark venv) or `sudo apt install ffmpeg`.
* Autosave lives in `~/.local/share/TuneSpark/`; your songs go wherever you save them (default `~/Music`).

## Ideas for what's next

microphone (hum-to-notes) input, lyrics and lead-sheet export, song sections (verse/chorus), hardware-synth MIDI out (e.g. to a real PolyBrute), SoundFont-based acoustic sounds, ear-training mini-lessons. Contributions welcome.

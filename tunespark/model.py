"""Song data model + (de)serialisation."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path

from .theory import Chord, Key

TRACKS = ("melody", "chords", "bass", "drums")
TRACK_LABELS = {"melody": "Your Tune", "chords": "Chords", "bass": "Bass", "drums": "Drums"}


@dataclass
class Note:
    start: float          # in beats
    dur: float            # in beats
    pitch: int            # MIDI note number
    vel: int = 92
    id: int = 0

    @property
    def end(self) -> float:
        return self.start + self.dur


@dataclass
class ChordEvent:
    start: float
    dur: float
    root: int
    quality: str
    locked: bool = False   # True once the user picked it by hand

    @property
    def chord(self) -> Chord:
        return Chord(self.root, self.quality)

    @property
    def end(self) -> float:
        return self.start + self.dur


@dataclass
class TrackSetting:
    instrument: str
    volume: float = 0.8
    brightness: float = 0.5
    movement: float = 0.5
    space: float | None = None    # None -> use the instrument's own default
    mute: bool = False


def default_tracks() -> dict[str, TrackSetting]:
    return {
        "melody": TrackSetting("soft_lead", 0.9),
        "chords": TrackSetting("classic_ep", 0.75),
        "bass": TrackSetting("round_bass", 0.8),
        "drums": TrackSetting("kit_pop", 0.75),
    }


@dataclass
class Project:
    title: str = "My First Song"
    key_root: int = 0
    key_mode: str = "major"
    bpm: int = 100
    beats_per_bar: int = 4
    bars: int = 8
    notes: list[Note] = field(default_factory=list)
    chords: list[ChordEvent] = field(default_factory=list)
    chord_beats: float = 4.0            # how long each chord lasts
    rich_chords: bool = False           # allow 7th chords
    accomp_style: str = "gentle_arp"
    bass_style: str = "root_fifth"
    drum_style: str = "pop"
    tracks: dict[str, TrackSetting] = field(default_factory=default_tracks)
    vibe: str = ""
    _next_id: int = 1

    # ---- convenience ----
    @property
    def key(self) -> Key:
        return Key(self.key_root, self.key_mode)

    @property
    def total_beats(self) -> float:
        return float(self.bars * self.beats_per_bar)

    @property
    def seconds(self) -> float:
        return self.total_beats * 60.0 / self.bpm

    def new_id(self) -> int:
        self._next_id += 1
        return self._next_id

    def add_note(self, start: float, dur: float, pitch: int, vel: int = 92) -> Note:
        n = Note(start, dur, pitch, vel, self.new_id())
        self.notes.append(n)
        self.notes.sort(key=lambda x: (x.start, x.pitch))
        return n

    def sorted_notes(self) -> list[Note]:
        return sorted(self.notes, key=lambda n: (n.start, n.pitch))

    def chord_at(self, beat: float) -> ChordEvent | None:
        for c in self.chords:
            if c.start - 1e-6 <= beat < c.end - 1e-6:
                return c
        return None

    # ---- (de)serialisation ----
    def to_json(self) -> str:
        d = asdict(self)
        d.pop("_next_id", None)
        d["app"] = "TuneSpark"
        d["version"] = 1
        return json.dumps(d, indent=1)

    @staticmethod
    def from_json(text: str) -> "Project":
        d = json.loads(text)
        p = Project()
        for k in ("title", "key_root", "key_mode", "bpm", "beats_per_bar", "bars",
                  "chord_beats", "rich_chords", "accomp_style", "bass_style",
                  "drum_style", "vibe"):
            if k in d:
                setattr(p, k, d[k])
        p.notes = []
        for nd in d.get("notes", []):
            p.add_note(nd["start"], nd["dur"], nd["pitch"], nd.get("vel", 92))
        p.chords = [ChordEvent(**cd) for cd in d.get("chords", [])]
        tr = default_tracks()
        for name, td in d.get("tracks", {}).items():
            if name in tr:
                tr[name] = TrackSetting(**td)
        p.tracks = tr
        return p

    def save(self, path: str | Path) -> None:
        Path(path).write_text(self.to_json(), encoding="utf-8")

    @staticmethod
    def load(path: str | Path) -> "Project":
        return Project.from_json(Path(path).read_text(encoding="utf-8"))

    def clone(self) -> "Project":
        return Project.from_json(self.to_json())


def timestamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")

"""Instrument library.

The categories follow the sound families you find on an Arturia PolyBrute 12
(Bass, Brass & Winds, Electric Piano, Keys, Organ, Pad, Strings, Lead, Sequence,
Sound Effects, Drums). Every patch is an original recipe for TuneSpark's own
synth engine – the names and sounds are not copies of Arturia's presets.

Each patch is a plain dict so the engine stays small. Macros let a beginner
shape any sound with three sliders: Brightness, Movement, Space.
"""
from __future__ import annotations

DEFAULTS = dict(
    osc=[("saw", 0, 0.0, 1.0)],      # (wave, octave, detune cents, level)
    uni=(1, 0.0),                    # (voices, spread in cents)
    pw=0.5, sub=0.0, noise=0.0, fold=0.0, drive=0.0,
    fm=None,                         # [(mod_ratio, index, index_decay_s, level, carrier_ratio)]
    add=None,                        # [(harmonic, amplitude)]
    ks=None,                         # (decay_s, brightness 0..1)  plucked string
    filt=None,                       # (kind, cutoff Hz, resonance Q, env octaves, key-track 0..1)
    aenv=(0.01, 0.2, 0.8, 0.2),      # attack, decay, sustain, release
    fenv=(0.01, 0.3, 0.0, 0.2),
    vib=(5.5, 0.0, 0.3),             # rate Hz, depth cents, delay s
    trem=(5.0, 0.0),                 # rate Hz, depth 0..1
    flfo=(0.5, 0.0),                 # rate Hz, depth in octaves
    formants=None,                   # [(freq, Q, gain)]
    chorus=0.2, space=0.2, gain=1.0,
)

CATEGORIES = [
    ("Lead", "🎤", "Stars of the show: tunes that sing"),
    ("Keys", "🎹", "Pianos, bells, plucks and guitars"),
    ("Electric Piano", "✨", "Smooth, shimmering keys"),
    ("Pad", "☁️", "Big warm clouds of sound"),
    ("Strings", "🎻", "Orchestral and solo strings"),
    ("Brass & Winds", "🎺", "Horns, flutes and reeds"),
    ("Bass", "🔊", "The deep foundation"),
    ("Organ", "⛪", "Classic organs"),
    ("Sequence", "🔁", "Plucky, rhythmic synth sounds"),
    ("Sound Effects", "🌊", "Textures and atmospheres"),
    ("Drums", "🥁", "Drum kits"),
]

INSTRUMENTS: dict[str, dict] = {}


def _i(id_, name, cat, gm, desc, **kw):
    d = dict(DEFAULTS)
    d.update(kw)
    d.update(id=id_, name=name, cat=cat, gm=gm, desc=desc)
    INSTRUMENTS[id_] = d


# ----------------------------------------------------------------- BASS
_i("round_bass", "Round Bass", "Bass", 33, "Warm, friendly and easy to sit under any tune.",
   osc=[("tri", 0, 0, 1.0), ("sine", -1, 0, 0.6)], filt=("lp", 700, 0.9, 1.0, 0.3),
   fenv=(0.005, 0.15, 0.2, 0.1), aenv=(0.005, 0.25, 0.8, 0.12), chorus=0.0, space=0.05)
_i("sub_bass", "Sub Bass", "Bass", 38, "Pure, deep rumble you feel more than hear.",
   osc=[("sine", 0, 0, 1.0), ("tri", 0, 0, 0.15)], drive=0.3, aenv=(0.005, 0.3, 0.9, 0.12),
   chorus=0.0, space=0.03, gain=1.1)
_i("analog_bass", "Analog Bass", "Bass", 38, "Classic synth bass with a punchy filter pluck.",
   osc=[("saw", 0, 0, 1.0), ("square", -1, 0, 0.7)], filt=("lp", 400, 2.0, 2.5, 0.4),
   fenv=(0.002, 0.22, 0.1, 0.1), aenv=(0.003, 0.3, 0.8, 0.1), chorus=0.0, space=0.05)
_i("fat_saw_bass", "Fat Saw Bass", "Bass", 39, "Thick, wide and powerful.",
   osc=[("saw", 0, 0, 1.0), ("saw", -1, 0, 0.5)], uni=(3, 12), filt=("lp", 600, 1.5, 2.0, 0.4),
   fenv=(0.003, 0.25, 0.2, 0.1), aenv=(0.004, 0.3, 0.85, 0.12), chorus=0.1, space=0.05)
_i("pluck_bass", "Fingered Bass", "Bass", 33, "A plucked string bass, natural and woody.",
   ks=(0.8, 0.3), aenv=(0.002, 0.4, 0.7, 0.15), chorus=0.0, space=0.05, gain=1.2)
_i("upright_bass", "Upright Bass", "Bass", 32, "Soft acoustic-style double bass.",
   ks=(1.1, 0.18), aenv=(0.002, 0.5, 0.7, 0.2), chorus=0.0, space=0.1, gain=1.2)
_i("wobble_bass", "Wobble Bass", "Bass", 39, "The filter slowly breathes in and out.",
   osc=[("saw", 0, 0, 1.0), ("square", -1, 0, 0.6)], filt=("lp", 450, 4.0, 0.0, 0.3),
   flfo=(2.5, 1.4), aenv=(0.005, 0.2, 0.9, 0.1), chorus=0.0, space=0.05)
_i("acid_bass", "Acid Squelch", "Bass", 38, "Squelchy, resonant and a bit wild.",
   filt=("lp", 350, 8.0, 3.2, 0.5), fenv=(0.001, 0.18, 0.0, 0.08), aenv=(0.001, 0.2, 0.7, 0.06),
   chorus=0.0, space=0.05, gain=0.9)
_i("growl_bass", "Growl Bass", "Bass", 39, "Gritty and aggressive, with folded harmonics.",
   osc=[("square", 0, 0, 1.0), ("sine", -1, 0, 0.5)], fold=0.6, drive=0.4,
   filt=("lp", 900, 2.0, 1.0, 0.4), aenv=(0.004, 0.25, 0.8, 0.1), chorus=0.0, space=0.05, gain=0.85)

# --------------------------------------------------------- BRASS & WINDS
_i("synth_brass", "Synth Brass", "Brass & Winds", 62, "Bold, bright stabs with a punchy swell.",
   osc=[("saw", 0, 0, 1.0), ("saw", 0, 8, 0.8)], uni=(2, 10), filt=("lp", 500, 1.0, 3.0, 0.5),
   fenv=(0.06, 0.15, 0.5, 0.15), aenv=(0.03, 0.15, 0.85, 0.15), chorus=0.2, space=0.2)
_i("soft_horns", "Soft Horns", "Brass & Winds", 60, "Mellow and golden, like a horn section far away.",
   uni=(3, 8), filt=("lp", 1200, 0.8, 1.6, 0.4), fenv=(0.1, 0.2, 0.6, 0.2),
   aenv=(0.12, 0.2, 0.85, 0.25), chorus=0.25, space=0.3)
_i("trumpet_lead", "Bright Trumpet", "Brass & Winds", 56, "A confident, shiny solo horn.",
   filt=("lp", 1800, 1.0, 1.5, 0.5), fenv=(0.04, 0.12, 0.6, 0.15), vib=(5.5, 18, 0.25),
   aenv=(0.04, 0.12, 0.9, 0.12), chorus=0.1, space=0.2)
_i("flute", "Breathy Flute", "Brass & Winds", 73, "Soft, airy and sweet.",
   osc=[("sine", 0, 0, 1.0), ("sine", 1, 0, 0.12)], noise=0.05, filt=("lp", 5000, 0.7, 0.0, 0.2),
   vib=(5.0, 14, 0.2), aenv=(0.07, 0.1, 0.9, 0.15), chorus=0.0, space=0.3)
_i("clarinet", "Warm Clarinet", "Brass & Winds", 71, "Woody and hollow, like a reed instrument.",
   osc=[("square", 0, 0, 1.0)], filt=("lp", 1400, 0.7, 0.5, 0.4), vib=(5.0, 10, 0.3),
   aenv=(0.04, 0.1, 0.9, 0.12), chorus=0.0, space=0.2)
_i("pan_pipe", "Pan Pipe", "Brass & Winds", 75, "Breathy tube sound with a dreamy edge.",
   osc=[("sine", 0, 0, 1.0), ("tri", 1, 0, 0.08)], noise=0.1, filt=("bp", 1500, 0.8, 0.0, 0.8),
   vib=(4.8, 10, 0.3), aenv=(0.06, 0.1, 0.85, 0.2), chorus=0.0, space=0.35, gain=1.5)
_i("sax_lead", "Smoky Sax", "Brass & Winds", 65, "A husky saxophone-style voice.",
   formants=[(500, 6, 1.0), (1500, 8, 0.6), (2500, 8, 0.25)], vib=(5.5, 20, 0.35),
   aenv=(0.05, 0.1, 0.9, 0.15), chorus=0.0, space=0.25, gain=0.55)

# -------------------------------------------------------- ELECTRIC PIANO
_i("classic_ep", "Classic Electric Piano", "Electric Piano", 4, "Silky 70s-style keys with a bell-like attack.",
   osc=[], fm=[(1.0, 1.6, 0.9, 1.0, 1.0), (14.0, 0.7, 0.09, 0.25, 1.0)],
   aenv=(0.002, 1.4, 0.1, 0.35), trem=(4.5, 0.1), chorus=0.35, space=0.25)
_i("tine_ep", "Bright Tines", "Electric Piano", 5, "Sparkly and clear, great for chords.",
   osc=[], fm=[(1.0, 1.2, 0.5, 1.0, 1.0), (7.0, 0.5, 0.12, 0.3, 1.0)],
   aenv=(0.002, 1.1, 0.05, 0.3), chorus=0.3, space=0.25)
_i("soft_wurly", "Soft Wurly", "Electric Piano", 4, "Warm, a bit fuzzy, with gentle tremolo.",
   osc=[("tri", 0, 0, 1.0), ("saw", 0, 0, 0.3)], filt=("lp", 1800, 0.8, 1.0, 0.5),
   fenv=(0.002, 0.35, 0.2, 0.2), aenv=(0.003, 0.6, 0.35, 0.2), trem=(5.0, 0.25), chorus=0.1, space=0.2)
_i("dream_rhodes", "Dream Rhodes", "Electric Piano", 4, "Soft, washed-out keys drifting in reverb.",
   osc=[], fm=[(1.0, 0.9, 1.2, 1.0, 1.0), (14.0, 0.35, 0.1, 0.15, 1.0)],
   aenv=(0.004, 1.8, 0.15, 0.5), trem=(3.0, 0.2), chorus=0.7, space=0.5)

# ------------------------------------------------------------------ KEYS
_i("soft_piano", "Soft Piano", "Keys", 0, "Gentle piano-like tone for tender tunes.",
   osc=[("saw", 0, 0, 0.7), ("tri", 0, 3, 0.8), ("sine", 1, 0, 0.2)], filt=("lp", 2200, 0.7, 1.8, 0.6),
   fenv=(0.001, 0.4, 0.0, 0.2), aenv=(0.003, 1.9, 0.0, 0.3), chorus=0.1, space=0.25)
_i("bright_piano", "Bright Piano", "Keys", 1, "Crisp and cheerful.",
   osc=[("saw", 0, 0, 0.8), ("tri", 0, 2, 0.7), ("sine", 1, 0, 0.3)], filt=("lp", 4500, 0.7, 1.4, 0.7),
   fenv=(0.001, 0.3, 0.0, 0.2), aenv=(0.002, 1.5, 0.0, 0.25), chorus=0.05, space=0.2)
_i("music_box", "Music Box", "Keys", 10, "Tiny tinkling bells, magical and nostalgic.",
   osc=[], fm=[(3.5, 1.5, 0.35, 1.0, 1.0), (1.0, 0.3, 0.5, 0.4, 2.0)],
   aenv=(0.001, 1.6, 0.0, 0.6), chorus=0.0, space=0.4)
_i("celesta", "Glass Celesta", "Keys", 8, "Sparkling glassy bell tones.",
   osc=[], fm=[(5.0, 1.0, 0.25, 1.0, 1.0), (2.0, 0.3, 0.4, 0.4, 2.0)],
   aenv=(0.001, 1.4, 0.0, 0.5), chorus=0.0, space=0.4, gain=0.9)
_i("vibraphone", "Vibraphone", "Keys", 11, "Dreamy mallets with a gentle wobble.",
   osc=[], fm=[(1.0, 0.9, 1.5, 1.0, 1.0), (4.0, 0.4, 0.2, 0.2, 1.0)],
   aenv=(0.002, 2.2, 0.0, 0.6), trem=(5.5, 0.35), chorus=0.0, space=0.35)
_i("marimba", "Marimba", "Keys", 12, "Woody and warm, with a quick decay.",
   osc=[], fm=[(1.0, 1.5, 0.15, 1.0, 1.0), (4.0, 0.8, 0.05, 0.4, 1.0)],
   aenv=(0.001, 0.5, 0.0, 0.1), chorus=0.0, space=0.25)
_i("clavinet", "Funky Clav", "Keys", 7, "Bright, percussive and funky.",
   ks=(0.35, 0.9), aenv=(0.001, 0.3, 0.0, 0.1), chorus=0.0, space=0.1, gain=1.1)
_i("harpsichord", "Harpsichord", "Keys", 6, "Plucked and sparkling, like a baroque palace.",
   ks=(0.9, 0.95), aenv=(0.001, 0.8, 0.0, 0.1), chorus=0.0, space=0.3)
_i("harp", "Concert Harp", "Keys", 46, "Soft plucked strings that shimmer.",
   ks=(1.8, 0.45), aenv=(0.001, 1.5, 0.0, 0.4), chorus=0.0, space=0.4, gain=1.2)
_i("nylon_guitar", "Nylon Guitar", "Keys", 24, "Warm acoustic guitar picked gently.",
   ks=(1.2, 0.35), aenv=(0.001, 1.0, 0.0, 0.25), chorus=0.0, space=0.2, gain=1.2)
_i("steel_guitar", "Steel Guitar", "Keys", 25, "Bright, jangly acoustic guitar.",
   ks=(1.4, 0.7), aenv=(0.001, 1.1, 0.0, 0.25), chorus=0.05, space=0.2, gain=1.1)

# ----------------------------------------------------------------- ORGAN
_i("drawbar_organ", "Drawbar Organ", "Organ", 16, "Classic jazzy organ with a rotating-speaker shimmer.",
   osc=[], add=[(1, 1.0), (2, 0.8), (3, 0.6), (4, 0.4), (6, 0.3), (8, 0.25)],
   aenv=(0.006, 0.05, 1.0, 0.06), trem=(6.5, 0.12), chorus=0.4, space=0.2)
_i("rock_organ", "Rock Organ", "Organ", 18, "Gritty, powerful organ for energetic songs.",
   osc=[], add=[(1, 1.0), (2, 0.4), (3, 1.0), (4, 0.2), (6, 0.5)], drive=0.5,
   aenv=(0.005, 0.05, 1.0, 0.06), trem=(7.0, 0.15), chorus=0.3, space=0.2, gain=0.8)
_i("church_organ", "Cathedral Organ", "Organ", 19, "Huge and majestic.",
   osc=[], add=[(1, 1.0), (2, 0.7), (3, 0.5), (4, 0.5), (5, 0.2), (6, 0.3), (8, 0.3)],
   aenv=(0.04, 0.1, 1.0, 0.25), chorus=0.15, space=0.7)

# ------------------------------------------------------------------- PAD
_i("warm_pad", "Warm Pad", "Pad", 89, "Soft, wide and cosy like a blanket of sound.",
   uni=(5, 18), filt=("lp", 900, 0.8, 0.8, 0.3), fenv=(1.0, 1.0, 0.6, 1.0),
   aenv=(0.7, 0.5, 0.85, 1.2), chorus=0.5, space=0.45)
_i("dream_pad", "Dream Pad", "Pad", 88, "Floating and slowly shifting.",
   osc=[("saw", 0, 0, 1.0), ("tri", 0, 5, 0.6)], uni=(4, 14), filt=("lp", 1400, 1.0, 0.0, 0.3),
   flfo=(0.2, 0.5), aenv=(0.9, 0.5, 0.85, 1.4), chorus=0.55, space=0.55)
_i("glass_pad", "Glass Pad", "Pad", 92, "Cool, pure and crystalline.",
   osc=[], add=[(1, 1.0), (2, 0.5), (3, 0.4), (5, 0.3), (7, 0.2)], trem=(0.4, 0.2),
   aenv=(0.6, 0.5, 0.9, 1.3), chorus=0.6, space=0.55, gain=0.9)
_i("choir_pad", "Choir Pad", "Pad", 52, "Voices singing 'aah' in the distance.",
   uni=(3, 10), formants=[(650, 8, 1.0), (1080, 10, 0.7), (2650, 12, 0.3)], vib=(5.0, 10, 0.5),
   aenv=(0.5, 0.4, 0.9, 0.9), chorus=0.3, space=0.5, gain=0.45)
_i("shimmer_pad", "Shimmer Pad", "Pad", 94, "Sparkling halo of high harmonics.",
   osc=[], add=[(1, 1.0), (2, 0.6), (3, 0.5), (4, 0.4), (6, 0.35), (8, 0.3), (10, 0.2)],
   trem=(0.8, 0.3), aenv=(0.8, 0.5, 0.9, 1.5), chorus=0.7, space=0.6, gain=0.8)
_i("string_pad", "Soft Strings Pad", "Pad", 50, "A mellow, synthy string wash.",
   uni=(3, 10), filt=("lp", 1800, 0.7, 0.5, 0.4), aenv=(0.45, 0.3, 0.9, 0.7), chorus=0.5, space=0.4)
_i("dark_pad", "Dark Pad", "Pad", 95, "Deep, moody and mysterious.",
   osc=[("saw", 0, 0, 1.0), ("square", -1, 3, 0.5)], filt=("lp", 450, 1.2, 0.0, 0.3),
   flfo=(0.15, 0.6), aenv=(1.0, 0.5, 0.85, 1.4), chorus=0.4, space=0.5)
_i("sweep_pad", "Sweep Pad", "Pad", 95, "A filter sweep that opens up like sunrise.",
   uni=(3, 16), filt=("lp", 300, 3.0, 3.5, 0.3), fenv=(1.6, 1.0, 0.5, 1.2),
   aenv=(0.9, 0.5, 0.85, 1.2), chorus=0.5, space=0.5, gain=0.9)
_i("space_drone", "Space Drone", "Pad", 91, "Huge, slow, cinematic atmosphere.",
   osc=[("saw", 0, 0, 1.0), ("saw", -1, 0, 0.7), ("sine", 1, 0, 0.3)], uni=(2, 20),
   filt=("lp", 600, 1.4, 0.0, 0.3), flfo=(0.15, 0.8), aenv=(1.4, 0.5, 0.9, 1.8), chorus=0.5, space=0.65)
_i("wide_poly", "Wide Poly Pad", "Pad", 90, "A big, shimmering analogue wall of sound.",
   uni=(7, 26), filt=("lp", 2200, 0.9, 0.5, 0.4), aenv=(0.25, 0.4, 0.9, 0.6), chorus=0.6, space=0.4, gain=0.8)

# --------------------------------------------------------------- STRINGS
_i("string_ensemble", "String Ensemble", "Strings", 48, "A lush orchestral string section.",
   uni=(3, 14), filt=("lp", 2200, 0.7, 0.8, 0.5), fenv=(0.2, 0.3, 0.6, 0.3),
   aenv=(0.25, 0.3, 0.9, 0.4), chorus=0.5, space=0.4)
_i("solo_violin", "Solo Violin", "Strings", 40, "Expressive, singing, with natural vibrato.",
   filt=("lp", 3000, 0.9, 1.0, 0.5), vib=(5.8, 22, 0.2), aenv=(0.08, 0.1, 0.9, 0.15), chorus=0.1, space=0.3)
_i("cello", "Warm Cello", "Strings", 42, "Deep and rich, full of feeling.",
   osc=[("saw", 0, 0, 1.0), ("square", -1, 0, 0.3)], filt=("lp", 1100, 0.8, 1.0, 0.5),
   vib=(5.0, 16, 0.3), aenv=(0.1, 0.1, 0.9, 0.2), chorus=0.1, space=0.3)
_i("pizzicato", "Pizzicato", "Strings", 45, "Plucked strings, light and playful.",
   ks=(0.35, 0.5), aenv=(0.001, 0.3, 0.0, 0.1), chorus=0.0, space=0.25, gain=1.2)

# ------------------------------------------------------------------ LEAD
_i("soft_lead", "Soft Lead", "Lead", 79, "A smooth, singing tone – a great starting voice for your tune.",
   osc=[("sine", 0, 0, 1.0), ("tri", 1, 4, 0.25)], vib=(5.2, 12, 0.3),
   aenv=(0.02, 0.2, 0.85, 0.18), chorus=0.3, space=0.25)
_i("saw_lead", "Classic Saw Lead", "Lead", 81, "Bright and bold, the sound of vintage synths.",
   uni=(2, 8), filt=("lp", 3500, 1.2, 1.2, 0.5), fenv=(0.01, 0.2, 0.7, 0.15), vib=(5.5, 10, 0.4),
   aenv=(0.01, 0.15, 0.85, 0.15), chorus=0.25, space=0.2)
_i("square_lead", "Square Lead", "Lead", 80, "Hollow and clear, retro-futuristic.",
   osc=[("square", 0, 0, 1.0)], filt=("lp", 3000, 0.9, 1.0, 0.5), vib=(5.5, 8, 0.4),
   aenv=(0.01, 0.15, 0.85, 0.12), chorus=0.15, space=0.2)
_i("super_lead", "Super Lead", "Lead", 81, "Huge and stadium-sized.",
   uni=(5, 22), filt=("lp", 4000, 1.0, 1.0, 0.5), aenv=(0.01, 0.2, 0.85, 0.2), chorus=0.3, space=0.3, gain=0.8)
_i("chip_lead", "Chip Lead", "Lead", 80, "Pure 8-bit video game energy.",
   osc=[("square", 0, 0, 1.0)], pw=0.25, vib=(6.0, 20, 0.15), aenv=(0.001, 0.1, 0.8, 0.05),
   chorus=0.0, space=0.08, gain=0.7)
_i("vocal_lead", "Ooh Lead", "Lead", 85, "A synthetic singing voice.",
   formants=[(700, 8, 1.0), (1220, 10, 0.6), (2600, 12, 0.25)], vib=(5.2, 18, 0.35),
   aenv=(0.05, 0.1, 0.9, 0.2), chorus=0.2, space=0.3, gain=0.5)
_i("fat_mono", "Fat Mono Lead", "Lead", 87, "Chunky analogue lead with attitude.",
   osc=[("saw", 0, 0, 1.0), ("saw", 0, -9, 0.8), ("square", -1, 0, 0.5)], filt=("lp", 2500, 1.5, 1.5, 0.5),
   fenv=(0.005, 0.25, 0.5, 0.15), aenv=(0.005, 0.2, 0.85, 0.12), chorus=0.15, space=0.15, gain=0.85)
_i("whistle", "Whistle", "Lead", 78, "A clear whistle, light as air.",
   osc=[("sine", 0, 0, 1.0)], noise=0.015, vib=(6.0, 25, 0.25), aenv=(0.04, 0.1, 0.9, 0.15),
   chorus=0.0, space=0.3)

# -------------------------------------------------------------- SEQUENCE
_i("pulse_arp", "Pulse Arp", "Sequence", 80, "Short, bubbly pulses – perfect for arpeggios.",
   osc=[("square", 0, 0, 1.0)], pw=0.35, filt=("lp", 1800, 3.0, 2.5, 0.5), fenv=(0.001, 0.12, 0.0, 0.05),
   aenv=(0.001, 0.14, 0.0, 0.05), chorus=0.1, space=0.2)
_i("bubble_seq", "Bubble Sequence", "Sequence", 98, "Little round pops, like bubbles rising.",
   osc=[], fm=[(2.0, 2.5, 0.08, 1.0, 1.0)], aenv=(0.001, 0.15, 0.0, 0.05), chorus=0.0, space=0.3)
_i("glass_seq", "Glass Sequence", "Sequence", 98, "Short, glittery bell hits.",
   osc=[], fm=[(3.5, 1.2, 0.12, 1.0, 1.0), (1.0, 0.3, 0.2, 0.3, 2.0)], aenv=(0.001, 0.3, 0.0, 0.1),
   chorus=0.0, space=0.3)
_i("bright_pluck", "Bright Pluck", "Sequence", 84, "A snappy, glossy synth pluck.",
   filt=("lp", 3000, 1.2, 3.0, 0.5), fenv=(0.001, 0.12, 0.0, 0.1), aenv=(0.001, 0.28, 0.0, 0.1),
   chorus=0.15, space=0.2)
_i("chord_stab", "Chord Stab", "Sequence", 90, "Punchy, wide hits for energetic songs.",
   uni=(3, 12), filt=("lp", 1500, 1.0, 2.5, 0.5), fenv=(0.001, 0.2, 0.0, 0.1),
   aenv=(0.001, 0.3, 0.0, 0.15), chorus=0.4, space=0.25)
_i("trance_pluck", "Trance Pluck", "Sequence", 81, "A classic dance-floor pluck.",
   uni=(3, 14), filt=("lp", 800, 2.5, 3.5, 0.5), fenv=(0.001, 0.14, 0.0, 0.1),
   aenv=(0.001, 0.2, 0.0, 0.08), chorus=0.3, space=0.25)

# --------------------------------------------------------- SOUND EFFECTS
_i("ocean_texture", "Ocean Texture", "Sound Effects", 122, "Rolling waves of airy noise.",
   osc=[], noise=1.0, filt=("lp", 900, 1.2, 0.0, 0.0), flfo=(0.12, 1.2), aenv=(1.5, 1.0, 1.0, 2.0),
   chorus=0.3, space=0.5, gain=0.7)
_i("wind_whistle", "Wind Whistle", "Sound Effects", 123, "Eerie, windy and mysterious.",
   osc=[], noise=1.0, filt=("bp", 900, 6.0, 0.0, 0.8), flfo=(0.2, 0.7), aenv=(1.0, 0.5, 1.0, 1.6),
   chorus=0.3, space=0.55, gain=0.8)
_i("scifi_drone", "Sci-Fi Drone", "Sound Effects", 103, "Throbbing alien atmosphere.",
   osc=[("saw", -1, 0, 1.0), ("square", 0, 7, 0.4)], fm=None, fold=0.4,
   filt=("lp", 700, 2.5, 0.0, 0.3), flfo=(0.3, 1.3), aenv=(0.8, 0.5, 1.0, 1.4), chorus=0.4, space=0.5, gain=0.8)
_i("ice_cave", "Ice Cave", "Sound Effects", 120, "Frozen bells echoing in a huge cave.",
   osc=[], fm=[(5.19, 1.4, 0.8, 1.0, 1.0), (2.76, 0.6, 0.6, 0.4, 2.0)], trem=(0.7, 0.3),
   aenv=(0.01, 2.5, 0.0, 1.5), chorus=0.3, space=0.75, gain=0.8)

# ----------------------------------------------------------- DRUM KITS
for _id, _name, _desc, _p in [
    ("kit_pop", "Studio Pop Kit", "Tight, punchy and radio-friendly.", dict(kick=(150, 50, 0.22, 0.5), snare=(190, 0.16, 1500), hat=(7500, 0.04, 0.25))),
    ("kit_808", "Electro 808 Kit", "Deep booming kick, snappy clap – hip-hop and dance.", dict(kick=(110, 42, 0.55, 0.15), snare=(220, 0.13, 2200), hat=(9000, 0.025, 0.2))),
    ("kit_rock", "Big Rock Kit", "Huge room, loud and energetic.", dict(kick=(130, 55, 0.28, 0.7), snare=(175, 0.24, 1100), hat=(6000, 0.05, 0.3))),
    ("kit_soft", "Soft Brush Kit", "Light and gentle, great for ballads.", dict(kick=(120, 55, 0.18, 0.2), snare=(200, 0.22, 900), hat=(5000, 0.06, 0.3))),
]:
    INSTRUMENTS[_id] = dict(DEFAULTS, id=_id, name=_name, cat="Drums", gm=0, desc=_desc, kit=_p, space=0.15)


def by_category(cat: str) -> list[dict]:
    return [i for i in INSTRUMENTS.values() if i["cat"] == cat]


def get(inst_id: str) -> dict:
    return INSTRUMENTS.get(inst_id) or INSTRUMENTS["soft_lead"]


# --------------------------------------------------------------- VIBES
# One click sets the whole band + tempo, for people who don't want to choose yet.
VIBES = [
    dict(id="sunny_pop", name="Sunny Pop", emoji="☀️", bpm=112, desc="Bright, bouncy and happy.",
         melody="bright_pluck", chords="tine_ep", bass="fat_saw_bass", drums="kit_pop",
         accomp="pop_strum", bass_style="root_fifth", drum_style="pop"),
    dict(id="dreamy", name="Dreamy Night", emoji="🌙", bpm=76, desc="Slow, floaty and starry.",
         melody="soft_lead", chords="dream_pad", bass="sub_bass", drums="kit_soft",
         accomp="held", bass_style="root", drum_style="soft"),
    dict(id="arcade", name="Retro Arcade", emoji="👾", bpm=128, desc="Chiptune fun with a driving bass.",
         melody="chip_lead", chords="pulse_arp", bass="acid_bass", drums="kit_808",
         accomp="gentle_arp", bass_style="pump", drum_style="dance"),
    dict(id="cinematic", name="Cinematic", emoji="🎬", bpm=70, desc="Epic strings and big emotions.",
         melody="solo_violin", chords="string_ensemble", bass="cello", drums="kit_soft",
         accomp="held", bass_style="root", drum_style="ballad"),
    dict(id="lofi", name="Lo-fi Chill", emoji="☕", bpm=82, desc="Cosy keys and relaxed beats.",
         melody="vibraphone", chords="dream_rhodes", bass="round_bass", drums="kit_808",
         accomp="half", bass_style="root_fifth", drum_style="ballad"),
    dict(id="musicbox", name="Music Box", emoji="🎁", bpm=90, desc="Tiny bells and a gentle harp.",
         melody="music_box", chords="harp", bass="upright_bass", drums="kit_soft",
         accomp="gentle_arp", bass_style="root", drum_style="none"),
    dict(id="rockband", name="Rock Band", emoji="🎸", bpm=120, desc="Organ, fat bass and a big kit.",
         melody="saw_lead", chords="rock_organ", bass="fat_saw_bass", drums="kit_rock",
         accomp="pop_strum", bass_style="pump", drum_style="rock"),
    dict(id="epic", name="Epic Synth", emoji="🚀", bpm=124, desc="Huge leads and driving pulses.",
         melody="super_lead", chords="wide_poly", bass="analog_bass", drums="kit_pop",
         accomp="offbeat", bass_style="octave", drum_style="dance"),
    dict(id="folk", name="Campfire Folk", emoji="🔥", bpm=98, desc="Acoustic guitars and a warm flute.",
         melody="flute", chords="nylon_guitar", bass="pluck_bass", drums="kit_soft",
         accomp="gentle_arp", bass_style="root_fifth", drum_style="soft"),
]

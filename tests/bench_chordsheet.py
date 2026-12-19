"""Chord-sheet scanning benchmark on charts we render ourselves (so the right answer is known).
Charts are in 3 fonts and 3 'conditions' (clean, tilted+noisy JPEG, half-resolution).
Synthetic pages are easier than real photos - read the numbers as a regression guide."""
import difflib, io, os, random, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from tunespark.scan import ocr, chordsheet as cs

FONTS = {"sans": "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
         "dejavu": "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
         "mono": "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"}
SONGS = [
  ("Morning Light", "G", [("Verse 1", [("Every morning brings a brand new day", [(0,"G"),(22,"D/F#"),(28,"Em7")]),
                                      ("Your mercy meets me where I stand", [(0,"Cadd9"),(18,"G/B"),(27,"Dsus4")]),
                                      ("And I will sing of all You've done", [(0,"G"),(16,"D"),(25,"Em")]),
                                      ("Lifting up my hands to say", [(0,"C"),(18,"Dsus")])]),
                ("Chorus", [("Hallelujah, hallelujah", [(0,"C"),(12,"G/B")]),
                            ("You are good and You are near", [(0,"Am7"),(14,"D7"),(24,"G")]),
                            ("Hallelujah, hallelujah", [(0,"C"),(12,"G/B")]),
                            ("All my days I will give thanks", [(0,"Am7"),(15,"Dsus4"),(21,"G")])]),
                ("Bridge", [("Rise up, rise up", [(0,"Em"),(9,"Bm7")]),
                           ("Let the whole earth sing", [(0,"C"),(13,"D/F#")])])]),
  ("Still Waters", "Eb", [("Verse", [("Lead me beside the quiet stream", [(0,"Eb"),(12,"Bb/D"),(24,"Cm7")]),
                                     ("Restore my soul again", [(0,"Ab"),(11,"Bbsus4"),(17,"Bb")]),
                                     ("Though the valley may be long and dark", [(0,"Eb"),(20,"Gm7"),(29,"Abmaj7")])]),
                         ("Pre-Chorus", [("I will not fear", [(0,"Fm7"),(9,"Bb")])]),
                         ("Chorus", [("You are my shepherd, I am Yours", [(0,"Eb"),(16,"Bb/D"),(25,"Ab2")]),
                                     ("I shall not want", [(0,"Cm7"),(8,"Bbsus4"),(13,"Bb")])])]),
  ("Open Doors", "A", [("Intro", [("", [(0,"A"),(1,"E/G#"),(2,"F#m7"),(3,"D2")])]),
                        ("Verse 1", [("Open doors and open hearts", [(0,"A"),(15,"E")]),
                                     ("Where the broken find a home", [(0,"F#m"),(13,"D"),(23,"A/C#")]),
                                     ("Every stranger is a friend", [(0,"A"),(13,"E"),(21,"F#m7")])]),
                        ("Chorus", [("Come in, come in, come in", [(0,"D"),(9,"A/C#")]),
                                    ("There is room for all of us", [(0,"Bm7"),(14,"E7sus4"),(21,"A")])])]),
]

def render(song, font_key, cond, seed=0):
    title, key, secs = song
    rnd = random.Random(seed)
    F = ImageFont.truetype(FONTS[font_key], 30); FB = ImageFont.truetype(FONTS["sans"].replace("Regular", "Bold"), 44)
    FC = ImageFont.truetype(FONTS["sans"].replace("Regular", "Bold") if font_key != "mono" else FONTS["mono"], 30)
    FS = ImageFont.truetype(FONTS["sans"].replace("Regular", "Bold"), 26)
    W = 1300
    img = Image.new("RGB", (W, 2200), "white"); d = ImageDraw.Draw(img)
    y = 60; d.text((80, y), title, font=FB, fill="black"); y += 70
    d.text((80, y), f"Key of {key}   |   Tempo 72 BPM", font=F, fill="#333"); y += 80
    truth = []   # (section, lyric, [(idx, chord)])
    for name, lines in secs:
        d.text((80, y), name, font=FS, fill="black"); y += 54
        for lyric, chords in lines:
            if lyric:
                for idx, c in chords:
                    x = 80 + F.getlength(lyric[:idx]); d.text((x, y), c, font=FC, fill="black")
                y += 44; d.text((80, y), lyric, font=F, fill="black"); y += 56
            else:   # instrumental chord line
                x = 80
                for idx, c in chords:
                    d.text((x, y), c, font=FC, fill="black"); x += FC.getlength(c) + 60
                y += 70
            truth.append((name, lyric, chords))
        y += 28
    img = img.crop((0, 0, W, y + 40))
    if cond == "tilt_noise":
        img = img.rotate(rnd.uniform(1.0, 1.6), resample=Image.BICUBIC, expand=True, fillcolor=(250, 248, 240))
        a = np.asarray(img).astype(np.float32); a += np.random.default_rng(seed).normal(0, 9, a.shape)
        a *= np.linspace(0.88, 1.0, a.shape[0])[:, None, None]       # uneven lighting
        img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.7))
    elif cond == "small":
        img = img.resize((img.width // 2, img.height // 2), Image.LANCZOS)
    return img, truth

def norm(c): 
    from tunespark.scan.chordparse import parse_chord
    p = parse_chord(c); return p.text if p else c

def evaluate(sheet, truth):
    gt_syms = [norm(c) for _s, _l, ch in truth for _i, c in ch]
    got_syms = [norm(c) for s in sheet.sections for ln in s.lines for _i, c in (sorted(ln.chords) if ln.lyric else ln.chords)]
    sm = difflib.SequenceMatcher(a=gt_syms, b=got_syms, autojunk=False)
    matched = sum(b.size for b in sm.get_matching_blocks())
    # alignment: each GT chord -> word index in lyric; compare with predicted word index for the same lyric line
    def widx(lyric, i): return len(lyric[:i].split()) if i > 0 and lyric[i-1] != " " else len(lyric[:i].split())
    gt_lines = {}
    for _s, lyric, ch in truth:
        if lyric: gt_lines[" ".join(lyric.split()).lower()] = [(norm(c), widx(lyric, i)) for i, c in ch]
    ok = tot = 0; lyr_ok = lyr_tot = 0
    for s in sheet.sections:
        for ln in s.lines:
            if not ln.lyric: continue
            key = " ".join(ln.lyric.split()).lower()
            best = difflib.get_close_matches(key, list(gt_lines), n=1, cutoff=0.8)
            if best:
                lyr_tot += 1; lyr_ok += key == best[0]
    for key, gts in gt_lines.items():
        found = None
        for s in sheet.sections:
            for ln in s.lines:
                if ln.lyric and difflib.SequenceMatcher(a=" ".join(ln.lyric.split()).lower(), b=key).ratio() > 0.8: found = ln
        for sym, wi in gts:
            tot += 1
            if found and any(norm(c) == sym and widx(found.lyric, i) == wi for i, c in found.chords): ok += 1
    gt_secs = [s for s, _l, _c in truth]
    got_secs = [s.name for s in sheet.sections if s.name]
    return matched, len(gt_syms), len(got_syms), ok, tot, lyr_ok, len(gt_lines), len(set(gt_secs)), len(set(got_secs) & set(gt_secs))

if __name__ == "__main__":
    tot = np.zeros(9); rows = []
    with tempfile.TemporaryDirectory() as td:
        for si, song in enumerate(SONGS):
            for fk in FONTS:
                for cond in ("clean", "tilt_noise", "small"):
                    img, truth = render(song, fk, cond, seed=si)
                    p = os.path.join(td, f"{si}_{fk}_{cond}." + ("jpg" if cond == "tilt_noise" else "png"))
                    img.save(p, quality=55) if p.endswith("jpg") else img.save(p)
                    t0 = time.time()
                    sheet = cs.build_sheet(cs.rows_from_boxes(ocr.ocr_image(p)))
                    r = np.array(evaluate(sheet, truth), float); tot += r
                    rows.append((song[0], fk, cond, r, time.time() - t0, sheet))
                    print(f"{song[0]:14s} {fk:7s} {cond:11s} chords {int(r[0])}/{int(r[1])} (extra {int(r[2]-r[0])})  aligned {int(r[3])}/{int(r[4])}  lyrics ok {int(r[5])}/{int(r[6])}  sections {int(r[8])}/{int(r[7])}  {rows[-1][4]:.1f}s", flush=True)
    print(f"TOTAL chords read right {tot[0]/tot[1]:.1%} | chord on the right word {tot[3]/tot[4]:.1%} | lyric lines exact {tot[5]/tot[6]:.1%} | section headings {tot[8]/tot[7]:.1%} | false chords {int(tot[2]-tot[0])}")

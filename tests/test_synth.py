import sys, time
sys.path.insert(0, '.')
import numpy as np
from tunespark import instruments as I, synth as S
from tunespark.model import Project

SR = S.SR
bad = []
t0 = time.time()
print(f"{'id':16s} {'peak':>5s} {'rms':>6s} {'ms':>5s}  f0 est vs 261.6/130.8/523")
for iid, ins in I.INSTRUMENTS.items():
    if ins['cat'] == 'Drums':
        for d in ('kick','snare','hat','ohat','clap','rim','tom','crash','ride'):
            h = S.render_drum(iid, d, 100)
            if not np.isfinite(h).all() or np.abs(h).max() < 0.05: bad.append((iid,d,'drum silent/nan'))
        continue
    t1 = time.time()
    pitch = 60 if ins['cat'] != 'Bass' else 48
    x = S.render_note(iid, pitch, 1.0, 100)
    ms = (time.time()-t1)*1000
    if not np.isfinite(x).all(): bad.append((iid,'nan'))
    pk = np.abs(x).max(); rms = np.sqrt((x**2).mean())
    if pk < 0.05: bad.append((iid,'silent'))
    if pk > 1.2: bad.append((iid,f'loud {pk:.2f}'))
    # dominant frequency in the first second
    seg = x[int(0.05*SR):int(0.85*SR)]
    sp = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
    fr = np.fft.rfftfreq(len(seg), 1/SR)
    sp[fr < 40] = 0
    # fundamental estimate: strongest peak among candidates f0*k
    f0 = 440*2**((pitch-69)/12)
    harm = [(sp[(np.abs(fr-f0*k)<f0*0.03)].max() if (f0*k<20000) else 0, k) for k in (1,2,3,4)]
    k_best = max(harm)[1]
    print(f"{iid:16s} {pk:5.2f} {rms:6.3f} {ms:5.0f}  dominant harmonic #{k_best}")
print('bad:', bad)
print('total', round(time.time()-t0,1), 's; cache MB', S._cache_bytes/1e6)

# Pitch accuracy of a pure case
x = S.render_note('soft_lead', 69, 1.0, 100)
seg = x[int(0.1*SR):int(0.9*SR)]
sp = np.abs(np.fft.rfft(seg*np.hanning(len(seg)))); fr = np.fft.rfftfreq(len(seg),1/SR)
print('A4 peak freq', fr[sp.argmax()])

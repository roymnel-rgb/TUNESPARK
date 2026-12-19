import sys, time
sys.path.insert(0, '.')
import numpy as np, mido, subprocess, os, tempfile
from tunespark.ideas import example_tune
from tunespark.chords import auto_chords
from tunespark import synth as S
from tunespark.midi_export import project_to_midi
from tunespark.audio_export import write_mp3, write_wav
from tunespark.model import TrackSetting

p = example_tune('ode'); p.chords = auto_chords(p)
t0=time.time(); a = S.render_project(p); t1=time.time()-t0
print('render 8 bars @', p.bpm, 'bpm:', a.shape, 'sec', round(len(a)/S.SR,1), 'took', round(t1,1), 's; peak', float(np.abs(a).max()))
t0=time.time(); a2 = S.render_project(p); print('second render (cached)', round(time.time()-t0,1), 's')
assert np.isfinite(a).all()
d = tempfile.mkdtemp()
print('mp3 via', write_mp3(a, d+'/t.mp3', title='x'), os.path.getsize(d+'/t.mp3')//1024, 'KB')
r = subprocess.run(['ffprobe','-v','error','-show_entries','format=duration,bit_rate:stream=codec_name,channels,sample_rate','-of','default=nw=1',d+'/t.mp3'],capture_output=True,text=True); print(r.stdout.replace('\n',' | '))
write_wav(a, d+'/t.wav'); print('wav KB', os.path.getsize(d+'/t.wav')//1024)
mid = project_to_midi(p); open(d+'/t.mid','wb').write(mid)
m = mido.MidiFile(d+'/t.mid')
print('midi type', m.type, 'ppq', m.ticks_per_beat, 'tracks', len(m.tracks), 'len(s)', round(m.length,1))
for tr in m.tracks:
    notes = [x for x in tr if x.type=='note_on' and x.velocity>0]
    meta = [x.type for x in tr if x.is_meta][:4]
    print(' ', tr.name, 'notes', len(notes), 'ch', {x.channel for x in tr if hasattr(x,'channel')}, meta)
conductor = m.tracks[0]
print([ (x.type, getattr(x,'text',None) or getattr(x,'key',None) or getattr(x,'tempo',None)) for x in conductor if x.is_meta][:12])
# melody notes in MIDI equal project melody
mel = [x for x in m.tracks[1] if x.type=='note_on' and x.velocity>0]
assert len(mel)==len(p.notes), (len(mel), len(p.notes))
open('/tmp/ode.mp3','wb').write(open(d+'/t.mp3','rb').read())
# loudness check with ffmpeg
r = subprocess.run(['ffmpeg','-i',d+'/t.wav','-af','ebur128=peak=true','-f','null','-'],capture_output=True,text=True)
print([l for l in r.stderr.splitlines() if 'I:' in l or 'Peak' in l][-2:])

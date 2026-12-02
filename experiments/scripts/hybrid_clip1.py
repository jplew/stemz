import numpy as np, soundfile as sf, sys
# Original until music onset, then footsteps (drums stem) + ambience bed looped from music-free 'other'.
src, sr = sf.read('work/source_44k.wav'); drums,_ = sf.read(sys.argv[1]); other,_ = sf.read(sys.argv[2]); out = sys.argv[3]
n = len(src); cut = int(8.35*sr); fade = int(0.25*sr)
# ambience bed: 'other' from 4.3-8.3s (after the opening, before the strings), looped with crossfades
seg = other[int(4.3*sr):int(8.3*sr)]; xf = int(0.5*sr); ramp = np.linspace(0,1,xf)[:,None]
bed = seg.copy()
while len(bed) < n:
    bed = np.concatenate([bed[:-xf], bed[-xf:]*(1-ramp) + seg[:xf]*ramp, seg[xf:]])
bed = bed[:n]
tail = drums + bed
w = np.zeros((n,1)); w[cut+fade:] = 1; w[cut:cut+fade,0] = np.linspace(0,1,fade)
y = src*(1-w) + tail*w
sf.write(out, y.astype(np.float32), sr, subtype='FLOAT')

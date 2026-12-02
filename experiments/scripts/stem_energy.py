import sys, glob, os, numpy as np, soundfile as sf
# usage: stem_energy.py <stem_dir> <win_a_start>-<a_end> <win_b_start>-<b_end> ...
d = sys.argv[1]; wins = [tuple(map(float, w.split('-'))) for w in sys.argv[2:]]
def db(x): return 10*np.log10(np.mean(x**2)+1e-12)
print(f"{'stem':<12}" + "".join(f"{f'{a}-{b}s':>12}" for a,b in wins))
for f in sorted(glob.glob(os.path.join(d, '*.wav'))):
    y, sr = sf.read(f); y = y.mean(1) if y.ndim>1 else y
    print(f"{os.path.basename(f)[:-4]:<12}" + "".join(f"{db(y[int(a*sr):int(b*sr)]):>12.1f}" for a,b in wins))

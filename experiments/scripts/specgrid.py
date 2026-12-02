import sys, numpy as np, soundfile as sf, matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from scipy.signal import spectrogram
# usage: specgrid.py out.png label=path [label=path ...]
out = sys.argv[1]; items = [a.split('=',1) for a in sys.argv[2:]]
fig, axes = plt.subplots(len(items), 1, figsize=(14, 2.1*len(items)), sharex=True)
axes = np.atleast_1d(axes)
for ax,(lab,p) in zip(axes, items):
    y, sr = sf.read(p); y = y.mean(1) if y.ndim>1 else y
    f,t,S = spectrogram(y, sr, nperseg=2048, noverlap=1536)
    ax.pcolormesh(t, f, 10*np.log10(S+1e-14), vmin=-130, vmax=-40, cmap='magma', shading='auto')
    ax.set_yscale('symlog', linthresh=200); ax.set_ylim(30, 16000); ax.set_ylabel('Hz')
    rms = 10*np.log10(np.mean(y**2)+1e-12)
    ax.set_title(f"{lab}   (overall {rms:.1f} dB)", loc='left', fontsize=10)
axes[-1].set_xlabel('seconds'); plt.tight_layout(); plt.savefig(out, dpi=80)

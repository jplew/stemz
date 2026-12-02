"""Run BandIt Plus (DnR: speech / music / effects) on WAV files without MSST's training stack.

usage: python -I run_bandit_dnr.py <repo_dir> <config.yaml> <weights.chpt> <out_dir> <in.wav> [...]
Input must be 44.1 kHz. Writes <out_dir>/<input-stem>/{speech,music,effects}.wav (float32).
"""
import sys
import time
import types
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
import yaml

repo, cfg_path, weights, out_root = (Path(a) for a in sys.argv[1:5])
inputs = [Path(a) for a in sys.argv[5:]]
sys.path.insert(0, str(repo))

# Register package shells so `models.bandit.core.model` imports without running core/__init__.py
# (which pulls in pytorch_lightning, asteroid and the training data modules).
for name in ("models", "models.bandit", "models.bandit.core"):
    if name not in sys.modules:
        mod = types.ModuleType(name)
        mod.__path__ = [str(repo / name.replace(".", "/"))]
        sys.modules[name] = mod

# The wrapper only uses pytorch_lightning for its LightningModule base class; inference needs nn.Module.
if "pytorch_lightning" not in sys.modules:
    pl = types.ModuleType("pytorch_lightning")
    pl.LightningModule = torch.nn.Module
    sys.modules["pytorch_lightning"] = pl

from models.bandit.core.model import MultiMaskMultiSourceBandSplitRNNSimple  # noqa: E402

cfg = yaml.safe_load(open(cfg_path))
model = MultiMaskMultiSourceBandSplitRNNSimple(**cfg["model"])
state = torch.load(weights, map_location="cpu", weights_only=False)
if isinstance(state, dict) and "state_dict" in state:
    state = state["state_dict"]
missing, unexpected = model.load_state_dict(state, strict=False)
if missing or unexpected:
    print(f"warning: missing={len(missing)} unexpected={len(unexpected)}", file=sys.stderr)
    if len(missing) > 5:
        raise SystemExit(f"weights do not match model: {missing[:5]}")
model.eval()
stems = cfg["model"]["stems"]
chunk = int(cfg["audio"]["chunk_size"])
hop = chunk // 2
window = torch.hann_window(chunk, periodic=False).clamp_min(1e-3)


def separate(mix: torch.Tensor) -> torch.Tensor:
    """Overlap-add over fixed-size chunks (50% overlap, Hann weighting). mix: (channels, frames)."""
    c, n = mix.shape
    pad = chunk - hop
    padded = torch.nn.functional.pad(mix, (pad, pad + chunk))
    out = torch.zeros(len(stems), c, padded.shape[1])
    weight = torch.zeros(padded.shape[1])
    with torch.no_grad():
        for start in range(0, padded.shape[1] - chunk + 1, hop):
            seg = padded[:, start:start + chunk]
            res = model(seg[None])  # (1, stems, channels, chunk) or dict
            if isinstance(res, dict):
                res = torch.stack([res[s] for s in stems], dim=1)
            out[:, :, start:start + chunk] += res[0] * window
            weight[start:start + chunk] += window
    out = out / weight.clamp_min(1e-8)
    return out[:, :, pad:pad + n]


import os  # noqa: E402

# Optional input level normalisation: scale the mix to TARGET_RMS_DB before separating and undo it after.
# DnR training mixes are far louder than raw Seedance clips (~-38 dB RMS).
TARGET_RMS_DB = os.environ.get("BANDIT_TARGET_RMS_DB")

for inp in inputs:
    audio, sr = sf.read(str(inp), dtype="float32", always_2d=True)
    assert sr == 44100, f"{inp} is {sr} Hz; BandIt expects 44100"
    gain = 1.0
    if TARGET_RMS_DB:
        rms_db = 20 * np.log10(np.sqrt(np.mean(audio ** 2)) + 1e-12)
        gain = float(10 ** ((float(TARGET_RMS_DB) - rms_db) / 20))
        print(f"{inp.name}: input {rms_db:.1f} dB RMS, gain x{gain:.1f}")
    t0 = time.monotonic()
    est = separate(torch.from_numpy(audio.T.copy() * gain)) / gain
    dt = time.monotonic() - t0
    d = out_root / inp.stem
    d.mkdir(parents=True, exist_ok=True)
    for i, s in enumerate(stems):
        sf.write(str(d / f"{s}.wav"), est[i].numpy().T, sr, subtype="FLOAT")
    recon = est.sum(0).numpy().T
    err = np.sqrt(np.mean((recon - audio) ** 2)) / (np.sqrt(np.mean(audio ** 2)) + 1e-12)
    print(f"{inp.name}: {audio.shape[0] / sr:.2f}s audio in {dt:.1f}s, recon err {err:.3f} -> {d}")

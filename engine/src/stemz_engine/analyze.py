"""Numeric "listening" for agents.

Agents can't hear, so every track can be described as compact timelines and region summaries:

- `rmsDb`      loudness per hop (dBFS, mono mix of channels)
- `tonality`   0..1 per hop: 1 - spectral flatness over 80 Hz-8 kHz. Sustained pitched sound
               (horns, strings, pads, music) scores high; footsteps, wind and noise score low.
               A tonality bump in an effects/footsteps stem is the usual sign of music leakage.
- `onsets`     times of transient hits (footsteps, impacts) from positive spectral flux peaks
- regions      the same measures summarised over caller-chosen time ranges

Plus `spectrogram_png` for agents that can read images.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf

from .project import Project, ProjectError

N_FFT = 2048


def item(project: Project, ref: str) -> dict:
    """A track id, or a variant id (its review mix), as something with a `path`."""
    if ref.startswith("var_"):
        from .recipe import variant
        v = variant(project, ref)
        return {"id": v["id"], "name": v["name"], "category": "variant", "kind": "variant", "path": v["review"]["path"]}
    return project.track(ref)


def _mono(project: Project, track: dict) -> tuple[np.ndarray, int]:
    data, sr = sf.read(str(project.abs(track["path"])), dtype="float32", always_2d=True)
    return data.mean(axis=1), sr


def _frames(x: np.ndarray, hop: int) -> np.ndarray:
    n = 1 + max(0, (len(x) - N_FFT)) // hop
    pad = np.pad(x, (0, max(0, N_FFT + n * hop - len(x))))
    idx = np.arange(N_FFT)[None, :] + hop * np.arange(n)[:, None]
    return pad[idx] * np.hanning(N_FFT)[None, :]


def _median(a: np.ndarray, size: int, axis: int) -> np.ndarray:
    pad = [(0, 0)] * a.ndim
    pad[axis] = (size // 2, size // 2)
    win = np.lib.stride_tricks.sliding_window_view(np.pad(a, pad, mode="edge"), size, axis=axis)
    return np.median(win, axis=-1)


def tonal_fraction(x: np.ndarray, sr: int, n_out: int, hop_out: int) -> np.ndarray:
    """Share of 80 Hz-8 kHz energy in spectral peaks that persist over time (0..1).

    The spectrogram is median-smoothed over ~0.25 s (removes transients such as footsteps), then
    each bin is compared with the median of its ~±250 Hz neighbourhood. Bins ≥ 8 dB above their
    neighbourhood are tonal: horn/string/pad partials. Broadband noise (wind, rain, room tone)
    has no such peaks, so it scores near 0 even when steady.
    """
    hop = 512
    fr = _frames(x, hop)
    s = np.abs(np.fft.rfft(fr, axis=1)) ** 2
    freqs = np.fft.rfftfreq(N_FFT, 1 / sr)
    band = (freqs >= 80) & (freqs <= 8000)
    s = s[:, band]
    sm = _median(s, max(3, int(0.25 * sr / hop) | 1), axis=0)
    floor = _median(sm, 25, axis=1)
    tonal = np.where(sm > floor * 6.3, sm, 0.0).sum(axis=1) / (sm.sum(axis=1) + 1e-20)
    t_in = (np.arange(len(tonal)) * hop + N_FFT / 2) / sr
    t_out = (np.arange(n_out) * hop_out + N_FFT / 2) / sr
    return np.interp(t_out, t_in, tonal)


def features(x: np.ndarray, sr: int, hop_sec: float = 0.1) -> dict:
    hop = max(1, int(hop_sec * sr))
    fr = _frames(x, hop)
    spec = np.abs(np.fft.rfft(fr, axis=1)) ** 2
    freqs = np.fft.rfftfreq(N_FFT, 1 / sr)
    band = (freqs >= 80) & (freqs <= 8000)
    rms = np.sqrt(np.mean((fr / np.hanning(N_FFT).mean()) ** 2, axis=1) + 1e-12)
    rms_db = 20 * np.log10(rms + 1e-9)
    silent = rms_db < -75
    tonality = np.where(silent, 0.0, tonal_fraction(x, sr, len(rms_db), hop))
    # Onsets: half-wave-rectified spectral flux on log magnitude, peaks above an adaptive threshold.
    logmag = np.log1p(np.sqrt(spec[:, band]) * 1000)
    flux = np.concatenate([[0.0], np.maximum(0, np.diff(logmag, axis=0)).sum(axis=1)])
    thr = np.median(flux) + 1.5 * flux.std()
    peaks = [i for i in range(1, len(flux) - 1)
             if flux[i] > thr and flux[i] >= flux[i - 1] and flux[i] >= flux[i + 1] and not silent[i]]
    times = (np.arange(len(rms_db)) * hop + N_FFT / 2) / sr
    return {"times": times, "rmsDb": rms_db, "tonality": tonality, "onsets": times[peaks] if peaks else np.array([])}


def _summarise(f: dict, a: float, b: float) -> dict:
    m = (f["times"] >= a) & (f["times"] < b)
    if not m.any():
        return {"startSec": a, "endSec": b, "rmsDb": None}
    r, t = f["rmsDb"][m], f["tonality"][m]
    energy = np.mean(10 ** (r / 10))
    return {
        "startSec": round(a, 3), "endSec": round(b, 3),
        "rmsDb": round(float(10 * np.log10(energy + 1e-12)), 1),
        "peakDb": round(float(r.max()), 1),
        "tonalityMean": round(float(t.mean()), 3),
        "tonalityMax": round(float(t.max()), 3),
        "onsets": int(((f["onsets"] >= a) & (f["onsets"] < b)).sum()),
    }


def parse_regions(spec: str | None, duration: float) -> list[tuple[float, float]]:
    """'0-8.35,8.35-end' -> [(0, 8.35), (8.35, duration)]"""
    if not spec:
        return [(0.0, duration)]
    out = []
    for part in spec.split(","):
        lo, hi = part.split("-", 1)
        out.append((float(lo or 0), duration if hi in ("", "end") else float(hi)))
    return out


def analyze(project: Project, track_ids: list[str] | None = None, *, regions: str | None = None,
            hop_sec: float = 0.1, timeline: bool = True) -> dict:
    tracks = project.data["tracks"] if not track_ids else [item(project, t) for t in track_ids]
    duration = project.working_frames / project.sample_rate
    regs = parse_regions(regions, duration)
    out = {"durationSec": round(duration, 4), "hopSec": hop_sec, "tracks": [],
           "legend": {"rmsDb": "loudness dBFS per hop",
                      "tonality": "0..1; high = sustained pitched sound (music), low = noise/transients",
                      "onsets": "transient hit times (footsteps/impacts)"}}
    for t in tracks:
        x, sr = _mono(project, t)
        f = features(x, sr, hop_sec)
        entry = {"id": t["id"], "name": t["name"], "category": t.get("category"), "kind": t.get("kind"),
                 "regions": [_summarise(f, a, b) for a, b in regs],
                 "onsets": [round(float(v), 3) for v in f["onsets"]]}
        if timeline:
            entry["timeline"] = {"rmsDb": [round(float(v), 1) for v in f["rmsDb"]],
                                 "tonality": [round(float(v), 2) for v in f["tonality"]]}
        out["tracks"].append(entry)
    return out


def spectrogram_png(project: Project, track_ids: list[str], out_path: str | Path, *,
                    start_sec: float | None = None, end_sec: float | None = None) -> str:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    if not track_ids:
        raise ProjectError("Give at least one track id")
    tracks = [item(project, t) for t in track_ids]
    fig, axes = plt.subplots(len(tracks), 1, figsize=(14, 2.1 * len(tracks)), sharex=True, squeeze=False)
    for ax, t in zip(axes[:, 0], tracks):
        x, sr = _mono(project, t)
        a = int((start_sec or 0) * sr)
        b = int(end_sec * sr) if end_sec else len(x)
        seg = x[a:b]
        hop = 512
        fr = _frames(seg, hop)
        spec = 10 * np.log10(np.abs(np.fft.rfft(fr, axis=1)) ** 2 + 1e-14)
        times = a / sr + (np.arange(spec.shape[0]) * hop + N_FFT / 2) / sr
        freqs = np.fft.rfftfreq(N_FFT, 1 / sr)
        ax.pcolormesh(times, freqs, spec.T, vmin=-40, vmax=50, cmap="magma", shading="auto")
        ax.set_yscale("symlog", linthresh=200)
        ax.set_ylim(30, 16000)
        ax.set_ylabel("Hz")
        rms = 20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-12)
        ax.set_title(f"{t['name']}  [{t['id']}]  ({rms:.1f} dB)", loc="left", fontsize=10)
    axes[-1, 0].set_xlabel("seconds")
    plt.tight_layout()
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(out_path, dpi=80)
    plt.close(fig)
    return str(out_path)

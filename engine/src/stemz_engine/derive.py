"""Derived tracks: non-destructive edits that create new aligned tracks from existing ones.

- `ambience_bed`: loop a clean region of a track across the whole timeline with equal-power
  crossfades (fills ambience that separation lost under music).
- `time_window`: a copy of a track that is audible only inside [start, end] with fades (e.g.
  "original mix until the music starts", "footsteps from there on").

Each call is recorded as a `derive` run (operation + parameters), so the result is reproducible
and inspectable like model output. Source tracks are never modified.
"""
from __future__ import annotations

import numpy as np
import soundfile as sf

from . import events
from .project import Project, ProjectError


def _read(project: Project, track: dict) -> np.ndarray:
    data, sr = sf.read(str(project.abs(track["path"])), dtype="float32", always_2d=True)
    if sr != project.sample_rate or data.shape[0] != project.working_frames:
        raise ProjectError(f"Track {track['id']} is not aligned to the project timeline")
    return data


def _cached(project: Project, op: str, params: dict, source: dict) -> dict | None:
    """Reuse an identical earlier derive run (same op, parameters and source track)."""
    run = project.find_complete_run("derive", op, params | {"sourceTrackId": source["id"]})
    if run:
        tracks = project.tracks_for_run(run["id"])
        if tracks:
            events.stage("derive", f"Reusing cached {op} ({run['id']})")
            return tracks[0]
    return None


def _register(project: Project, op: str, params: dict, audio: np.ndarray, *, name: str, category: str,
              source: dict) -> dict:
    run = project.begin_run("derive", {"name": op, "family": "stemz-derive"},
                             params | {"sourceTrackId": source["id"]})
    try:
        rel = f"{run['outputDir']}/{op}.wav"
        sf.write(str(project.abs(rel)), audio.astype(np.float32), project.sample_rate, subtype="FLOAT")
        track = project.add_track(name=name, path=rel, category=category, run_id=run["id"], kind="derived",
                                  hint=f"Derived from '{source['name']}' by {op}")
        project.finish_run(run["id"])
        return track
    except BaseException as exc:
        project.finish_run(run["id"], status="failed", error=str(exc))
        raise


def loop_region(region: np.ndarray, total: int, crossfade: int) -> np.ndarray:
    """Tile `region` to `total` frames, joining repeats with an equal-power crossfade."""
    n = region.shape[0]
    crossfade = max(0, min(crossfade, n // 2))
    if n == 0:
        raise ProjectError("Region is empty")
    if crossfade == 0:
        reps = int(np.ceil(total / n))
        return np.tile(region, (reps, 1))[:total]
    t = np.linspace(0.0, np.pi / 2, crossfade, dtype=np.float32)[:, None]
    fade_in, fade_out = np.sin(t), np.cos(t)
    step = n - crossfade
    out = np.zeros((total + n, region.shape[1]), dtype=np.float32)
    pos = 0
    first = True
    while pos < total:
        seg = region.copy()
        if not first:
            seg[:crossfade] *= fade_in
        seg[-crossfade:] *= fade_out
        out[pos:pos + n] += seg
        pos += step
        first = False
    return out[:total]


def ambience_bed(project: Project, track_id: str, start_sec: float, end_sec: float, *, crossfade_sec: float = 0.5,
                 name: str | None = None) -> dict:
    src = project.track(track_id)
    sr = project.sample_rate
    a, b = int(round(start_sec * sr)), int(round(end_sec * sr))
    if not (0 <= a < b <= project.working_frames):
        raise ProjectError(f"Region {start_sec:.3f}-{end_sec:.3f}s is outside the timeline")
    if (b - a) < sr * 0.5:
        raise ProjectError("Pick a region of at least 0.5 s for a smooth loop")
    params = {"startSec": start_sec, "endSec": end_sec, "crossfadeSec": crossfade_sec}
    if hit := _cached(project, "ambience-bed", params, src):
        return hit
    events.stage("derive", f"Looping {src['name']} {start_sec:.2f}-{end_sec:.2f}s as an ambience bed")
    audio = _read(project, src)
    bed = loop_region(audio[a:b], project.working_frames, int(crossfade_sec * sr))
    events.progress("derive", 1.0)
    return _register(project, "ambience-bed", params, bed,
                     name=name or f"Ambience bed ({src['name']} {start_sec:.1f}-{end_sec:.1f}s)",
                     category="ambience", source=src)


def window_envelope(total: int, a: int, b: int, fade: int) -> np.ndarray:
    """Gain curve: 0 outside [a, b), 1 inside, equal-power fades centred on each edge.

    Two windows that meet at the same time T with the same fade are complementary
    (sin² + cos² = 1), so "track A until T" + "track B from T" crossfade at constant power.
    """
    if fade <= 0:
        env = np.zeros(total, dtype=np.float32)
        env[a:b] = 1.0
        return env
    idx = np.arange(total, dtype=np.float64)
    half = fade / 2.0
    rise = np.clip((idx - (a - half)) / fade, 0, 1) if a > 0 else np.ones(total)
    fall = np.clip(((b + half) - idx) / fade, 0, 1) if b < total else np.ones(total)
    return (np.sin(np.pi / 2 * rise) * np.sin(np.pi / 2 * fall)).astype(np.float32)


def time_window(project: Project, track_id: str, start_sec: float | None, end_sec: float | None, *,
                fade_sec: float = 0.25, name: str | None = None) -> dict:
    src = project.track(track_id)
    sr = project.sample_rate
    total = project.working_frames
    a = 0 if start_sec is None else int(round(start_sec * sr))
    b = total if end_sec is None else int(round(end_sec * sr))
    if not (0 <= a < b <= total):
        raise ProjectError("Window is empty or outside the timeline")
    params = {"startSec": a / sr, "endSec": b / sr, "fadeSec": fade_sec}
    if hit := _cached(project, "time-window", params, src):
        return hit
    events.stage("derive", f"Windowing {src['name']}")
    audio = _read(project, src)
    out = audio * window_envelope(total, a, b, int(fade_sec * sr))[:, None]
    events.progress("derive", 1.0)
    s_txt = "start" if a == 0 else f"{a / sr:.2f}s"
    e_txt = "end" if b == total else f"{b / sr:.2f}s"
    return _register(project, "time-window", params, out,
                     name=name or f"{src['name']} ({s_txt}–{e_txt})",
                     category=src.get("category") or "other", source=src)


def region_gain(project: Project, track_id: str, start_sec: float, end_sec: float, db: float, *,
                fade_sec: float = 0.05, name: str | None = None) -> dict:
    """Copy of a track with `db` of gain applied inside [start, end] (smooth edges) — e.g. duck a
    leak of music in a footsteps stem. Gain outside the region is unchanged."""
    src = project.track(track_id)
    sr = project.sample_rate
    total = project.working_frames
    a, b = int(round(start_sec * sr)), int(round(end_sec * sr))
    if not (0 <= a < b <= total):
        raise ProjectError("Gain region is empty or outside the timeline")
    params = {"startSec": a / sr, "endSec": b / sr, "db": float(db), "fadeSec": fade_sec}
    if hit := _cached(project, "region-gain", params, src):
        return hit
    events.stage("derive", f"Applying {db:+.1f} dB to {src['name']} {a / sr:.2f}-{b / sr:.2f}s")
    audio = _read(project, src)
    inside = window_envelope(total, a, b, int(fade_sec * sr))  # 0..1 membership with smooth edges
    target = float(10 ** (db / 20))
    gain = 1.0 + (target - 1.0) * inside
    events.progress("derive", 1.0)
    return _register(project, "region-gain", params, audio * gain[:, None],
                     name=name or f"{src['name']} ({db:+.0f} dB {a / sr:.2f}-{b / sr:.2f}s)",
                     category=src.get("category") or "other", source=src)

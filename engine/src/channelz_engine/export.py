"""Export tracks: individual stems or a mix, optionally re-muxed onto the source video.

Every export is verified by reopening the written file and checking sample rate, channel
count and duration against the project timeline.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

from . import events
from .media import ffmpeg_bin, run_ffmpeg
from .project import Project, ProjectError, new_id, now_iso, slugify

FORMATS = {
    "wav": {"ext": "wav", "subtype": "PCM_24", "native": True},
    "wav32f": {"ext": "wav", "subtype": "FLOAT", "native": True},
    "aiff": {"ext": "aiff", "subtype": "PCM_24", "native": True},
    "flac": {"ext": "flac", "subtype": "PCM_24", "native": True},
    "mp3": {"ext": "mp3", "native": False},
}


def db_to_gain(db: float) -> float:
    return float(10 ** (db / 20.0))


def active_tracks(tracks: list[dict]) -> list[dict]:
    """Apply mute/solo semantics: if any track is soloed, only soloed tracks play."""
    soloed = [t for t in tracks if t.get("solo")]
    pool = soloed if soloed else tracks
    return [t for t in pool if not t.get("muted")]


def _read_range(project: Project, track: dict, start: int, end: int) -> np.ndarray:
    data, sr = sf.read(str(project.abs(track["path"])), dtype="float32", always_2d=True, start=start, stop=end)
    if sr != project.sample_rate:
        raise ProjectError(f"Track {track['id']} sample rate {sr} differs from project {project.sample_rate}")
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    want = end - start
    if data.shape[0] < want:  # pad short tracks so every export spans the full range
        data = np.pad(data, ((0, want - data.shape[0]), (0, 0)))
    return data


def _write(audio: np.ndarray, sr: int, dest: Path, fmt: str, target_sr: int | None) -> Path:
    spec = FORMATS[fmt]
    dest = dest.with_suffix("." + spec["ext"])
    dest.parent.mkdir(parents=True, exist_ok=True)
    needs_ffmpeg = (not spec["native"]) or (target_sr and target_sr != sr)
    if not needs_ffmpeg:
        sf.write(str(dest), audio, sr, subtype=spec["subtype"])
        return dest
    tmp = dest.with_name(dest.stem + ".tmp.wav")
    sf.write(str(tmp), audio, sr, subtype="FLOAT")
    args = ["-i", str(tmp)]
    if target_sr and target_sr != sr:
        args += ["-af", "aresample=filter_size=64:phase_shift=10:cutoff=0.97", "-ar", str(target_sr)]
    if fmt == "mp3":
        args += ["-c:a", "libmp3lame", "-b:a", "320k"]
    elif fmt in ("wav", "aiff"):
        args += ["-c:a", "pcm_s24le" if fmt == "wav" else "pcm_s24be"]
    elif fmt == "wav32f":
        args += ["-c:a", "pcm_f32le"]
    elif fmt == "flac":
        args += ["-c:a", "flac", "-sample_fmt", "s32"]
    run_ffmpeg(args + [str(dest)])
    tmp.unlink(missing_ok=True)
    return dest


def _ffprobe_audio(path: Path) -> dict:
    proc = subprocess.run([ffmpeg_bin("ffprobe"), "-v", "error", "-select_streams", "a:0", "-show_entries",
                           "stream=sample_rate,channels,duration:format=duration", "-of", "json", str(path)],
                          capture_output=True, text=True, check=True)
    d = json.loads(proc.stdout)
    st = d.get("streams", [{}])[0]
    return {"sampleRate": int(st.get("sample_rate", 0)), "channels": int(st.get("channels", 0)),
            "durationSec": float(st.get("duration") or d.get("format", {}).get("duration") or 0)}


def verify_output(path: Path, expected_sec: float, *, sr: int, channels: int = 2, lossy: bool = False) -> dict:
    """Reopen an exported file and compare its properties with what was requested."""
    try:
        info = sf.info(str(path))
        got = {"sampleRate": info.samplerate, "channels": info.channels, "durationSec": info.frames / info.samplerate}
    except RuntimeError:
        got = _ffprobe_audio(path)
    # Lossless: within one sample. Lossy (mp3/aac) codecs add encoder delay/padding of ~1 frame.
    tolerance = 0.06 if lossy else 1.0 / sr + 1e-9
    problems = []
    if got["sampleRate"] != sr:
        problems.append(f"sample rate {got['sampleRate']} != {sr}")
    if got["channels"] != channels:
        problems.append(f"channels {got['channels']} != {channels}")
    if abs(got["durationSec"] - expected_sec) > tolerance:
        problems.append(f"duration {got['durationSec']:.6f}s != {expected_sec:.6f}s")
    return {"path": str(path), **got, "ok": not problems, "problems": problems}


def export(project: Project, *, track_ids: list[str] | None = None, mode: str = "stems", fmt: str = "wav",
           out_dir: str | Path | None = None, start_sec: float | None = None, end_sec: float | None = None,
           sample_rate: int | None = None, mux_video: bool = False, overrides: dict | None = None,
           name: str | None = None) -> dict:
    if fmt not in FORMATS:
        raise ProjectError(f"Unknown format {fmt}. Choose from {', '.join(FORMATS)}")
    if mode not in ("stems", "mix"):
        raise ProjectError("mode must be 'stems' or 'mix'")
    sr = project.sample_rate
    total = project.working_frames
    start = 0 if start_sec is None else max(0, int(round(start_sec * sr)))
    end = total if end_sec is None else min(total, int(round(end_sec * sr)))
    if end <= start:
        raise ProjectError("Export range is empty")

    tracks = [dict(t) for t in project.data["tracks"]]
    for t in tracks:  # per-export overrides (e.g. live mixer state from the app) without touching the manifest
        t.update((overrides or {}).get(t["id"], {}))
    if track_ids:
        wanted = set(track_ids)
        missing = wanted - {t["id"] for t in tracks}
        if missing:
            raise ProjectError(f"Unknown track ids: {sorted(missing)}")
        tracks = [t for t in tracks if t["id"] in wanted]
        if mode == "mix" and overrides is None:
            # Explicitly naming tracks means "mix exactly these", regardless of saved mute/solo state.
            tracks = [t | {"muted": False, "solo": False} for t in tracks]
    selected = active_tracks(tracks) if mode == "mix" else tracks
    if not selected:
        raise ProjectError("Nothing to export: every selected track is muted")

    export_id = new_id("exp")
    out = Path(out_dir) if out_dir else project.abs(f"exports/{export_id}")
    out.mkdir(parents=True, exist_ok=True)
    target_sr = sample_rate or sr
    expected_sec = (end - start) / sr
    lossy = fmt == "mp3"
    files = []

    events.stage("export", f"Exporting {len(selected)} track(s) as {mode}")
    if mode == "stems":
        for i, t in enumerate(selected):
            audio = _read_range(project, t, start, end) * db_to_gain(float(t.get("gainDb", 0.0)))
            path = _write(audio, sr, out / slugify(f"{project.data['name']}_{t['name']}"), fmt, target_sr)
            files.append(verify_output(path, expected_sec, sr=target_sr, lossy=lossy) | {"trackId": t["id"]})
            events.progress("export", (i + 1) / len(selected))
    else:
        mix = np.zeros((end - start, 2), dtype=np.float32)
        for t in selected:
            mix += _read_range(project, t, start, end) * db_to_gain(float(t.get("gainDb", 0.0)))
        peak = float(np.max(np.abs(mix))) if mix.size else 0.0
        if peak > 1.0:
            events.warning(f"Mix peaks at {20 * np.log10(peak):+.1f} dBFS and will clip in fixed-point formats")
        label = name or "mix"
        path = _write(mix, sr, out / slugify(f"{project.data['name']}_{label}"), fmt, target_sr)
        files.append(verify_output(path, expected_sec, sr=target_sr, lossy=lossy)
                     | {"trackIds": [t["id"] for t in selected], "peakDbfs": round(20 * np.log10(peak + 1e-12), 2)})
        events.progress("export", 1.0)

    if mux_video:
        files.append(_mux_video(project, Path(files[-1]["path"]), out, start / sr, expected_sec))

    record = {
        "id": export_id, "createdAt": now_iso(), "mode": mode, "format": fmt, "sampleRate": target_sr,
        "range": {"startSec": start / sr, "endSec": end / sr},
        "tracks": [{"id": t["id"], "name": t["name"], "gainDb": t.get("gainDb", 0.0)} for t in selected],
        "outDir": str(out), "files": files, "ok": all(f.get("ok", True) for f in files),
    }
    project.data.setdefault("exports", []).append(record)
    project.save()
    return record


def _mux_video(project: Project, audio_path: Path, out: Path, start_sec: float, dur_sec: float) -> dict:
    src = project.data["source"]
    if not src["probe"].get("hasVideo"):
        raise ProjectError("Source has no video stream to mux onto")
    dest = out / f"{slugify(project.data['name'])}_with_{audio_path.stem}.mp4"
    args = []
    if start_sec > 0:
        args += ["-ss", f"{start_sec:.6f}"]
    args += ["-i", src["path"], "-i", str(audio_path), "-t", f"{dur_sec:.6f}", "-map", "0:v:0", "-map", "1:a:0"]
    # Copying video is exact only when the range starts at 0; otherwise re-encode for frame-accurate cuts.
    args += ["-c:v", "copy"] if start_sec == 0 else ["-c:v", "libx264", "-crf", "16", "-preset", "medium"]
    args += ["-c:a", "aac", "-b:a", "320k", "-movflags", "+faststart", str(dest)]
    run_ffmpeg(args)
    got = _ffprobe_audio(dest)
    ok = abs(got["durationSec"] - dur_sec) < 0.1
    return {"path": str(dest), **got, "ok": ok, "problems": [] if ok else [f"muxed audio {got['durationSec']:.3f}s vs {dur_sec:.3f}s"],
            "kind": "video"}

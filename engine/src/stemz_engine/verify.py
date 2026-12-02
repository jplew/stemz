"""Project integrity and alignment checks."""
from __future__ import annotations

import soundfile as sf

from .media import sha256_file
from .project import Project


def verify(project: Project, *, check_source_hash: bool = True) -> dict:
    checks = []

    def add(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    src = project.data["source"]
    from pathlib import Path
    sp = Path(src["path"])
    if sp.is_file():
        if check_source_hash:
            same = sha256_file(sp) == src["sha256"]
            add("source-unchanged", same, "" if same else "Source file content changed since import")
        else:
            add("source-present", True)
    else:
        add("source-present", False, f"Source missing: {sp} (project still usable from working audio)")

    frames = project.working_frames
    sr = project.sample_rate
    wp = project.working_path
    if wp.is_file():
        info = sf.info(str(wp))
        add("working-audio", info.frames == frames and info.samplerate == sr,
            f"{info.frames} frames @ {info.samplerate} Hz")
    else:
        add("working-audio", False, "missing")

    probe_dur = src["probe"].get("audio", {}).get("durationSec") or src["probe"].get("durationSec")
    if probe_dur:
        drift = abs(frames / sr - probe_dur)
        # Compressed sources (AAC) report durations rounded to the codec frame (1024 samples).
        tol = 2048 / max(1, src["probe"].get("audio", {}).get("sampleRate") or sr)
        add("working-matches-source-duration", drift <= tol, f"drift {drift * 1000:.2f} ms (tolerance {tol * 1000:.1f} ms)")

    for t in project.data["tracks"]:
        p = project.abs(t["path"])
        if not p.is_file():
            add(f"track:{t['id']}", False, f"missing file {t['path']}")
            continue
        info = sf.info(str(p))
        ok = info.frames == frames and info.samplerate == sr and t.get("offsetFrames", 0) == 0
        add(f"track:{t['id']}", ok, f"{t['name']}: {info.frames} frames @ {info.samplerate} Hz")

    for r in project.data["runs"]:
        if r["status"] == "running":
            add(f"run:{r['id']}", False, "run never finished (interrupted); it will be ignored and can be re-run")

    return {"ok": all(c["ok"] for c in checks), "checks": checks}

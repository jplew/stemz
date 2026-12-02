"""Channelz project folders and the `project.json` manifest.

Layout of a project (a directory ending in `.channelz`):

    MyClip.channelz/
      project.json          manifest (schema below), rewritten atomically
      working/source.wav    decoded working audio (float32 stereo 44.1 kHz)
      runs/<run-id>/*.wav   outputs of one processing run (never modified after the run)
      exports/              user exports

The source media is referenced by absolute path + SHA-256 and never modified or moved.
All paths inside the manifest are relative to the project directory, except `source.path`.
"""
from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import soundfile as sf

from . import SCHEMA_VERSION, __version__
from .media import WORKING_SAMPLE_RATE, ProbeResult, extract_working_audio, probe, sha256_file

MANIFEST = "project.json"
PROJECT_SUFFIX = ".channelz"


class ProjectError(RuntimeError):
    pass


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def slugify(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", text).strip("-._")
    return s or "untitled"


class Project:
    def __init__(self, root: Path, data: dict[str, Any]):
        self.root = Path(root)
        self.data = data

    # ---- paths -------------------------------------------------------------------------
    @property
    def manifest_path(self) -> Path:
        return self.root / MANIFEST

    def abs(self, rel: str) -> Path:
        return self.root / rel

    @property
    def working_path(self) -> Path:
        return self.abs(self.data["working"]["path"])

    @property
    def working_frames(self) -> int:
        return int(self.data["working"]["frames"])

    @property
    def sample_rate(self) -> int:
        return int(self.data["working"]["sampleRate"])

    # ---- persistence -------------------------------------------------------------------
    @classmethod
    def load(cls, root: str | Path) -> "Project":
        root = Path(root)
        mp = root / MANIFEST
        if not mp.is_file():
            raise ProjectError(f"Not a Channelz project (missing {MANIFEST}): {root}")
        data = json.loads(mp.read_text())
        if data.get("schemaVersion") != SCHEMA_VERSION:
            raise ProjectError(f"Unsupported project schema {data.get('schemaVersion')} (expected {SCHEMA_VERSION})")
        return cls(root, data)

    def save(self) -> None:
        self.data["updatedAt"] = now_iso()
        tmp = self.manifest_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.data, indent=2, sort_keys=False) + "\n")
        os.replace(tmp, self.manifest_path)

    # ---- creation ----------------------------------------------------------------------
    @classmethod
    def create(cls, source: str | Path, project_dir: str | Path | None = None, *, name: str | None = None) -> "Project":
        source = Path(source).resolve()
        info: ProbeResult = probe(source)
        if not info.has_audio:
            raise ProjectError(f"{source.name} has no audio stream")
        name = name or source.stem
        if project_dir is None:
            project_dir = source.parent / f"{slugify(name)}{PROJECT_SUFFIX}"
        root = Path(project_dir).resolve()
        if (root / MANIFEST).exists():
            raise ProjectError(f"A project already exists at {root}")
        if root == source.parent:
            raise ProjectError("Project directory must not be the source's own folder")
        root.mkdir(parents=True, exist_ok=True)
        working_rel = "working/source.wav"
        extract_working_audio(source, root / working_rel)
        winfo = sf.info(str(root / working_rel))
        data = {
            "schemaVersion": SCHEMA_VERSION,
            "id": new_id("prj"),
            "name": name,
            "createdAt": now_iso(),
            "updatedAt": now_iso(),
            "engineVersion": __version__,
            "source": {
                "path": str(source),
                "fileName": source.name,
                "sha256": sha256_file(source),
                "probe": info.to_dict(),
                "readOnly": True,
            },
            "working": {
                "path": working_rel,
                "sampleRate": winfo.samplerate,
                "channels": winfo.channels,
                "frames": winfo.frames,
                "format": "wav/float32",
            },
            "runs": [],
            "tracks": [
                {
                    "id": "trk_source",
                    "name": "Original mix",
                    "kind": "source",
                    "category": "mix",
                    "path": working_rel,
                    "frames": winfo.frames,
                    "sampleRate": winfo.samplerate,
                    "channels": winfo.channels,
                    "offsetFrames": 0,
                    "runId": None,
                    "gainDb": 0.0,
                    "muted": True,
                    "solo": False,
                    "note": "Decoded copy of the source audio. The source file itself is never modified.",
                }
            ],
            "regions": [],
            "labels": {},
        }
        assert winfo.samplerate == WORKING_SAMPLE_RATE
        proj = cls(root, data)
        proj.save()
        return proj

    # ---- runs & tracks -----------------------------------------------------------------
    def begin_run(self, stage: str, model: dict, settings: dict) -> dict:
        run = {
            "id": new_id("run"),
            "stage": stage,
            "model": model,
            "settings": settings,
            "status": "running",
            "startedAt": now_iso(),
            "finishedAt": None,
            "engineVersion": __version__,
            "outputDir": None,
            "error": None,
        }
        run["outputDir"] = f"runs/{run['id']}"
        self.abs(run["outputDir"]).mkdir(parents=True, exist_ok=True)
        self.data["runs"].append(run)
        self.save()
        return run

    def finish_run(self, run_id: str, *, status: str = "complete", error: str | None = None, extra: dict | None = None) -> dict:
        run = self.run(run_id)
        run["status"] = status
        run["finishedAt"] = now_iso()
        run["error"] = error
        if extra:
            run.update(extra)
        self.save()
        return run

    def run(self, run_id: str) -> dict:
        for r in self.data["runs"]:
            if r["id"] == run_id:
                return r
        raise ProjectError(f"No run {run_id}")

    def find_complete_run(self, stage: str, model_name: str, settings: dict) -> dict | None:
        """Cache lookup: a finished run with identical model + settings on the same working audio."""
        for r in reversed(self.data["runs"]):
            if (r["stage"] == stage and r["status"] == "complete" and r["model"].get("name") == model_name
                    and r["settings"] == settings):
                if all(self.abs(t["path"]).is_file() for t in self.tracks_for_run(r["id"])):
                    return r
        return None

    def add_track(self, *, name: str, path: str, category: str, run_id: str | None, kind: str = "stem",
                  stem: str | None = None, hint: str | None = None) -> dict:
        info = sf.info(str(self.abs(path)))
        track = {
            "id": new_id("trk"),
            "name": name,
            "kind": kind,
            "category": category,
            "stem": stem,
            "path": path,
            "frames": info.frames,
            "sampleRate": info.samplerate,
            "channels": info.channels,
            "offsetFrames": 0,
            "runId": run_id,
            "gainDb": 0.0,
            "muted": False,
            "solo": False,
            "hint": hint,
        }
        self.data["tracks"].append(track)
        self.save()
        return track

    def tracks_for_run(self, run_id: str) -> list[dict]:
        return [t for t in self.data["tracks"] if t.get("runId") == run_id]

    def track(self, track_id: str) -> dict:
        for t in self.data["tracks"]:
            if t["id"] == track_id:
                return t
        raise ProjectError(f"No track {track_id}")

    def update_track(self, track_id: str, **changes: Any) -> dict:
        allowed = {"name", "category", "gainDb", "muted", "solo", "note"}
        bad = set(changes) - allowed
        if bad:
            raise ProjectError(f"Cannot change {sorted(bad)} on a track")
        t = self.track(track_id)
        t.update(changes)
        self.save()
        return t

    def summary(self) -> dict:
        return {
            "projectDir": str(self.root),
            "id": self.data["id"],
            "name": self.data["name"],
            "durationSec": self.working_frames / self.sample_rate,
            "tracks": [{k: t.get(k) for k in ("id", "name", "category", "kind", "path", "frames")} for t in self.data["tracks"]],
            "runs": [{k: r.get(k) for k in ("id", "stage", "status", "startedAt", "finishedAt")} | {"model": r["model"].get("name")}
                     for r in self.data["runs"]],
        }

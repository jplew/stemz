"""Recipes and variants: how an agent proposes candidates for review.

A **recipe** is one JSON document that fully describes a candidate mix:

    {
      "name": "Footsteps after 8.35 s, horn ducked",
      "note": "Why this candidate exists / what to listen for",
      "steps": [
        {"id": "sep",   "op": "separate", "model": "htdemucs", "shifts": 1},
        {"id": "pre",   "op": "window", "track": "source", "end": 8.35},
        {"id": "steps", "op": "window", "track": "sep.drums", "start": 8.35},
        {"id": "duck",  "op": "gain",   "track": "steps", "start": 8.9, "end": 9.6, "db": -12},
        {"id": "bed",   "op": "bed",    "track": "sep.other", "start": 4.3, "end": 8.3},
        {"id": "bed2",  "op": "window", "track": "bed", "start": 8.35}
      ],
      "mix": [{"track": "pre"}, {"track": "duck"}, {"track": "bed2", "gainDb": -1}]
    }

Track references (`track` fields and `mix[].track`) may be:
  - `source`               the original mix
  - `<stepId>`             the output of an earlier derive step
  - `<stepId>.<stem>`      one stem of an earlier `separate` step (drums, bass, other, vocals, ...)
  - a literal track id     (`trk_...`) already in the project

Rendering a recipe produces a **variant**: a recorded candidate with a review WAV (aligned to the
timeline), deliverables (48 kHz WAV and, for video sources, an MP4 with the new audio), a status
(`candidate` / `picked` / `rejected`) and notes. Every step is cached by its parameters, so
re-rendering a recipe with one change only recomputes what changed.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import soundfile as sf

from . import events
from .project import Project, ProjectError, new_id, now_iso

STATUSES = ("candidate", "picked", "rejected")

OPS = {
    "separate": {"required": [], "optional": {"model": "htdemucs", "shifts": 1, "overlap": 0.25, "seed": 0},
                 "help": "Music source separation; reference stems as <stepId>.<stem>"},
    "window": {"required": ["track"], "optional": {"start": None, "end": None, "fade": 0.25},
               "help": "Track audible only between start and end (equal-power fades; complementary when two windows meet)"},
    "bed": {"required": ["track", "start", "end"], "optional": {"crossfade": 0.5},
            "help": "Loop a clean region of a track over the whole timeline (ambience fill)"},
    "gain": {"required": ["track", "start", "end", "db"], "optional": {"fade": 0.05},
             "help": "Apply db of gain inside [start, end] with smooth edges (duck a leak, lift a moment)"},
}

RECIPE_SCHEMA = {
    "steps": "list of {id, op, ...params}; ops: " + ", ".join(OPS),
    "ops": {k: {"required": v["required"], "optional": v["optional"], "help": v["help"]} for k, v in OPS.items()},
    "mix": "list of {track, gainDb?}; summed to make the candidate",
    "references": ["source", "<stepId>", "<stepId>.<stem>", "trk_<id>"],
    "name": "short label shown on the review card",
    "note": "what changed and what to listen for (shown to the reviewer)",
    "listen": "optional list of {start, end, label}: ranges the reviewer should loop (one-click in the app)",
}


def load_recipe(spec: str) -> dict:
    """Accept inline JSON, a path to a JSON file, or '-' for stdin."""
    import sys
    if spec == "-":
        text = sys.stdin.read()
    elif spec.lstrip().startswith(("{", "[")):
        text = spec
    else:
        if not Path(spec).is_file():
            raise ProjectError(f"Recipe file not found: {spec}")
        text = Path(spec).read_text()
    try:
        recipe = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ProjectError(f"Recipe is not valid JSON (or a readable file): {exc}") from exc
    validate(recipe)
    return recipe


def validate(recipe: dict) -> None:
    if not isinstance(recipe, dict):
        raise ProjectError("Recipe must be a JSON object")
    steps = recipe.get("steps", [])
    mix = recipe.get("mix")
    if not isinstance(steps, list) or not isinstance(mix, list) or not mix:
        raise ProjectError("Recipe needs a 'steps' list and a non-empty 'mix' list")
    seen: dict[str, str] = {}
    for i, s in enumerate(steps):
        sid, op = s.get("id"), s.get("op")
        if not sid or not isinstance(sid, str) or "." in sid or sid == "source" or sid.startswith("trk_"):
            raise ProjectError(f"Step {i}: needs an 'id' without dots (not 'source' or 'trk_...')")
        if sid in seen:
            raise ProjectError(f"Step id '{sid}' is used twice")
        if op not in OPS:
            raise ProjectError(f"Step '{sid}': unknown op '{op}'. Ops: {', '.join(OPS)}")
        allowed = set(OPS[op]["required"]) | set(OPS[op]["optional"]) | {"id", "op", "name"}
        if missing := [k for k in OPS[op]["required"] if k not in s]:
            raise ProjectError(f"Step '{sid}' ({op}) is missing {missing}")
        if extra := sorted(set(s) - allowed):
            raise ProjectError(f"Step '{sid}' ({op}) has unknown parameters {extra}")
        if "track" in s:
            _check_ref(s["track"], seen, f"step '{sid}'")
        seen[sid] = op
    for r in recipe.get("listen", []) or []:
        if not (isinstance(r, dict) and isinstance(r.get("start"), (int, float)) and isinstance(r.get("end"), (int, float))
                and r["end"] > r["start"]):
            raise ProjectError("Each 'listen' entry needs numeric start < end (and an optional label)")
    for m in mix:
        if not isinstance(m, dict) or "track" not in m:
            raise ProjectError("Each mix entry needs a 'track'")
        if extra := sorted(set(m) - {"track", "gainDb"}):
            raise ProjectError(f"Mix entry {m['track']} has unknown keys {extra}")
        _check_ref(m["track"], seen, "mix")


def _check_ref(ref: str, seen: dict[str, str], where: str) -> None:
    if ref == "source" or ref.startswith("trk_"):
        return
    base, _, stem = ref.partition(".")
    if base not in seen:
        raise ProjectError(f"{where}: '{ref}' does not refer to an earlier step")
    if seen[base] == "separate" and not stem:
        raise ProjectError(f"{where}: '{ref}' is a separate step; name a stem, e.g. '{base}.drums'")
    if seen[base] != "separate" and stem:
        raise ProjectError(f"{where}: '{ref}' — only separate steps have stems")


def _resolve(project: Project, ref: str, outputs: dict) -> dict:
    if ref == "source":
        return project.track("trk_source")
    if ref.startswith("trk_"):
        return project.track(ref)
    base, _, stem = ref.partition(".")
    out = outputs[base]
    if stem:
        for t in out:
            if t.get("stem") == stem:
                return t
        raise ProjectError(f"'{base}' has no stem '{stem}'. Stems: {[t.get('stem') for t in out]}")
    return out


def run_steps(project: Project, recipe: dict) -> dict[str, object]:
    from .derive import ambience_bed, region_gain, time_window
    outputs: dict[str, object] = {}
    for s in recipe.get("steps", []):
        op = s["op"]
        p = OPS[op]["optional"] | {k: v for k, v in s.items() if k not in ("id", "op")}
        events.stage("recipe", f"Step {s['id']} ({op})")
        if op == "separate":
            from .separate import separate
            res = separate(project, p["model"], shifts=p["shifts"], overlap=p["overlap"], seed=p["seed"])
            outputs[s["id"]] = res["tracks"]
            continue
        src = _resolve(project, p["track"], outputs)
        if op == "window":
            outputs[s["id"]] = time_window(project, src["id"], p["start"], p["end"], fade_sec=p["fade"], name=p.get("name"))
        elif op == "bed":
            outputs[s["id"]] = ambience_bed(project, src["id"], p["start"], p["end"], crossfade_sec=p["crossfade"],
                                            name=p.get("name"))
        elif op == "gain":
            outputs[s["id"]] = region_gain(project, src["id"], p["start"], p["end"], p["db"], fade_sec=p["fade"],
                                           name=p.get("name"))
    return outputs


def _level(audio: np.ndarray) -> dict:
    rms = float(np.sqrt(np.mean(audio.astype(np.float64) ** 2))) if audio.size else 0.0
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    return {"rmsDb": round(20 * np.log10(rms + 1e-12), 2), "peakDb": round(20 * np.log10(peak + 1e-12), 2)}


def variants(project: Project) -> list[dict]:
    return project.data.setdefault("variants", [])


def variant(project: Project, variant_id: str) -> dict:
    for v in variants(project):
        if v["id"] == variant_id:
            return v
    raise ProjectError(f"No variant {variant_id}")


def create_variant(project: Project, recipe: dict, *, name: str | None = None, note: str | None = None,
                   deliverables: bool = True) -> dict:
    validate(recipe)
    outputs = run_steps(project, recipe)
    mix_tracks = []
    for m in recipe["mix"]:
        t = _resolve(project, m["track"], outputs)
        if isinstance(t, list):
            raise ProjectError(f"Mix entry '{m['track']}' is a whole separation; name a stem")
        mix_tracks.append((t, float(m.get("gainDb", 0.0))))

    events.stage("variant", "Rendering review mix")
    total, sr = project.working_frames, project.sample_rate
    mix = np.zeros((total, 2), dtype=np.float32)
    for t, db in mix_tracks:
        data, tsr = sf.read(str(project.abs(t["path"])), dtype="float32", always_2d=True)
        if tsr != sr or data.shape[0] != total:
            raise ProjectError(f"Track {t['id']} is not aligned to the timeline")
        if data.shape[1] == 1:
            data = np.repeat(data, 2, axis=1)
        mix += data * float(10 ** (db / 20))

    vid = new_id("var")
    vdir = f"variants/{vid}"
    project.abs(vdir).mkdir(parents=True, exist_ok=True)
    review_rel = f"{vdir}/review.wav"
    sf.write(str(project.abs(review_rel)), mix, sr, subtype="FLOAT")
    (project.abs(vdir) / "recipe.json").write_text(json.dumps(recipe, indent=2) + "\n")
    level = _level(mix)
    if level["peakDb"] > 0:
        events.warning(f"Variant peaks at {level['peakDb']:+.1f} dBFS; deliverables will clip")

    record = {
        "id": vid,
        "name": name or recipe.get("name") or f"Variant {len(variants(project)) + 1}",
        "note": note if note is not None else recipe.get("note"),
        "status": "candidate",
        "createdAt": now_iso(),
        "recipe": recipe,
        "stepTracks": {k: ([t["id"] for t in v] if isinstance(v, list) else v["id"]) for k, v in outputs.items()},
        "mix": [{"trackId": t["id"], "trackName": t["name"], "gainDb": db} for t, db in mix_tracks],
        "review": {"path": review_rel, "sampleRate": sr, "frames": total} | level,
        "files": [],
        "reviewerNote": None,
    }
    variants(project).append(record)
    project.save()

    if deliverables:
        record["files"] = render_deliverables(project, record)
        project.save()
    return record


def render_deliverables(project: Project, record: dict) -> list[dict]:
    """48 kHz 24-bit WAV of the candidate, plus an MP4 with the source video when there is one."""
    from .export import export
    ids = [m["trackId"] for m in record["mix"]]
    overrides = {}
    for m in record["mix"]:
        overrides[m["trackId"]] = {"gainDb": m["gainDb"], "muted": False, "solo": False}
    if len(set(ids)) != len(ids):
        events.warning("A track appears twice in the mix; deliverables use it once (review mix is exact)")
    has_video = bool(project.data["source"]["probe"].get("hasVideo"))
    rec = export(project, track_ids=sorted(set(ids)), mode="mix", fmt="wav", out_dir=project.abs(f"variants/{record['id']}"),
                 sample_rate=48000, mux_video=has_video, overrides=overrides, name=record["name"])
    return [{k: v for k, v in f.items() if k not in ("trackIds",)} | {"kind": f.get("kind", "audio")}
            for f in rec["files"]]


def set_variant(project: Project, variant_id: str, *, status: str | None = None, note: str | None = None,
                reviewer_note: str | None = None, name: str | None = None) -> dict:
    v = variant(project, variant_id)
    if status is not None:
        if status not in STATUSES:
            raise ProjectError(f"Status must be one of {STATUSES}")
        if status == "picked":  # one pick per project; the previous pick goes back to the pool
            for o in variants(project):
                if o["status"] == "picked" and o["id"] != variant_id:
                    o["status"] = "candidate"
        v["status"] = status
    if note is not None:
        v["note"] = note
    if reviewer_note is not None:
        v["reviewerNote"] = reviewer_note
    if name is not None:
        v["name"] = name
    v["updatedAt"] = now_iso()
    project.save()
    return v


def remove_variant(project: Project, variant_id: str) -> dict:
    v = variant(project, variant_id)
    project.data["variants"] = [o for o in variants(project) if o["id"] != variant_id]
    project.save()
    return {"removed": variant_id, "note": f"Files kept in variants/{variant_id}"} | {"name": v["name"]}


def summary(v: dict) -> dict:
    return {k: v.get(k) for k in ("id", "name", "status", "note", "reviewerNote", "createdAt")} | {
        "review": v["review"], "files": [f["path"] for f in v.get("files", [])]}

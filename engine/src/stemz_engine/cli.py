"""`stemz` command line.

Every command prints JSON Lines on stdout (see events.py) ending in one `result` or `error`
event, and exits non-zero on failure. Processing commands enforce offline mode; only
`models fetch` may use the network.
"""
from __future__ import annotations

import argparse
import json
import sys
import traceback

from . import __version__, events, models, offline


def _project(path: str):
    from .project import Project
    return Project.load(path)


def cmd_probe(a):
    from .media import probe
    events.result("probe", probe(a.file).to_dict())


def cmd_create(a):
    from .project import Project
    events.stage("prepare", "Probing and decoding source audio")
    p = Project.create(a.source, a.project, name=a.name)
    events.progress("prepare", 1.0)
    events.result("create", p.summary())


def cmd_info(a):
    p = _project(a.project)
    events.result("info", p.data if a.full else p.summary())


def cmd_separate(a):
    from .separate import separate
    p = _project(a.project)
    for r in p.data["runs"]:  # a previous engine process died mid-run
        if r["status"] == "running":
            p.finish_run(r["id"], status="interrupted", error="Engine stopped before the run finished")
    res = separate(p, a.model, shifts=a.shifts, overlap=a.overlap, device=a.device, force=a.force, seed=a.seed)
    events.result("separate", {"runId": res["run"]["id"], "cached": res["cached"], "tracks": res["tracks"],
                               "elapsedSec": res["run"].get("elapsedSec")})


def cmd_export(a):
    from .export import export
    p = _project(a.project)
    overrides = json.loads(a.overrides) if a.overrides else None
    rec = export(p, track_ids=a.tracks.split(",") if a.tracks else None, mode=a.mode, fmt=a.format,
                 out_dir=a.out, start_sec=a.start, end_sec=a.end, sample_rate=a.sample_rate,
                 mux_video=a.mux_video, overrides=overrides, name=a.name)
    events.result("export", rec)
    if not rec["ok"]:
        raise SystemExit(3)


def cmd_verify(a):
    from .verify import verify
    res = verify(_project(a.project), check_source_hash=not a.skip_hash)
    events.result("verify", res)
    if not res["ok"]:
        raise SystemExit(4)


def cmd_track(a):
    p = _project(a.project)
    changes = {}
    if a.name is not None:
        changes["name"] = a.name
    if a.category is not None:
        changes["category"] = a.category
    if a.gain_db is not None:
        changes["gainDb"] = a.gain_db
    if a.mute is not None:
        changes["muted"] = a.mute == "on"
    if a.solo is not None:
        changes["solo"] = a.solo == "on"
    events.result("track", p.update_track(a.track_id, **changes))


def cmd_bed(a):
    from .derive import ambience_bed
    p = _project(a.project)
    events.result("bed", ambience_bed(p, a.track_id, a.start, a.end, crossfade_sec=a.crossfade, name=a.name))


def cmd_window(a):
    from .derive import time_window
    p = _project(a.project)
    events.result("window", time_window(p, a.track_id, a.start, a.end, fade_sec=a.fade, name=a.name))


def cmd_gain(a):
    from .derive import region_gain
    p = _project(a.project)
    events.result("gain", region_gain(p, a.track_id, a.start, a.end, a.db, fade_sec=a.fade, name=a.name))


def cmd_variant(a):
    from . import recipe as rc
    p = _project(a.project)
    if a.variant_cmd == "create":
        rec = rc.create_variant(p, rc.load_recipe(a.recipe), name=a.name, note=a.note, deliverables=not a.no_deliverables)
        events.result("variant", rec)
    elif a.variant_cmd == "list":
        vs = rc.variants(p)
        events.result("variants", {"variants": vs if a.full else [rc.summary(v) for v in vs]})
    elif a.variant_cmd == "show":
        events.result("variant", rc.variant(p, a.variant_id))
    elif a.variant_cmd == "set":
        events.result("variant", rc.set_variant(p, a.variant_id, status=a.status, note=a.note,
                                                reviewer_note=a.reviewer_note, name=a.name))
    elif a.variant_cmd == "rm":
        events.result("variant-rm", rc.remove_variant(p, a.variant_id))


def cmd_analyze(a):
    from .analyze import analyze
    p = _project(a.project)
    ids = a.tracks.split(",") if a.tracks else None
    events.result("analyze", analyze(p, ids, regions=a.regions, hop_sec=a.hop, timeline=not a.no_timeline))


def cmd_spectrogram(a):
    from .analyze import spectrogram_png
    p = _project(a.project)
    ids = a.tracks.split(",")
    out = a.out or str(p.abs(f"analysis/spectrogram_{'_'.join(ids)[:80]}.png"))
    events.result("spectrogram", {"path": spectrogram_png(p, ids, out, start_sec=a.start, end_sec=a.end)})


def _subparsers(ap: argparse.ArgumentParser, prefix: str = "") -> dict:
    out = {}
    for act in ap._actions:
        if isinstance(act, argparse._SubParsersAction):
            helps = {c.dest: c.help for c in act._choices_actions}
            for name, sp in act.choices.items():
                sp.description = sp.description or helps.get(name)
                nested = _subparsers(sp, f"{prefix}{name} ")
                out.update(nested if nested else {f"{prefix}{name}": sp})
    return out


def cmd_describe(a):
    from .recipe import RECIPE_SCHEMA, STATUSES
    commands = {}
    for name, sp in _subparsers(build_parser()).items():
        commands[name] = {"help": sp.description or "", "args": [
            {"name": (act.option_strings[-1] if act.option_strings else act.dest),
             "required": bool(act.required) or not act.option_strings,
             "default": None if act.default is argparse.SUPPRESS else act.default,
             "choices": list(act.choices) if act.choices and not isinstance(act.choices, dict) else None,
             "help": act.help}
            for act in sp._actions if not isinstance(act, (argparse._HelpAction, argparse._SubParsersAction))]}
    events.result("describe", {
        "engine": f"stemz {__version__}",
        "protocol": "Every command prints JSON Lines (stage/progress/warning/log) and ends with one result or error event.",
        "workflow": [
            "create <video> -> project folder (*.stemz)",
            "separate (or a separate step inside a recipe) -> stems",
            "analyze / spectrogram -> numeric and visual 'listening': find music leaks, footsteps, gaps",
            "variant create --recipe -> a candidate (review mix + 48 kHz WAV + MP4); make 2-5 that differ meaningfully",
            "review -> opens the app so the human compares candidates against the video and picks one",
            "variant list -> read status / reviewerNote back; iterate on the picked recipe if asked",
        ],
        "recipe": RECIPE_SCHEMA, "variantStatuses": list(STATUSES), "commands": commands})


def cmd_review(a):
    import os
    import subprocess
    from pathlib import Path
    p = _project(a.project)
    candidates = [os.environ.get("STEMZ_APP"), str(Path(__file__).resolve().parents[3] / "build" / "Stemz.app"),
                  "/Applications/Stemz.app", str(Path.home() / "Applications" / "Stemz.app")]
    app = next((c for c in candidates if c and Path(c).is_dir()), None)
    if not app:
        raise RuntimeError("Stemz.app not found (set STEMZ_APP or run scripts/build_app.sh)")
    subprocess.run(["open", "-a", app, str(p.root)], check=True)
    events.result("review", {"app": app, "project": str(p.root), "variants": len(p.data.get("variants", []))})


def cmd_models(a):
    if a.models_cmd == "list":
        events.result("models", {"modelsDir": str(models.models_dir()), "models": models.inventory()})
    elif a.models_cmd == "fetch":
        names = list(models.REGISTRY) if a.name == "all" else [a.name]
        out = {}
        for n in names:
            events.stage("fetch", f"Downloading {n} (network)")
            out[n] = str(models.fetch(n))
        events.result("models-fetch", out)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="stemz", description="Stemz local media engine")
    ap.add_argument("--version", action="version", version=f"stemz {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("probe", help="Inspect a media file")
    s.add_argument("file"); s.set_defaults(fn=cmd_probe, offline=True)

    s = sub.add_parser("create", help="Create a project from a media file")
    s.add_argument("source"); s.add_argument("--project", help="Project directory (default: <source>.stemz next to source)")
    s.add_argument("--name"); s.set_defaults(fn=cmd_create, offline=True)

    s = sub.add_parser("info", help="Show a project")
    s.add_argument("project"); s.add_argument("--full", action="store_true"); s.set_defaults(fn=cmd_info, offline=True)

    s = sub.add_parser("separate", help="Run music source separation")
    s.add_argument("project"); s.add_argument("--model", default=models.DEFAULT_MODEL, choices=list(models.REGISTRY))
    s.add_argument("--shifts", type=int, default=1, help="Random-shift passes averaged (quality vs time)")
    s.add_argument("--overlap", type=float, default=0.25)
    s.add_argument("--device", default="cpu", choices=["cpu", "mps", "auto"])
    s.add_argument("--force", action="store_true", help="Ignore cached results")
    s.add_argument("--seed", type=int, default=0, help="Seed for random shifts (recorded for reproducibility)")
    s.set_defaults(fn=cmd_separate, offline=True)

    s = sub.add_parser("export", help="Export stems or a mix")
    s.add_argument("project"); s.add_argument("--tracks", help="Comma-separated track ids (default: all)")
    s.add_argument("--mode", choices=["stems", "mix"], default="stems")
    s.add_argument("--format", default="wav", choices=["wav", "wav32f", "aiff", "flac", "mp3"])
    s.add_argument("--out"); s.add_argument("--start", type=float); s.add_argument("--end", type=float)
    s.add_argument("--sample-rate", type=int); s.add_argument("--mux-video", action="store_true")
    s.add_argument("--overrides", help='JSON {trackId: {gainDb, muted, solo}} applied for this export only')
    s.add_argument("--name", help="Label for a mix export")
    s.set_defaults(fn=cmd_export, offline=True)

    s = sub.add_parser("verify", help="Check project integrity and alignment")
    s.add_argument("project"); s.add_argument("--skip-hash", action="store_true"); s.set_defaults(fn=cmd_verify, offline=True)

    s = sub.add_parser("track", help="Rename / recategorise / set mixer state of a track")
    s.add_argument("project"); s.add_argument("track_id"); s.add_argument("--name"); s.add_argument("--category")
    s.add_argument("--gain-db", type=float); s.add_argument("--mute", choices=["on", "off"]); s.add_argument("--solo", choices=["on", "off"])
    s.set_defaults(fn=cmd_track, offline=True)

    s = sub.add_parser("bed", help="Loop a clean region of a track into a full-length ambience bed")
    s.add_argument("project"); s.add_argument("track_id")
    s.add_argument("--start", type=float, required=True); s.add_argument("--end", type=float, required=True)
    s.add_argument("--crossfade", type=float, default=0.5); s.add_argument("--name")
    s.set_defaults(fn=cmd_bed, offline=True)

    s = sub.add_parser("window", help="Copy of a track audible only between --start and --end (with fades)")
    s.add_argument("project"); s.add_argument("track_id")
    s.add_argument("--start", type=float); s.add_argument("--end", type=float)
    s.add_argument("--fade", type=float, default=0.25); s.add_argument("--name")
    s.set_defaults(fn=cmd_window, offline=True)

    s = sub.add_parser("gain", help="Copy of a track with --db applied between --start and --end (smooth edges)")
    s.add_argument("project"); s.add_argument("track_id")
    s.add_argument("--start", type=float, required=True); s.add_argument("--end", type=float, required=True)
    s.add_argument("--db", type=float, required=True); s.add_argument("--fade", type=float, default=0.05); s.add_argument("--name")
    s.set_defaults(fn=cmd_gain, offline=True)

    s = sub.add_parser("variant", help="Candidates for review: render a recipe, list, set status/notes")
    vs = s.add_subparsers(dest="variant_cmd", required=True)
    v = vs.add_parser("create", help="Render a recipe (inline JSON, file path or '-') into a candidate")
    v.add_argument("project"); v.add_argument("--recipe", required=True); v.add_argument("--name"); v.add_argument("--note")
    v.add_argument("--no-deliverables", action="store_true", help="Only the review mix (skip 48 kHz WAV / MP4)")
    v.set_defaults(fn=cmd_variant, offline=True)
    v = vs.add_parser("list", help="All candidates with status and reviewer notes")
    v.add_argument("project"); v.add_argument("--full", action="store_true"); v.set_defaults(fn=cmd_variant, offline=True)
    v = vs.add_parser("show", help="One candidate in full (recipe, tracks, files)")
    v.add_argument("project"); v.add_argument("variant_id"); v.set_defaults(fn=cmd_variant, offline=True)
    v = vs.add_parser("set", help="Change status / notes / name of a candidate")
    v.add_argument("project"); v.add_argument("variant_id")
    v.add_argument("--status", choices=["candidate", "picked", "rejected"])
    v.add_argument("--note", help="Agent's description"); v.add_argument("--reviewer-note", help="Reviewer's feedback")
    v.add_argument("--name"); v.set_defaults(fn=cmd_variant, offline=True)
    v = vs.add_parser("rm", help="Remove a candidate from the project (files are kept)")
    v.add_argument("project"); v.add_argument("variant_id"); v.set_defaults(fn=cmd_variant, offline=True)

    s = sub.add_parser("analyze", help="Numeric listening: loudness, tonality (music-ness) and onsets per track or variant")
    s.add_argument("project"); s.add_argument("--tracks", help="Comma-separated track or variant ids (default: all tracks)")
    s.add_argument("--regions", help="Summaries over ranges, e.g. '0-8.35,8.35-end'")
    s.add_argument("--hop", type=float, default=0.1, help="Timeline resolution in seconds")
    s.add_argument("--no-timeline", action="store_true", help="Only region summaries and onsets")
    s.set_defaults(fn=cmd_analyze, offline=True)

    s = sub.add_parser("spectrogram", help="PNG spectrogram of tracks/variants stacked on one time axis")
    s.add_argument("project"); s.add_argument("--tracks", required=True, help="Comma-separated track or variant ids")
    s.add_argument("--out"); s.add_argument("--start", type=float); s.add_argument("--end", type=float)
    s.set_defaults(fn=cmd_spectrogram, offline=True)

    s = sub.add_parser("describe", help="Machine-readable catalog of commands, recipe ops and the agent workflow")
    s.set_defaults(fn=cmd_describe, offline=True)

    s = sub.add_parser("review", help="Open the project in the Stemz app for review")
    s.add_argument("project"); s.set_defaults(fn=cmd_review, offline=True)

    s = sub.add_parser("models", help="Model inventory and downloads")
    ms = s.add_subparsers(dest="models_cmd", required=True)
    ms.add_parser("list").set_defaults(fn=cmd_models, offline=True)
    f = ms.add_parser("fetch", help="Download weights (the only command that uses the network)")
    f.add_argument("name", help="Model name or 'all'"); f.set_defaults(fn=cmd_models, offline=False)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if getattr(args, "offline", True):
        offline.enforce()
    try:
        args.fn(args)
        return 0
    except SystemExit as e:
        return int(e.code or 0)
    except KeyboardInterrupt:
        events.error("Cancelled", kind="cancelled")
        return 130
    except Exception as exc:  # report every failure as a structured event for the app
        events.log(traceback.format_exc())
        events.error(str(exc), kind=type(exc).__name__)
        return 1


if __name__ == "__main__":
    sys.exit(main())

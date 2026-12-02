"""`channelz-engine` command line.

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
    ap = argparse.ArgumentParser(prog="channelz-engine", description="Channelz local media engine")
    ap.add_argument("--version", action="version", version=f"channelz-engine {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("probe", help="Inspect a media file")
    s.add_argument("file"); s.set_defaults(fn=cmd_probe, offline=True)

    s = sub.add_parser("create", help="Create a project from a media file")
    s.add_argument("source"); s.add_argument("--project", help="Project directory (default: <source>.channelz next to source)")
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

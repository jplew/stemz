"""Music source separation (Demucs) on a project's working audio.

Weights are loaded directly from the Channelz model directory (safetensors + bag yaml), so no
HuggingFace or network call happens during processing. Results are cached: re-running with
the same model and settings reuses the finished run.
"""
from __future__ import annotations

import math
import os
import random
import time
import traceback
from pathlib import Path

import numpy as np
import soundfile as sf

from . import events, models
from .project import Project


def _load_bag(model_name: str):
    import yaml
    from demucs.apply import BagOfModels
    from demucs.hf import load_safetensors_model

    snap = models.snapshot_path(model_name)
    yaml_files = list(snap.glob(f"{model_name}.yaml")) or list(snap.glob("*.yaml"))
    with open(yaml_files[0]) as f:
        bag = yaml.safe_load(f)
    loaded = [load_safetensors_model(snap / f"{sig}.safetensors") for sig in bag["models"]]
    model = BagOfModels(loaded, bag.get("weights"), bag.get("segment"))
    model.eval()
    return model, bag


def _resolve_device(device: str) -> str:
    import torch

    if device == "auto":
        # Phase 0: HTDemucs fails on MPS with torch 2.5.1 ("Output channels > 65536 not supported"),
        # and PYTORCH_ENABLE_MPS_FALLBACK does not cover it. CPU runs ~2x faster than real time on an M3 Pro.
        return "cpu"
    return device


def separate(project: Project, model_name: str = models.DEFAULT_MODEL, *, shifts: int = 1, overlap: float = 0.25,
             device: str = "cpu", force: bool = False, seed: int = 0) -> dict:
    spec = models.get(model_name)
    settings = {"shifts": int(shifts), "overlap": float(overlap), "device": device, "split": True, "seed": int(seed)}

    if not force:
        cached = project.find_complete_run("separate", model_name, settings)
        if cached:
            events.stage("separate", f"Reusing cached {model_name} run {cached['id']}")
            events.progress("separate", 1.0)
            return {"run": cached, "tracks": project.tracks_for_run(cached["id"]), "cached": True}

    if device in ("mps", "auto"):
        # Some HTDemucs ops are not implemented on MPS; fall back to CPU per-op instead of failing.
        os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

    import torch
    from demucs.apply import apply_model

    events.stage("load-model", f"Loading {model_name}")
    model, bag = _load_bag(model_name)
    resolved = _resolve_device(device)
    run = project.begin_run("separate", {
        "name": spec.name, "family": spec.family, "hfRepo": spec.hf_repo,
        "hfRevision": str(models.snapshot_path(model_name).name), "bagModels": bag["models"],
        "weightsLicense": spec.weights_license, "licenceStatus": spec.licence_status,
        "torch": torch.__version__,
    }, settings)

    try:
        events.stage("separate", f"Separating with {model_name} on {resolved}")
        audio, sr = sf.read(str(project.working_path), dtype="float32", always_2d=True)
        if sr != model.samplerate:
            raise RuntimeError(f"Working audio is {sr} Hz but {model_name} expects {model.samplerate} Hz")
        frames = audio.shape[0]
        mix = torch.from_numpy(audio.T.copy())  # (channels, frames)
        if mix.shape[0] == 1:
            mix = mix.repeat(2, 1)
        ref = mix.mean(0)
        mean, std = ref.mean(), ref.std() + 1e-8
        normed = (mix - mean) / std

        n_models = len(model.models)
        segment_len = int(model.samplerate * float(bag.get("segment") or model.models[0].segment))
        stride = max(1, int((1 - overlap) * segment_len))
        expected = n_models * max(1, shifts) * max(1, math.ceil((frames + int(0.5 * model.samplerate)) / stride))
        done = {"n": 0}

        def on_chunk(d: dict) -> None:
            if d.get("state") == "end":
                done["n"] += 1
                events.progress("separate", min(0.99, done["n"] / expected))

        # Demucs draws random time shifts from Python's `random`; seed it so runs are reproducible.
        random.seed(seed)
        torch.manual_seed(seed)
        t0 = time.monotonic()
        with torch.no_grad():
            out = apply_model(model, normed[None], shifts=shifts, split=True, overlap=overlap,
                              progress=False, device=resolved, num_workers=0, callback=on_chunk)[0]
        out = out * std + mean
        elapsed = time.monotonic() - t0

        events.stage("write-stems", "Writing stems")
        out_dir = project.abs(run["outputDir"])
        stems_by_name = {s.stem: s for s in spec.stems}
        tracks = []
        for idx, source_name in enumerate(model.sources):
            arr = out[idx].cpu().numpy().T.astype(np.float32)
            if arr.shape[0] != frames:  # Demucs trims to input length; enforce alignment strictly
                raise RuntimeError(f"Stem {source_name} has {arr.shape[0]} frames, expected {frames}")
            rel = f"{run['outputDir']}/{source_name}.wav"
            sf.write(str(project.abs(rel)), arr, sr, subtype="FLOAT")
            s = stems_by_name.get(source_name)
            tracks.append(project.add_track(
                name=s.label if s else source_name.title(), path=rel,
                category=s.category if s else "music", run_id=run["id"], stem=source_name,
                hint=s.hint if s else None))
        project.finish_run(run["id"], extra={"elapsedSec": round(elapsed, 2), "resolvedDevice": resolved,
                                             "stems": list(model.sources)})
        events.progress("separate", 1.0)
        return {"run": project.run(run["id"]), "tracks": tracks, "cached": False}
    except BaseException as exc:
        project.finish_run(run["id"], status="failed", error=f"{type(exc).__name__}: {exc}")
        events.log(traceback.format_exc())
        raise

"""Machine-readable progress events.

The engine is driven by the macOS app as a subprocess. Every line the engine writes to
stdout is one JSON object (JSON Lines). Human-oriented logging goes to stderr only, so
the app can parse stdout without filtering.

Event shapes:
  {"event": "stage",    "stage": "...", "message": "..."}
  {"event": "progress", "stage": "...", "fraction": 0.0-1.0}
  {"event": "warning",  "message": "..."}
  {"event": "result",   "command": "...", "data": {...}}
  {"event": "error",    "message": "...", "kind": "..."}
"""
from __future__ import annotations

import json
import sys
import threading
import time
from typing import Any

_lock = threading.Lock()
_last_progress: dict[str, float] = {}


def emit(event: str, **fields: Any) -> None:
    payload = {"event": event, **fields}
    line = json.dumps(payload, default=str, separators=(",", ":"))
    with _lock:
        sys.stdout.write(line + "\n")
        sys.stdout.flush()


def stage(name: str, message: str = "") -> None:
    emit("stage", stage=name, message=message)


def progress(stage_name: str, fraction: float, *, min_interval: float = 0.1) -> None:
    """Emit progress, throttled so a fast loop cannot flood the pipe."""
    fraction = max(0.0, min(1.0, float(fraction)))
    now = time.monotonic()
    last = _last_progress.get(stage_name)
    if fraction < 1.0 and last is not None and now - last < min_interval:
        return
    _last_progress[stage_name] = now
    emit("progress", stage=stage_name, fraction=round(fraction, 4))


def warning(message: str) -> None:
    emit("warning", message=message)


def result(command: str, data: Any) -> None:
    emit("result", command=command, data=data)


def error(message: str, kind: str = "error") -> None:
    emit("error", message=message, kind=kind)


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)

"""Media probing and preparation via FFmpeg.

Channelz keeps the source file read-only and works on a decoded internal representation:
stereo, 44.1 kHz, 32-bit float WAV. Every generated track uses the same sample rate and
starts at frame 0 of the working audio, so alignment to the source is a frame count.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

WORKING_SAMPLE_RATE = 44_100
WORKING_CHANNELS = 2


class MediaError(RuntimeError):
    pass


def ffmpeg_bin(name: str = "ffmpeg") -> str:
    """Locate ffmpeg/ffprobe. CHANNELZ_FFMPEG_DIR wins (bundled builds), then PATH, then Homebrew."""
    override = os.environ.get("CHANNELZ_FFMPEG_DIR")
    candidates = []
    if override:
        candidates.append(Path(override) / name)
    found = shutil.which(name)
    if found:
        candidates.append(Path(found))
    candidates += [Path("/opt/homebrew/bin") / name, Path("/usr/local/bin") / name]
    for c in candidates:
        if c.is_file() and os.access(c, os.X_OK):
            return str(c)
    raise MediaError(f"{name} not found. Install FFmpeg (brew install ffmpeg) or set CHANNELZ_FFMPEG_DIR.")


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


@dataclass
class ProbeResult:
    path: str
    format_name: str
    duration_sec: float
    size_bytes: int
    has_video: bool
    has_audio: bool
    audio: dict | None
    video: dict | None

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "formatName": self.format_name,
            "durationSec": self.duration_sec,
            "sizeBytes": self.size_bytes,
            "hasVideo": self.has_video,
            "hasAudio": self.has_audio,
            "audio": self.audio,
            "video": self.video,
        }


def _rate(value: str | None) -> float | None:
    if not value or value in ("0/0", "N/A"):
        return None
    try:
        return float(Fraction(value))
    except (ValueError, ZeroDivisionError):
        return None


def probe(path: str | Path) -> ProbeResult:
    path = Path(path)
    if not path.is_file():
        raise MediaError(f"File not found: {path}")
    cmd = [ffmpeg_bin("ffprobe"), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise MediaError(f"ffprobe could not read {path.name}: {proc.stderr.strip()[:500]}")
    info = json.loads(proc.stdout or "{}")
    streams = info.get("streams", [])
    fmt = info.get("format", {})
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    v = next((s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")), None)
    audio = None
    if a:
        audio = {
            "codec": a.get("codec_name"),
            "sampleRate": int(a.get("sample_rate", 0) or 0),
            "channels": int(a.get("channels", 0) or 0),
            "channelLayout": a.get("channel_layout"),
            "durationSec": float(a["duration"]) if a.get("duration") else None,
            "startTimeSec": float(a["start_time"]) if a.get("start_time") else 0.0,
        }
    video = None
    if v:
        video = {
            "codec": v.get("codec_name"),
            "width": v.get("width"),
            "height": v.get("height"),
            "frameRate": _rate(v.get("avg_frame_rate")) or _rate(v.get("r_frame_rate")),
            "durationSec": float(v["duration"]) if v.get("duration") else None,
            "startTimeSec": float(v["start_time"]) if v.get("start_time") else 0.0,
        }
    duration = float(fmt.get("duration") or (audio or {}).get("durationSec") or 0.0)
    return ProbeResult(
        path=str(path.resolve()),
        format_name=fmt.get("format_name", ""),
        duration_sec=duration,
        size_bytes=int(fmt.get("size") or path.stat().st_size),
        has_video=video is not None,
        has_audio=audio is not None,
        audio=audio,
        video=video,
    )


def extract_working_audio(source: Path, dest: Path, *, sample_rate: int = WORKING_SAMPLE_RATE) -> None:
    """Decode the first audio stream to stereo float32 WAV at the working sample rate.

    `-ss`/`-t` are intentionally not used: the working file covers the whole source so that
    frame 0 of every track is the source's audio start.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".partial.wav")
    cmd = [
        ffmpeg_bin(), "-nostdin", "-v", "error", "-y", "-i", str(source),
        "-map", "0:a:0", "-vn", "-ac", str(WORKING_CHANNELS), "-ar", str(sample_rate),
        "-c:a", "pcm_f32le", "-f", "wav", str(tmp),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise MediaError(f"Audio extraction failed: {proc.stderr.strip()[:500]}")
    tmp.replace(dest)


def run_ffmpeg(args: list[str]) -> None:
    proc = subprocess.run([ffmpeg_bin(), "-nostdin", "-v", "error", "-y", *args], capture_output=True, text=True)
    if proc.returncode != 0:
        raise MediaError(f"ffmpeg failed: {proc.stderr.strip()[:500]}")

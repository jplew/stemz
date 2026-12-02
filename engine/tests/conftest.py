import subprocess
from pathlib import Path

import pytest

from channelz_engine import offline
from channelz_engine.media import ffmpeg_bin


def make_clip(path: Path, *, seconds: float = 3.0, sr: int = 32000, video: bool = True) -> Path:
    """Synthetic test media: a 440 Hz tone (music stand-in) plus clicks every 0.25 s (footstep
    stand-in), encoded as AAC at an odd sample rate, optionally with a small H.264 video stream."""
    path.parent.mkdir(parents=True, exist_ok=True)
    graph = (f"sine=frequency=440:sample_rate={sr}:duration={seconds},volume=0.3[a];"
             f"aevalsrc='if(lt(mod(t\\,0.25)\\,0.004)\\,0.6\\,0)':s={sr}:d={seconds}[c];"
             f"[a][c]amix=inputs=2:normalize=0,aformat=channel_layouts=stereo[out]")
    cmd = [ffmpeg_bin(), "-nostdin", "-v", "error", "-y"]
    if video:
        cmd += ["-f", "lavfi", "-i", f"testsrc=size=160x90:rate=24:duration={seconds}"]
    cmd += ["-filter_complex", graph, "-map", "[out]"]
    if video:
        cmd += ["-map", "0:v", "-c:v", "libx264", "-pix_fmt", "yuv420p"]
    cmd += ["-c:a", "aac", "-b:a", "128k", "-t", str(seconds), str(path)]
    subprocess.run(cmd, check=True, capture_output=True)
    return path


@pytest.fixture
def clip(tmp_path) -> Path:
    return make_clip(tmp_path / "media" / "clip.mp4")


@pytest.fixture(autouse=True)
def _release_offline():
    yield
    offline.release()

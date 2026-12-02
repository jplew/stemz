import numpy as np
import pytest
import soundfile as sf

from channelz_engine.derive import ambience_bed, loop_region, time_window, window_envelope
from channelz_engine.project import Project, ProjectError
from channelz_engine.verify import verify


def test_window_envelopes_are_complementary_power():
    total, t, fade = 10_000, 6_000, 800
    until = window_envelope(total, 0, t, fade)
    after = window_envelope(total, t, total, fade)
    assert np.allclose(until ** 2 + after ** 2, 1.0, atol=1e-5)
    assert until[0] == 1 and after[-1] == 1
    assert until[t + fade] == 0 and after[t - fade] == 0


def test_hard_window():
    env = window_envelope(100, 10, 20, 0)
    assert env[:10].sum() == 0 and env[10:20].min() == 1 and env[20:].sum() == 0


def test_loop_region_length_and_seams():
    sr = 1000
    region = np.ones((2 * sr, 2), dtype=np.float32)  # constant signal: an equal-power seam must not dip to 0
    bed = loop_region(region, 7 * sr, crossfade=200)
    assert bed.shape == (7 * sr, 2)
    assert bed.min() > 0.7 and bed.max() < 1.5


def test_bed_and_window_tracks_are_aligned_and_recorded(clip, tmp_path):
    p = Project.create(clip, tmp_path / "d.channelz")
    src = p.data["tracks"][0]
    bed = ambience_bed(p, src["id"], 0.5, 1.5, crossfade_sec=0.2)
    win = time_window(p, src["id"], None, 1.0, fade_sec=0.1)
    assert bed["category"] == "ambience" and bed["kind"] == "derived"
    assert win["name"].endswith("(start–1.00s)")
    assert verify(p)["ok"]
    runs = {r["model"]["name"]: r for r in p.data["runs"]}
    assert runs["ambience-bed"]["settings"]["startSec"] == 0.5
    assert runs["time-window"]["settings"]["sourceTrackId"] == src["id"]
    w, _ = sf.read(str(p.abs(win["path"])), always_2d=True)
    o, sr = sf.read(str(p.working_path), always_2d=True)
    assert np.allclose(w[: int(0.9 * sr)], o[: int(0.9 * sr)], atol=1e-6)  # untouched before the fade
    assert np.abs(w[int(1.1 * sr):]).max() == 0  # silent after it


def test_bed_rejects_bad_regions(clip, tmp_path):
    p = Project.create(clip, tmp_path / "e.channelz")
    tid = p.data["tracks"][0]["id"]
    with pytest.raises(ProjectError):
        ambience_bed(p, tid, 2.0, 1.0)
    with pytest.raises(ProjectError):
        ambience_bed(p, tid, 1.0, 1.2)

import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from channelz_engine import models, offline
from channelz_engine.export import active_tracks, export
from channelz_engine.media import probe, sha256_file
from channelz_engine.project import Project, ProjectError
from channelz_engine.verify import verify


def test_probe_reads_streams(clip):
    info = probe(clip)
    assert info.has_audio and info.has_video
    assert info.audio["sampleRate"] == 32000
    assert info.audio["channels"] == 2
    assert abs(info.duration_sec - 3.0) < 0.1
    assert info.video["frameRate"] == 24


def test_create_project_preserves_source_and_aligns(clip, tmp_path):
    before = sha256_file(clip)
    p = Project.create(clip, tmp_path / "clip.channelz")
    assert sha256_file(clip) == before, "source must never be modified"
    assert p.sample_rate == 44100
    assert abs(p.working_frames / p.sample_rate - 3.0) < 0.05
    assert p.data["source"]["sha256"] == before
    reloaded = Project.load(p.root)
    assert reloaded.data["id"] == p.data["id"]
    res = verify(reloaded)
    assert res["ok"], res


def test_create_refuses_overwrite(clip, tmp_path):
    Project.create(clip, tmp_path / "x.channelz")
    with pytest.raises(ProjectError):
        Project.create(clip, tmp_path / "x.channelz")


def _fake_stems(p: Project) -> list[dict]:
    """Write two synthetic aligned tracks so export logic can be tested without models."""
    run = p.begin_run("separate", {"name": "fake"}, {"shifts": 1})
    audio, sr = sf.read(str(p.working_path), dtype="float32", always_2d=True)
    tracks = []
    for stem, scale in (("a", 0.5), ("b", 0.25)):
        rel = f"{run['outputDir']}/{stem}.wav"
        sf.write(str(p.abs(rel)), audio * scale, sr, subtype="FLOAT")
        tracks.append(p.add_track(name=stem.upper(), path=rel, category="music", run_id=run["id"], stem=stem))
    p.finish_run(run["id"])
    return tracks


def test_mute_solo_semantics():
    ts = [{"id": "1", "muted": False, "solo": False}, {"id": "2", "muted": True, "solo": False},
          {"id": "3", "muted": False, "solo": True}]
    assert [t["id"] for t in active_tracks(ts)] == ["3"]
    ts[2]["solo"] = False
    assert [t["id"] for t in active_tracks(ts)] == ["1", "3"]


@pytest.mark.parametrize("fmt", ["wav", "flac", "aiff", "wav32f", "mp3"])
def test_export_stems_verified(clip, tmp_path, fmt):
    p = Project.create(clip, tmp_path / "c.channelz")
    tracks = _fake_stems(p)
    rec = export(p, track_ids=[t["id"] for t in tracks], mode="stems", fmt=fmt)
    assert rec["ok"], rec
    assert len(rec["files"]) == 2
    for f in rec["files"]:
        assert f["sampleRate"] == 44100 and f["channels"] == 2


def test_export_mix_sums_and_resamples(clip, tmp_path):
    p = Project.create(clip, tmp_path / "c.channelz")
    a, b = _fake_stems(p)
    rec = export(p, track_ids=[a["id"], b["id"]], mode="mix", fmt="wav32f")
    mix, _ = sf.read(rec["files"][0]["path"], always_2d=True)
    src, _ = sf.read(str(p.working_path), always_2d=True)
    assert np.allclose(mix, src * 0.75, atol=1e-5)
    rec48 = export(p, track_ids=[a["id"]], mode="mix", fmt="wav", sample_rate=48000)
    assert rec48["ok"] and rec48["files"][0]["sampleRate"] == 48000


def test_export_overrides_gain_and_mute(clip, tmp_path):
    p = Project.create(clip, tmp_path / "c.channelz")
    a, b = _fake_stems(p)
    ov = {a["id"]: {"gainDb": -6.0206, "muted": False}, b["id"]: {"muted": True}, "trk_source": {"muted": True}}
    rec = export(p, mode="mix", fmt="wav32f", overrides=ov)
    mix, _ = sf.read(rec["files"][0]["path"], always_2d=True)
    src, _ = sf.read(str(p.working_path), always_2d=True)
    assert np.allclose(mix, src * 0.25, atol=1e-4)
    assert p.track(b["id"])["muted"] is False, "overrides must not change the saved manifest"


def test_export_range_and_mux(clip, tmp_path):
    p = Project.create(clip, tmp_path / "c.channelz")
    a, _ = _fake_stems(p)
    rec = export(p, track_ids=[a["id"]], mode="mix", start_sec=1.0, end_sec=2.5, mux_video=True)
    assert rec["ok"], rec
    audio_file, video_file = rec["files"]
    assert abs(audio_file["durationSec"] - 1.5) < 1e-4
    assert video_file["kind"] == "video" and video_file["ok"]


def test_track_edits_persist(clip, tmp_path):
    p = Project.create(clip, tmp_path / "c.channelz")
    a, _ = _fake_stems(p)
    p.update_track(a["id"], name="Footsteps", category="effects", gainDb=-3.0)
    q = Project.load(p.root)
    t = q.track(a["id"])
    assert (t["name"], t["category"], t["gainDb"]) == ("Footsteps", "effects", -3.0)
    with pytest.raises(ProjectError):
        q.update_track(a["id"], path="elsewhere.wav")


def test_offline_guard_blocks_network():
    offline.enforce()
    with pytest.raises(OSError):
        socket.create_connection(("example.com", 80), timeout=1)
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    with pytest.raises(OSError):
        s.connect(("1.1.1.1", 443))
    s.close()
    assert os.environ["HF_HUB_OFFLINE"] == "1"


def test_cli_emits_jsonl(clip, tmp_path):
    env = os.environ | {"PYTHONPATH": str(Path(__file__).parents[1] / "src")}
    out = subprocess.run([sys.executable, "-m", "channelz_engine", "create", str(clip), "--project", str(tmp_path / "k.channelz")],
                         capture_output=True, text=True, env=env)
    assert out.returncode == 0, out.stderr
    lines = [json.loads(l) for l in out.stdout.splitlines()]
    assert lines[-1]["event"] == "result" and lines[-1]["command"] == "create"
    bad = subprocess.run([sys.executable, "-m", "channelz_engine", "info", str(tmp_path / "nope")],
                         capture_output=True, text=True, env=env)
    assert bad.returncode == 1 and json.loads(bad.stdout.splitlines()[-1])["event"] == "error"


requires_htdemucs = pytest.mark.skipif(
    not models.is_installed(models.get("htdemucs")), reason="htdemucs weights not installed (channelz-engine models fetch htdemucs)")


@pytest.mark.models
@requires_htdemucs
def test_separate_offline_aligned_and_cached(clip, tmp_path):
    from channelz_engine.separate import separate
    p = Project.create(clip, tmp_path / "s.channelz")
    offline.enforce()  # separation must work with the network blocked
    res = separate(p, "htdemucs", shifts=1)
    assert not res["cached"]
    assert {t["stem"] for t in res["tracks"]} == {"drums", "bass", "other", "vocals"}
    assert verify(p)["ok"]
    stems = [sf.read(str(p.abs(t["path"])), always_2d=True)[0] for t in res["tracks"]]
    src, _ = sf.read(str(p.working_path), always_2d=True)
    assert all(s.shape == src.shape for s in stems)
    again = separate(p, "htdemucs", shifts=1)
    assert again["cached"]
    # Same seed => identical output (reproducibility), even with random shifts.
    forced = separate(p, "htdemucs", shifts=1, force=True)
    a = sf.read(str(p.abs(res["tracks"][0]["path"])))[0]
    b = sf.read(str(p.abs(forced["tracks"][0]["path"])))[0]
    assert np.array_equal(a, b)

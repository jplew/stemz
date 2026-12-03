import json

import numpy as np
import pytest
import soundfile as sf

from stemz_engine import cli
from stemz_engine.analyze import analyze, spectrogram_png
from stemz_engine.derive import region_gain
from stemz_engine.project import Project, ProjectError
from stemz_engine.recipe import create_variant, load_recipe, set_variant, validate
from stemz_engine.verify import verify

SPLIT = {
    "name": "split at 1.5 s",
    "listen": [{"start": 1.0, "end": 2.0, "label": "seam"}],
    "steps": [
        {"id": "a", "op": "window", "track": "source", "end": 1.5, "fade": 0.1},
        {"id": "b", "op": "window", "track": "source", "start": 1.5, "fade": 0.1},
        {"id": "quiet", "op": "gain", "track": "b", "start": 2.0, "end": 2.5, "db": -12},
    ],
    "mix": [{"track": "a"}, {"track": "quiet", "gainDb": 0}],
}


@pytest.fixture
def project(clip, tmp_path):
    return Project.create(clip, tmp_path / "r.stemz")


def _audio(p, rel):
    data, _ = sf.read(str(p.abs(rel)), dtype="float32", always_2d=True)
    return data


@pytest.mark.parametrize("bad, msg", [
    ({"steps": [], "mix": []}, "non-empty 'mix'"),
    ({"steps": [{"id": "x", "op": "reverb", "track": "source"}], "mix": [{"track": "x"}]}, "unknown op"),
    ({"steps": [{"id": "x", "op": "window", "track": "nope"}], "mix": [{"track": "x"}]}, "earlier step"),
    ({"steps": [{"id": "x", "op": "window", "track": "source", "gain": 3}], "mix": [{"track": "x"}]}, "unknown parameters"),
    ({"steps": [{"id": "x", "op": "gain", "track": "source"}], "mix": [{"track": "x"}]}, "missing"),
    ({"steps": [{"id": "x", "op": "window", "track": "source"}], "mix": [{"track": "x.drums"}]}, "only separate"),
    ({"steps": [{"id": "s", "op": "separate"}], "mix": [{"track": "s"}]}, "name a stem"),
    ({"steps": [{"id": "x", "op": "window", "track": "source"}], "mix": [{"track": "x"}],
      "listen": [{"start": 2, "end": 1}]}, "listen"),
])
def test_validate_rejects_bad_recipes(bad, msg):
    with pytest.raises(ProjectError, match=msg):
        validate(bad)


def test_load_recipe_accepts_inline_json_and_files(tmp_path):
    f = tmp_path / "r.json"
    f.write_text(json.dumps(SPLIT))
    assert load_recipe(str(f)) == SPLIT
    assert load_recipe(json.dumps(SPLIT)) == SPLIT
    with pytest.raises(ProjectError, match="not found"):
        load_recipe(str(tmp_path / "missing.json"))


def test_variant_renders_aligned_review_mix_and_caches_steps(project):
    v = create_variant(project, SPLIT, deliverables=False)
    sr, total = project.sample_rate, project.working_frames
    mix = _audio(project, v["review"]["path"])
    src = _audio(project, "working/source.wav")
    assert mix.shape == (total, 2)
    # Away from the seam and the ducked region the candidate is the source, sample for sample.
    assert np.allclose(mix[: int(1.3 * sr)], src[: int(1.3 * sr)], atol=1e-6)
    assert np.allclose(mix[int(2.7 * sr):], src[int(2.7 * sr):], atol=1e-6)
    # Inside the -12 dB region it is quieter by that amount.
    inside = slice(int(2.1 * sr), int(2.4 * sr))
    ratio = np.sqrt(np.mean(mix[inside] ** 2) / np.mean(src[inside] ** 2))
    assert ratio == pytest.approx(10 ** (-12 / 20), rel=0.02)
    assert v["status"] == "candidate" and set(v["stepTracks"]) == {"a", "b", "quiet"}
    assert v["recipe"]["listen"][0]["label"] == "seam"
    assert verify(project)["ok"]

    runs_before = len(project.data["runs"])
    v2 = create_variant(project, SPLIT | {"name": "again"}, deliverables=False)
    assert len(project.data["runs"]) == runs_before, "identical steps must reuse cached derive runs"
    assert v2["stepTracks"] == v["stepTracks"]


def test_variant_deliverables_48k_wav_and_mp4(project):
    v = create_variant(project, SPLIT)
    kinds = {f["kind"]: f for f in v["files"]}
    assert set(kinds) == {"audio", "video"}
    assert all(f["ok"] for f in v["files"])
    assert sf.info(kinds["audio"]["path"]).samplerate == 48000


def test_one_pick_per_project(project):
    a = create_variant(project, SPLIT, deliverables=False)
    b = create_variant(project, SPLIT, deliverables=False)
    set_variant(project, a["id"], status="picked")
    set_variant(project, b["id"], status="picked", reviewer_note="this one")
    statuses = {v["id"]: v["status"] for v in project.data["variants"]}
    assert statuses == {a["id"]: "candidate", b["id"]: "picked"}
    assert project.data["variants"][1]["reviewerNote"] == "this one"
    with pytest.raises(ProjectError):
        set_variant(project, a["id"], status="maybe")


def test_region_gain_only_changes_the_region(project):
    sr = project.sample_rate
    t = region_gain(project, "trk_source", 1.0, 2.0, -6, fade_sec=0.02)
    out, src = _audio(project, t["path"]), _audio(project, "working/source.wav")
    assert np.allclose(out[: int(0.95 * sr)], src[: int(0.95 * sr)])
    mid = slice(int(1.1 * sr), int(1.9 * sr))
    assert np.allclose(out[mid], src[mid] * 10 ** (-6 / 20), atol=1e-6)
    assert region_gain(project, "trk_source", 1.0, 2.0, -6, fade_sec=0.02)["id"] == t["id"]  # cached


def test_analyze_finds_clicks_and_tone(project):
    res = analyze(project, ["trk_source"], regions="0-1.5,1.5-end", hop_sec=0.05)
    tr = res["tracks"][0]
    # The fixture has a click every 0.25 s and a steady 440 Hz tone.
    assert len(tr["onsets"]) >= 8
    assert tr["regions"][0]["tonalityMean"] > 0.5
    assert len(tr["timeline"]["rmsDb"]) == len(tr["timeline"]["tonality"])


def test_analyze_and_spectrogram_accept_variants(project, tmp_path):
    v = create_variant(project, SPLIT, deliverables=False)
    res = analyze(project, [v["id"]], timeline=False)
    assert res["tracks"][0]["kind"] == "variant" and "timeline" not in res["tracks"][0]
    png = spectrogram_png(project, ["trk_source", v["id"]], tmp_path / "s.png", start_sec=0.5, end_sec=2.5)
    assert open(png, "rb").read(8) == b"\x89PNG\r\n\x1a\n"


def test_describe_lists_agent_commands(capsys):
    assert cli.main(["describe"]) == 0
    last = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    cmds = last["data"]["commands"]
    for name in ("variant create", "variant set", "analyze", "spectrogram", "gain", "review"):
        assert name in cmds
    assert "gain" in last["data"]["recipe"]["ops"]

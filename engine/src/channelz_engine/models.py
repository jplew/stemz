"""Model inventory and storage.

Every model Channelz can run is listed here with its provenance and licence status, so the
app can show a model inventory and releases can document exactly what they ship.

Weights live in a Channelz-managed directory (not the user's global caches):
    $CHANNELZ_MODELS_DIR, default ~/Library/Application Support/Channelz/models
The only code path that touches the network is `fetch()`, invoked explicitly by the user.
"""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class StemSpec:
    stem: str
    label: str
    category: str  # music | dialogue | effects | ambience | mix | percussive
    hint: str = ""


@dataclass(frozen=True)
class ModelSpec:
    name: str
    family: str
    task: str
    hf_repo: str
    hf_revision: str
    stems: tuple[StemSpec, ...]
    code_license: str
    weights_license: str
    licence_status: str  # verified | unverified | restricted
    approx_size_mb: int
    notes: str = ""
    aliases: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["stems"] = [asdict(s) for s in self.stems]
        return d


# Findings from Phase 0 on GLY clips: for cinematic/AI-generated mixes, Demucs puts footsteps and
# impacts into "drums" and puts music *and* ambience/wind into "other". The labels reflect that.
_DEMUCS4 = (
    StemSpec("drums", "Percussive (drums, footsteps, impacts)", "percussive",
             "In film audio this stem often holds footsteps and impacts rather than musical drums."),
    StemSpec("bass", "Bass", "music", "Low musical content; orchestral pulses often land here."),
    StemSpec("other", "Other (music + ambience)", "music",
             "Melodic music, strings and pads; also wind and room ambience in film audio."),
    StemSpec("vocals", "Vocals / dialogue", "dialogue", "Singing or speech."),
)

_DEMUCS6 = _DEMUCS4 + (
    StemSpec("guitar", "Guitar", "music"),
    StemSpec("piano", "Piano / keys", "music", "Sometimes captures brass or string stabs."),
)

REGISTRY: dict[str, ModelSpec] = {
    m.name: m
    for m in [
        ModelSpec(
            name="htdemucs", family="demucs", task="music-separation",
            hf_repo="adefossez/HTDemucs", hf_revision="cbc8a9b1a87023b7fd74e7b3412e6321c0eab003",
            stems=_DEMUCS4, code_license="MIT", weights_license="Not stated on the HF repo (code repo is MIT)",
            licence_status="unverified", approx_size_mb=160,
            notes="Default. Best Phase 0 result on GLY clips: clean footstep isolation, music removed.",
        ),
        ModelSpec(
            name="htdemucs_ft", family="demucs", task="music-separation",
            hf_repo="adefossez/HTDemucs-ft", hf_revision="d74ac89c3a1e874fc78f152555cf4d8533f06cd4",
            stems=_DEMUCS4, code_license="MIT", weights_license="Not stated on the HF repo (code repo is MIT)",
            licence_status="unverified", approx_size_mb=641,
            notes="Fine-tuned bag of 4 models; ~4x slower. Slightly cleaner between hits, thinner low end.",
        ),
        ModelSpec(
            name="htdemucs_6s", family="demucs", task="music-separation",
            hf_repo="adefossez/HTDemucs-6s", hf_revision="3c5ee475be622df764938de97e4281a7b07ffa58",
            stems=_DEMUCS6, code_license="MIT", weights_license="Not stated on the HF repo (code repo is MIT)",
            licence_status="unverified", approx_size_mb=160,
            notes="Adds guitar and piano stems; piano caught part of a horn/string stab in testing.",
        ),
    ]
}

DEFAULT_MODEL = "htdemucs"


def models_dir() -> Path:
    env = os.environ.get("CHANNELZ_MODELS_DIR")
    base = Path(env) if env else Path.home() / "Library" / "Application Support" / "Channelz" / "models"
    return base


def hf_cache_dir() -> Path:
    return models_dir() / "huggingface"


def get(name: str) -> ModelSpec:
    try:
        return REGISTRY[name]
    except KeyError:
        raise KeyError(f"Unknown model '{name}'. Available: {', '.join(REGISTRY)}") from None


def _snapshot_dir(spec: ModelSpec) -> Path | None:
    repo_dir = hf_cache_dir() / ("models--" + spec.hf_repo.replace("/", "--"))
    snaps = repo_dir / "snapshots"
    if not snaps.is_dir():
        return None
    ref_file = repo_dir / "refs" / spec.hf_revision
    if ref_file.is_file():
        candidate = snaps / ref_file.read_text().strip()
        return candidate if candidate.is_dir() else None
    candidate = snaps / spec.hf_revision
    if candidate.is_dir():
        return candidate
    return None


def is_installed(spec: ModelSpec) -> bool:
    snap = _snapshot_dir(spec)
    return bool(snap and any(snap.glob("*.safetensors")) and any(snap.glob("*.yaml")))


def inventory() -> list[dict]:
    out = []
    for spec in REGISTRY.values():
        d = spec.to_dict()
        d["installed"] = is_installed(spec)
        d["default"] = spec.name == DEFAULT_MODEL
        out.append(d)
    return out


def fetch(name: str) -> Path:
    """Download a model's weights. This is the ONLY network operation in the engine."""
    from huggingface_hub import snapshot_download  # imported lazily: optional dependency

    spec = get(name)
    hf_cache_dir().mkdir(parents=True, exist_ok=True)
    path = snapshot_download(repo_id=spec.hf_repo, revision=spec.hf_revision, cache_dir=str(hf_cache_dir()),
                             allow_patterns=["*.yaml", "*.safetensors", "*.json", "README.md"])
    return Path(path)


def snapshot_path(name: str) -> Path:
    spec = get(name)
    snap = _snapshot_dir(spec)
    if not snap or not is_installed(spec):
        raise FileNotFoundError(
            f"Model '{name}' is not installed. Run `channelz-engine models fetch {name}` (requires network once).")
    return snap

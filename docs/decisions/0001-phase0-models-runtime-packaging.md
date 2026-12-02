# ADR 0001: Phase 0 decisions (models, runtime and packaging)

- **Status:** accepted for the MVP. Revisit at Phase 3, when dialogue and event models arrive.
- **Date:** 2026-12-02
- **Context:** *Channelz Implementation Plan*, §06 "Decisions to make before implementation", and the Phase 0 spike on GLY clips
  (`docs/phase0-findings.md`).

## Decisions

| Decision | Choice | Why |
|---|---|---|
| Hardware target | Apple Silicon only (arm64); the engine lock is restricted to `darwin/arm64`. Minimum macOS 14 for the app. | Matches the plan. Pinned torch has no Intel-Mac wheels anyway. |
| UI | SwiftUI app built with Swift Package Manager (`app/`), wrapped into a `.app` bundle by `scripts/build_app.sh`. | Builds from the command line and CI without an Xcode project; it is easy to move to an Xcode project later for signing and notarization. |
| Engine boundary | Python engine (`engine/`, `channelz-engine` CLI) runs as a **subprocess** and streams JSON Lines events on stdout. | The plan says to "isolate Python behind a stable local interface". The app never imports Python, and the model backends can change without touching the UI. |
| First model | **HTDemucs** (`htdemucs`) by default; `htdemucs_ft` and `htdemucs_6s` are available. | Best Phase 0 result on GLY clips; about 0.5× real time on CPU. |
| Compute device | CPU. `--device auto` resolves to CPU. | HTDemucs fails on MPS under torch 2.5.1 ("Output channels > 65536"), and `PYTORCH_ENABLE_MPS_FALLBACK` doesn't cover it. Re-test with newer torch or Core ML/MLX in Phase 4. |
| Offline guarantee | Strict. Every command except `models fetch` runs `offline.enforce()`, which blocks sockets in-process and sets `HF_HUB_OFFLINE`. A test proves separation works with the network blocked. | Makes the privacy promise testable (plan §05). |
| Model distribution | Weights live in `~/Library/Application Support/Channelz/models` (override with `CHANNELZ_MODELS_DIR`), pinned to exact HuggingFace revisions in `models.py`. They are fetched explicitly once. Bundling them into the app is deferred until the licence is confirmed. | The plan's default is to bundle approved weights. The licence is unverified (below), so the MVP downloads on request and the decision to bundle is open. |
| Reproducibility | Each run records model, revision, bag signatures, torch version, settings and seed. Random shifts are seeded, and identical settings reuse the cached run. | Plan §02 "Reproducible" and "Resumable". Verified: the engine output is bit-identical to the reference Demucs CLI with `shifts=0`. |
| Timebase | Working audio is stereo float32 44.1 kHz decoded from the source's first audio stream. Every track starts at frame 0 with the same frame count, and `verify` checks this. | Alignment becomes a frame-count check. Export can resample to 48 kHz for video post. |
| Project storage | A project folder (`<name>.channelz/`) with a `project.json` manifest that is written atomically. **SQLite is deferred.** | One JSON manifest per clip is enough for the MVP and is easy to inspect, which the plan asks for. Move to SQLite when projects hold many clips or events (Phase 3). |
| Release model | Developer-signed and notarized direct download (Phase 4). | Matches the plan. The Python runtime must be bundled and signed, so it's a Phase 4 task. |

## Licence status (must resolve before bundling or a public release)

| Component | Licence | Status |
|---|---|---|
| Demucs code (`adefossez/demucs`) | MIT | verified |
| HTDemucs weights (`adefossez/HTDemucs*` on HuggingFace) | **No licence tag on the HF repos** | **unverified.** Contact the author or read the original Meta release terms before bundling. |
| PyTorch | BSD-3 | verified (upstream) |
| FFmpeg | LGPL/GPL depending on build | Homebrew build in development. A release needs our own LGPL build. |

## Consequences

- The app needs the engine plus its Python environment at runtime. The MVP looks for `CHANNELZ_ENGINE` (a path to the CLI) or the repo's
  `engine/.venv`. Phase 4 bundles a relocatable Python, for example via `uv python install` into the app's Resources.
- Phase 0 results show HTDemucs puts **ambience into the same stem as music**. Recovering ambience under music needs a dialogue/music/effects
  model (DnR v3 / Banquet) or prompted separation (SAM Audio). These are the first candidates for model adapter #2.

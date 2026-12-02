# Channelz

A local-first macOS workstation that splits the audio of a video into editable, synchronised layers (music, percussive/effects,
dialogue), so you can audition them, fix them and export them. Nothing leaves your Mac.

It was built for post-production on AI-generated film clips (GLY / Athabasca), where generated clips arrive with music baked into
their audio.

## Status

The Phase 0 spike is done and the Phase 1 MVP works end to end:

- **Import:** any video or audio file. The original is hashed and never modified.
- **Separate:** HTDemucs runs locally on CPU at about 0.5× real time, with progress, cancel and cached re-runs.
- **Review:**
  - video preview kept in sync with sample-aligned multitrack playback;
  - waveforms;
  - mute, solo and gain per layer;
  - rename and recategorise layers;
  - an inspector showing the source, processing history and model inventory with licence status.
- **Fix up (non-destructive derived layers):**
  - **Keep only a time range**, with equal-power fades. For example: the original until the music starts, the footsteps from there on.
  - **Ambience bed:** loop a clean region across the whole clip with crossfades, to replace ambience lost under music.
- **Export:** a mix of what you hear, or each layer as its own file. WAV, AIFF, FLAC or MP3 at 44.1 or 48 kHz, optionally re-muxed onto
  the source video. Every file is reopened and verified.
- **Offline:** processing commands block the network in-process. Model download is a separate, explicit step.

## Layout

| Path | What |
|---|---|
| `engine/` | Python engine (`channelz-engine` CLI, JSON Lines events). See `engine/README.md`. |
| `app/` | SwiftUI app (SwiftPM). `ChannelzCore` is the tested logic; `Channelz` is the UI. |
| `scripts/build_app.sh` | Builds `build/Channelz.app`. |
| `docs/` | `phase0-findings.md` and the decision records in `decisions/` |
| `experiments/` | Phase 0 scripts. Media and outputs are gitignored. |
| `research/` | Sound-post strategy report for GLY |

## Build and run

```sh
cd engine && uv sync --extra demucs && uv run channelz-engine models fetch htdemucs && cd ..
scripts/build_app.sh && open build/Channelz.app
# or: build/Channelz.app/Contents/MacOS/Channelz --open path/to/clip.mp4
```

Tests: `cd engine && uv run pytest -q` (21 tests) and `cd app && swift test` (11 tests).

Requirements: Apple Silicon, macOS 14 or later, Xcode 16 or later, `uv`, and FFmpeg (`brew install ffmpeg`).

## Next

1. Prompted separation (Meta SAM Audio) as the second model adapter. BandIt Plus (DnR) was tested and failed on GLY clips; see
   `docs/phase0-findings.md`.
2. Phase 2: drawing regions on the waveform (instead of typing times), clip trimming and multi-clip sequences.
3. Phase 4: bundled Python runtime, signing and notarization, and resolving the weights licence (see ADR 0001).

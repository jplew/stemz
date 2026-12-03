# Stemz

A local-first macOS tool that cleans up the audio of a video clip: it removes baked-in music, isolates footsteps and effects, and
fills ambience. Nothing leaves your Mac.

**Agent-first.** You tell your agent what you want ("remove the music at the end of clip 1, give me a few options"). The agent drives
the `stemz` CLI:

- separates the clip;
- "listens" numerically (loudness, tonality, onsets, spectrograms);
- renders several **candidates** from recipes.

The app is the **review surface**: watch the video, switch instantly between the original and each candidate (loudness-matched, with
one-click loops on the moments the agent flagged), then pick, reject or leave a note. The agent reads your pick back. Hand-editing
of layers is still there, in the Layers tab.

It was built for post-production on AI-generated film clips (GLY / Athabasca), where generated clips arrive with music baked into
their audio.

## For agents

Read [`skills/stemz/SKILL.md`](skills/stemz/SKILL.md). It covers the loop, the recipe format, the analysis cues and the patterns that
worked on GLY clips. `stemz describe` returns the machine-readable command catalog. Example recipes for GLY clip 1 are in
`examples/gly-clip1/`.

```sh
stemz create clip.mp4 --project "~/Documents/Stemz Projects/clip.stemz"
stemz analyze clip.stemz --regions 0-8,8-end --no-timeline        # where is the music? where are the footsteps?
stemz variant create clip.stemz --recipe examples/gly-clip1/2-duck.json
stemz review clip.stemz                                           # opens the app; new candidates appear live
stemz variant list clip.stemz                                     # status: picked / rejected / candidate, plus reviewer notes
```

## Status

The Phase 0 spike is done, and the Phase 1 MVP and the agent-first review loop work end to end:

- **Agent loop:**
  - recipes and variants with cached steps;
  - `analyze` (RMS, tonality and onset timelines, plus region summaries);
  - `spectrogram` PNGs;
  - `describe`;
  - `review`;
  - each variant renders a review mix, a 48 kHz WAV and an MP4.
- **Review tab:**
  - the original audio plus every candidate, all playing in sync, with instant switching (⌘0–⌘9, ⌘↑/⌘↓);
  - loudness matching;
  - listen-range loops;
  - pick, reject and reviewer notes, written back through the engine;
  - live reload when an agent changes the project.

- **Import:** any video or audio file. The original is hashed and never modified.
- **Separate:** HTDemucs runs locally on CPU at about 0.5× real time, with progress, cancel and cached re-runs.
- **Layers tab (manual):**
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
| `engine/` | Python engine (`stemz` CLI, JSON Lines events). See `engine/README.md`. |
| `app/` | SwiftUI app (SwiftPM). `StemzCore` is the tested logic; `Stemz` is the UI. |
| `scripts/build_app.sh` | Builds `build/Stemz.app`. |
| `skills/stemz/SKILL.md` | How an agent drives Stemz |
| `examples/` | Example recipes (GLY clip 1 candidates) |
| `docs/` | `phase0-findings.md` and the decision records in `decisions/` |
| `experiments/` | Phase 0 scripts. Media and outputs are gitignored. |
| `research/` | Sound-post strategy report for GLY |

## Build and run

```sh
cd engine && uv sync --extra demucs && uv run stemz models fetch htdemucs && cd ..
scripts/build_app.sh && open build/Stemz.app
# or: build/Stemz.app/Contents/MacOS/Stemz --open path/to/clip.mp4
```

Tests: `cd engine && uv run pytest -q` (37 tests) and `cd app && swift test` (12 tests).

Requirements: Apple Silicon, macOS 14 or later, Xcode 16 or later, `uv`, and FFmpeg (`brew install ffmpeg`).

## Next

1. An optional MCP server (`stemz mcp`) that wraps the same commands, for agents that prefer tools over a shell.
2. Prompted separation (Meta SAM Audio) as the second model adapter. BandIt Plus (DnR) was tested and failed on GLY clips; see
   `docs/phase0-findings.md`.
3. Phase 2: drawing regions on the waveform (instead of typing times), clip trimming and multi-clip sequences.
4. Phase 4: bundled Python runtime, signing and notarization, and resolving the weights licence (see ADR 0001).

# stemz

The local processing engine behind Stemz. The macOS app drives it as a subprocess. Every command writes JSON Lines events to stdout and
ends with a `result` or an `error` event.

```sh
uv sync --extra demucs                                  # Apple Silicon, Python 3.11
uv run stemz models fetch htdemucs            # the only network step (once)
uv run stemz create clip.mp4 --project clip.stemz
uv run stemz separate clip.stemz --model htdemucs --shifts 2
uv run stemz track clip.stemz <trackId> --name Footsteps --category effects
uv run stemz export clip.stemz --tracks <id> --mode mix --format wav --sample-rate 48000 --mux-video
uv run stemz verify clip.stemz

# Agent loop (see ../skills/stemz/SKILL.md)
uv run stemz describe                                   # machine-readable catalog: commands, recipe ops, workflow
uv run stemz analyze clip.stemz --regions 0-8,8-end     # loudness / tonality / onsets per track or variant
uv run stemz spectrogram clip.stemz --tracks <ids> --start 6 --end 12
uv run stemz variant create clip.stemz --recipe recipe.json
uv run stemz variant list clip.stemz
uv run stemz variant set clip.stemz <variantId> --status picked --reviewer-note "…"
uv run stemz review clip.stemz                          # open in Stemz.app
uv run pytest -q
```

- **Recipes and variants:** a recipe is JSON made of steps (`separate`, `window`, `bed`, `gain`) plus a mix. Rendering one creates a
  variant under `variants/<id>/`, containing `review.wav` (aligned float32), `recipe.json` and a 48 kHz WAV plus an MP4. Steps are
  cached by their parameters.

- **Offline:** every command except `models fetch` blocks network sockets in-process.
- **Non-destructive:** the source is referenced by path and SHA-256 and is never written. Stems go to `runs/<id>/`, and exports go to
  `exports/<id>/`.
- **Aligned:** every track is float32 44.1 kHz and has exactly the working audio's frame count. `verify` checks this.
- **Reproducible:** runs record model revision, settings and seed, and identical settings reuse the cached run.

See `../docs/decisions/0001-phase0-models-runtime-packaging.md` for the decisions behind these.

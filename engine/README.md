# channelz-engine

The local processing engine behind Channelz. The macOS app drives it as a subprocess. Every command writes JSON Lines events to stdout and
ends with a `result` or an `error` event.

```sh
uv sync --extra demucs                                  # Apple Silicon, Python 3.11
uv run channelz-engine models fetch htdemucs            # the only network step (once)
uv run channelz-engine create clip.mp4 --project clip.channelz
uv run channelz-engine separate clip.channelz --model htdemucs --shifts 2
uv run channelz-engine track clip.channelz <trackId> --name Footsteps --category effects
uv run channelz-engine export clip.channelz --tracks <id> --mode mix --format wav --sample-rate 48000 --mux-video
uv run channelz-engine verify clip.channelz
uv run pytest -q
```

- **Offline:** every command except `models fetch` blocks network sockets in-process.
- **Non-destructive:** the source is referenced by path and SHA-256 and is never written. Stems go to `runs/<id>/`, and exports go to
  `exports/<id>/`.
- **Aligned:** every track is float32 44.1 kHz and has exactly the working audio's frame count. `verify` checks this.
- **Reproducible:** runs record model revision, settings and seed, and identical settings reuse the cached run.

See `../docs/decisions/0001-phase0-models-runtime-packaging.md` for the decisions behind these.

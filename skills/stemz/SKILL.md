---
name: stemz
description: Clean up and re-mix the audio of a video clip with the local Stemz engine (remove baked-in music, isolate footsteps/effects, fill ambience), render several candidates, and hand them to the human for review in the Stemz app. Use when asked to fix, separate, de-music, or "give me options" for a clip's sound.
---

# Stemz for agents

Stemz is agent-first. **You** do the listening, the experimenting and the parameter tuning. The human watches each
candidate against the video in the Stemz app and picks one. Don't ask the human to operate controls. Bring them choices.

Engine: `~/Sites/channelz/engine/.venv/bin/stemz` (or `uv run stemz` in `engine/`). Every command prints JSON Lines and ends
with exactly one `{"event":"result",...}` or `{"event":"error",...}` line, so parse the **last line**. Processing runs offline.
`stemz describe` returns the full command catalog, the recipe operations and their defaults.

## Loop

1. **Project:** `stemz create <clip.mp4> --project "~/Documents/Stemz Projects/<name>.stemz"`. Reuse the project if it already exists.
2. **Separate:** add `{"id":"sep","op":"separate","model":"htdemucs"}` as the first step of your recipes. The first run takes about
   0.5× real time on CPU; later runs are cached. Stems are `sep.drums`, `sep.bass`, `sep.other` and `sep.vocals`. On GLY clips:
   - footsteps, impacts and foley land in **drums**;
   - music and ambience land together in **other**;
   - dialogue lands in **vocals**.
3. **Listen numerically:** `stemz analyze <proj> --tracks <ids> --regions 0-8,8-end [--hop 0.05] [--no-timeline]`
   - `rmsDb` is loudness.
   - `tonality` runs 0–1. Above about 0.15 means sustained pitched sound (horns, strings, pads), i.e. **music**. Wind, noise and
     footsteps sit near 0. Low, droning or percussive music (orchestral pulses, booms) can score 0, so also watch for sudden level
     jumps.
   - `onsets` are transient hits, i.e. footsteps.
   - The original mix getting tonal or much louder marks where music starts.
   - Tonal energy, or level without onsets, in a footsteps/drums stem means **music leak**.
4. **Look:** `stemz spectrogram <proj> --tracks <ids> --start 6 --end 12` writes a PNG; read it if you can view images. Horn and
   string leak appear as horizontal lines between 300 Hz and 3 kHz; footsteps appear as vertical broadband streaks.
5. **Propose 2–5 candidates that differ meaningfully** by rendering recipes. Typical variations:
   - the cut time;
   - the crossfade length;
   - ducking a leak;
   - dropping a layer;
   - bed level;
   - separation `shifts` (2 is slightly cleaner and twice as slow).

   ```sh
   stemz variant create <proj> --recipe recipe.json     # or inline JSON, or '-' for stdin
   ```

   Each candidate gets a review mix plus deliverables: a 48 kHz WAV and, for video sources, an MP4. Every step is cached, so
   variations are cheap.
6. **Verify your own work** before handing over. `analyze` the variant ids (they work wherever track ids do) over the regions you
   changed. The leak region should drop in level and tonality, and footstep onsets you meant to keep should still be there.
7. **Hand over:** `stemz review <proj>` opens the app on the project. If the app is already open, new candidates appear in it
   automatically. Tell the human in one or two lines what each candidate is and what to listen for.
8. **Read the decision:** `stemz variant list <proj>` shows `status` (`picked`, `rejected` or `candidate`) and `reviewerNote`.
   - If the human asks for tweaks, copy the picked recipe (`variant show`), change it, and render it as a new candidate.
   - If the human picked a candidate, the deliverables are in its `files`.

## Recipe

```json
{
  "name": "Duck the horn leak (−18 dB)",
  "note": "What changed and what to listen for — shown on the review card.",
  "listen": [{"start": 7.8, "end": 9.8, "label": "leak removed?"}],
  "steps": [
    {"id": "sep",   "op": "separate", "model": "htdemucs"},
    {"id": "pre",   "op": "window", "track": "source", "end": 8.35},
    {"id": "steps", "op": "window", "track": "sep.drums", "start": 8.35},
    {"id": "duck",  "op": "gain",   "track": "steps", "start": 8.4, "end": 9.45, "db": -18},
    {"id": "bed",   "op": "bed",    "track": "sep.other", "start": 4.3, "end": 8.3},
    {"id": "bed2",  "op": "window", "track": "bed", "start": 8.35}
  ],
  "mix": [{"track": "pre"}, {"track": "duck"}, {"track": "bed2", "gainDb": -1}]
}
```

| op | params (defaults) | use |
|---|---|---|
| `separate` | `model` (htdemucs), `shifts` (1), `overlap` (0.25), `seed` (0) | stems |
| `window` | `track`, `start`, `end`, `fade` (0.25) | Play a track only inside a time range. Two windows that meet at the same time with the same fade crossfade at constant power. |
| `bed` | `track`, `start`, `end`, `crossfade` (0.5) | Loop a clean region (wind, room tone) across the clip. |
| `gain` | `track`, `start`, `end`, `db`, `fade` (0.05) | Duck a leak or lift a moment. |

References are `source`, `<stepId>`, `<stepId>.<stem>`, or a literal `trk_…` id. `listen` ranges become one-click loops in the
app, so always include the moment that matters.

## Patterns that worked on GLY clips

- **Music arrives late (clip 1):**
  - original until the music onset;
  - then the drums stem (footsteps);
  - plus a bed looped from a music-free stretch of `other`.
  - Duck any leak left in the drums stem after the onset.
- **Music stab over footsteps (clip 2):** the drums stem alone is usually the pick.
- **Don't use BandIt Plus (DnR) here.** It routes effects to music. See `docs/phase0-findings.md`.

## Manual commands

The same operations are available as one-off commands: `window`, `bed`, `gain`, `track`, `export`. The app's **Layers** tab
exposes them for people who want to hand-edit.

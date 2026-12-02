# Phase 0 findings: separating GLY clips (2026-12-02)

The question was whether off-the-shelf separation can remove generated music from Seedance clips while keeping the footsteps and
effects.

## Test material

| Clip | Length | Audio | Content |
|---|---|---|---|
| `video_1795691930993_1795691931006.mp4` | 12.0 s | AAC 32 kHz stereo | Wind/ambience throughout, footsteps from about 2.4 s, strings from about 8.5 s, drum and orchestral pulse from about 9.4 s |
| `video_1794623608075_1794623608087.mp4` | 4.1 s | AAC 32 kHz stereo | Horn/string stab from 0 to about 2.4 s, footsteps every 0.2–0.4 s, wind |

## Method

- Decode to 44.1 kHz float WAV.
- Run `htdemucs`, `htdemucs_ft` and `htdemucs_6s` (CPU, shifts 2).
- Measure stem energy in music windows and footstep-only windows.
- Inspect labelled spectrograms (`experiments/scripts/`).
- Nobody listened to the results; the assessment is from measurements and spectrograms only.

## Results

| Stem | Energy, music windows | What landed there |
|---|---|---|
| **drums** | −76 dB (clip 1, 9.5–12 s) | **Footsteps and impacts.** Clip 2 shows nine clean steps and no stab. In clip 1, `htdemucs_ft` leaked part of the first orchestral hit (about 9.5 s). |
| **other** | −33 dB | Music (strings, horn stab, orchestral pulse) **and** wind/ambience together |
| **bass** | — | Small amounts of the orchestral pulse |
| **piano** (`htdemucs_6s` only) | — | Part of the horn/string stab in clip 2 |

| Model | CPU time, 12 s clip | Notes |
|---|---|---|
| `htdemucs` | about 6.5 s | Best overall |
| `htdemucs_ft` | about 23 s | Cleaner between steps, thinner low end, leaks the first drum hit |

## Conclusions

1. **Music removal works for effects-only clips.** Use the `drums` stem as the effects/footsteps track and drop the others.
2. **Ambience under music is lost** with music-trained models. The workaround in `experiments/scripts/hybrid_clip1.py`:
   - keep the original until the music starts;
   - crossfade to the footsteps stem;
   - loop the `other` stem from a music-free stretch as an ambience bed.

   This is a good candidate for an app feature ("extend ambience from a clean region").
3. Stem names are misleading for film audio. The engine relabels them, for example "Percussive (drums, footsteps, impacts)" and
   "Other (music + ambience)", and users can rename them.
4. Next model to evaluate: a dialogue/music/effects (DnR) model, to keep ambience and dialogue apart from music.

Audition files are in `experiments/out/audition/`, which is local only and gitignored.

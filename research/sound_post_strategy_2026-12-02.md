# Sound post for AI-generated shorts: landscape and workflow for "GLY" (as of 2 Dec 2026)

Research compiled by a Claude research agent on 2026-12-02. "Verified" means confirmed on the vendor's own page or repo; "reported" means third-party sources only. X, Reddit and YouTube were barely indexed during the search, so the practitioner section relies mostly on blogs and named write-ups.

## TL;DR

1. **Use the generated clip audio only as a scratch track.** The audio baked into Seedance clips is one mixed file with no stems. Guides say not to expect separate dialogue or effects stems ([Seedance audio guide](https://github.com/Emily2040/seedance-2.0/blob/main/references/audio-guide.md), [CrePal](https://crepal.ai/blog/aivideo/blog-seedance-2-0-lip-sync-voiceover-fix/)). One creator also reports that a newer Seedance version kept adding music even with "no music" set ([X/@Framer_X](https://x.com/Framer_X/status/2111748872871584007)).
2. **Rebuild sound one sequence at a time, not one clip at a time.** Lay one ambience bed per location that runs across every cut. Generate foley against the cut sequence. Record or generate dialogue with locked character voices. Add music last.
3. **Salvage with separation (Channelz) only in specific cases:** a dialogue line whose lip-sync you need to keep, or a lucky hit or texture you can't easily recreate. For everything else, regenerating is faster and stays consistent across the film.
4. **Check licences before you lock the music.** ElevenLabs Music self-serve plans exclude film. Most open video-to-audio model weights are non-commercial.

## 1. Voice and dialogue

| Tool | Character consistency | Emotion control | Actor-performs, AI-voice-replaces | Licensing / pricing notes |
|---|---|---|---|---|
| **ElevenLabs** | Instant Voice Clone from the Starter plan; Professional Voice Clone from the Creator plan (about $22/mo). PVC is only for your own, verified voice (reported: [bigvu](https://bigvu.tv/blog/elevenlabs-pricing-2026-plans-credits-commercial-rights-api-costs/), [eesel](https://eesel.ai/blog/elevenlabs-pricing)). | **Eleven v4** launched 28 Sep 2026 as their "most emotive" model. Clones made before v4 need retraining ([TechCrunch](https://techcrunch.com/2026/09/28/elevenlabs-new-v4-speech-model-supports-more-expression-control-and-90-languages/), [Unite.AI](https://www.unite.ai/?p=474906)). v3 audio tags like [whispers] and [sighs], plus a multi-speaker dialogue mode ([docs](https://elevenlabs.io/docs/help-center/product/core-capabilities/text-to-speech/how-do-audio-tags-work-with-eleven-v3-alpha)). | **Voice Changer** (formerly Speech-to-Speech) keeps the source performance's tone, delivery and cadence. Max 300 s input on every plan ([docs](https://elevenlabs.io/docs/overview/capabilities/voice-changer)). The models are still STS v2, with no v3 or v4 STS found (reported). | Free plan has no commercial rights; Starter and above do (reported). Prices conflict across third-party sources; check [elevenlabs.io/pricing](https://elevenlabs.io/pricing). |
| **Fish Audio S2 / S2-Pro** | Zero-shot clone from a 10–30 s reference ([HF](https://huggingface.co/fishaudio/s2-pro)) | Free-form inline tags, e.g. [whisper in small voice]; the vendor claims over 15k tags ([MarkTechPost, Mar 2026](https://www.marktechpost.com/2026/03/10/fish-audio-releases-fish-audio-s2-a-new-generation-of-expressive-text-to-speech-tts-with-absurdly-controllable-emotion/)) | No STS | Open weights, but commercial use needs a separate licence from Fish Audio ([LICENSE](https://huggingface.co/fishaudio/s2-pro/blob/main/LICENSE.md)). The hosted app's free tier is non-commercial (reported: [usecarly](https://www.usecarly.com/blog/fish-audio/)). |
| **Cartesia Sonic 3.x** | Instant clones | Emotion, speed and volume via parameters or SSML-like tags. Cartesia calls emotion control "experimental" and "guidance". Sonic 3.6 is now the recommended model ([docs](https://docs.cartesia.ai/build-with-cartesia/sonic-3), [blog](https://cartesia.ai/blog/sonic-3.6/)). | **Voice Changer** keeps the original delivery and emotion ([blog](https://www.cartesia.ai/blog/voice-changer)) | Built for real-time agents. Less creator tooling for film than ElevenLabs. |
| **Hume Octave** | Voice design from a text description | Acting instructions | — | **Avoid.** Hume's docs say the TTS and EVI APIs shut down on **13 Nov 2026** and account data is deleted ([Hume docs](https://dev.hume.ai/docs/empathic-voice-interface-evi/overview), [Stork summary](https://www.stork.ai/blog/hume-ai-alternatives-2026)). |
| **Chatterbox / Turbo / Multilingual** (open, from Resemble) | Zero-shot clone | An "exaggeration" control; Turbo adds tags like [laugh] and [cough] | — | MIT licence. Every output carries a PerTh watermark. Resemble no longer sells it as a paid product ([Resemble](https://www.resemble.ai/learn/models/chatterbox)). |
| **IndexTTS2** (open, from bilibili) | Zero-shot; speaker identity and emotion are controlled separately | Emotion from text or a reference clip. **Explicit duration control**, useful for fitting a line to an existing mouth flap ([arXiv](https://arxiv.org/abs/2506.21619)) | — | Commercial use means contacting bilibili ([repo](https://github.com/index-tts/index-tts)). Treat it as unresolved. |
| **Seed-VC** (open) | — | — | **Local speech-to-speech conversion.** Zero-shot from a 1–30 s reference, with a singing mode. Has a requirements file for M-series Macs ([PyPI](https://pypi.org/project/seed-vc/), [README](https://raw.githubusercontent.com/Plachtaa/seed-vc/main/README.md)) | Check the repo licence. Mac GPU speed is unverified. |

Not verified: F5-TTS (weights believed CC-BY-NC), VibeVoice (one leaderboard lists it as "withdrawn", [pinggy](https://pinggy.io/blog/best_open_source_self_hosted_text_to_speech_models/)), and Resemble's paid API.

**Recommendation for GLY.** The warrior's lines are the ones that sell the drama, so you or an actor should perform them, then run them through ElevenLabs Voice Changer (or Seed-VC locally) into a fixed character voice. Performance carries timing and emotion better than prompting TTS does. For the turtle, a designed voice plus v4 tags is fine. Its "voice" could also be partly non-verbal, made with the SFX tool. Mark Wachholz did exactly this for whispers and screams in *Unblind* ([ElevenLabs](https://elevenlabs.io/blog/mark-wachholz)).

**Lip-sync.** If a new line doesn't match the generated mouth, re-sync the picture with sync.so lipsync-2-pro. It works on 3D and AI footage up to 4K, and fal lists it at about $5/min ([Replicate](https://replicate.com/sync/lipsync-2-pro), [Scenario](https://www.scenario.com/models/sync-lipsync-2-pro), [fal](https://fal.ai/models/fal-ai/sync-lipsync/v2)). The cheaper route is to keep the original line's timing: perform to the clip, or use IndexTTS2's duration control.

## 2. Video-to-audio and foley

### What "Seed Audio" is (ByteDance)

Three different things carry this name. They are all separate from Seedance, which is the video model.

- **Seed Audio 1.0** was released 20 Jul 2026 on BytePlus. It generates one scene's speech, SFX and ambience together, up to 2 minutes per pass, with dialogue timing control at 100 ms steps. **Input is text or a voice reference only. Video input is listed as "future plans."** No open weights ([ByteDance Seed blog](https://seed.bytedance.com/en/blog/from-speech-to-audio-creation-introducing-the-seed-audio-1-0-audio-creation-model)).
- **Seed Audio 1.5** is probably the one you mean. It turns video into dialogue, SFX and music, accepts 4 s to 6 min of video plus up to 6 reference voices, and can return stems: vocals, SFX and music. It also has a separate audio-separate endpoint.
  - Atlas Cloud says it is live (30 Nov 2026). In their 7-minute test film, 58 of 61 lines synced cleanly, with an occasional line landing about 1 s early ([Atlas Cloud review](https://atlascloud.ai/blog/tips/seed-audio-1-5-review), [DEV](https://dev.to/paullovelace/bytedances-seed-audio-15-turns-silent-video-into-fully-scored-audio-3f0)).
  - CapCut and Segmind pages still call it "upcoming" ([CapCut](https://www.capcut.com/tools/seed-audio-1-5), [Segmind](https://www.segmind.com/models/seed-audio-1.5)).
  - **Status: reported available through third parties. No official ByteDance launch post found.**
- **"SeedAudio 2.0"** is marketed inside CapCut Dreamina as a video-to-audio tool ([Dreamina](https://dreamina.capcut.com/tl-ph/ai-model/seedaudio-2-0)). Segmind expected an API around 21 Sep 2026, but this couldn't be confirmed ([Segmind](https://www.segmind.com/models/seed-audio-2.0)). Treat the version numbering as unreliable.

**Seed Audio 1.5 is the only option found that takes a long, multi-shot cut** (up to 6 min) and returns separate stems. It is worth a test on a GLY sequence. Licensing terms were not found.

### Hosted options

- **ElevenLabs Video to Music** ("Instant Soundtracks", 15 Oct 2026): upload video and get a score plus timed SFX. With `separate_tracks=true` you get a ZIP with music and SFX as separate files. Up to 10 min of video per request ([ElevenLabs](https://elevenlabs.io/blog/introducing-instant-soundtracks)). The music still falls under ElevenLabs' music licence (section 3).
- **Adobe Firefly Generate Sound Effects:** you can **act the timing into your mic**, giving 4 variations of up to 30 s each. Adobe calls it commercially safe, and it has been broadly available since Aug 2026 ([Adobe help](https://helpx.adobe.com/firefly/web/firefly-video-editor/generate-audio/generate-sound-effects.html), [Adobe blog](https://blog.adobe.com/en/publish/2026/08/20/adobe-firefly-expands-its-creative-ai-studio-generate-music-speech-and-sound-effects-in-one-place)). This is the best commercial-safety story for foley.
- **Kling Video-to-Audio:** SFX plus music in one call, 3–20 s clips, with an ASMR mode ([Scenario](https://help.scenario.com/articles/6777086009-kling-video-to-audio-the-essentials), [WaveSpeed](https://wavespeed.ai/models/kwaivgi/kling-video-to-audio)). Research paper: [Kling-Foley](https://arxiv.org/abs/2506.19774).
- **Mirelo SFX 2.0** (14 Oct 2026, via fal): proprietary. Vendor-run blind tests claim it beats Sony Woosh 81% of the time and Kling Foley 63%. fal lists commercial use as restricted ([fal](https://fal.ai/explore/mirelo-ai), [review](https://aiidelist.com/blog/mirelo-sfx-2-0-review)).

### Open weights, and whether they fit the M3 Pro 36GB

| Model | Weights licence | Length | Mac notes |
|---|---|---|---|
| **MMAudio** (Sony/UIUC) | Code MIT; **weights CC-BY-NC 4.0** ([README](https://raw.githubusercontent.com/hkchengrex/MMAudio/main/README.md)) | Trained on 8 s; quality drops further from that | About 6 GB in fp16 but "only tested on Ubuntu". A ComfyUI node exists ([kijai](https://github.com/kijai/ComfyUI-MMAudio)). Likely to run on MPS with `PYTORCH_ENABLE_MPS_FALLBACK=1`, but **unverified**. |
| **HunyuanVideo-Foley** (Tencent) | Tencent Hunyuan Community licence ([HF](https://huggingface.co/tencent/HunyuanVideo-Foley)). Replicate labels it non-commercial; read the licence. | 48 kHz output | XXL needs about 20 GB VRAM, XL about 16 GB (8–12 GB with offload). **CUDA/Linux is the primary target** ([GitHub](https://github.com/Tencent-Hunyuan/HunyuanVideo-Foley)). A Mac port would be hard. |
| **ThinkSound / PrismAudio** (Alibaba) | ThinkSound is Apache-2.0 on HF, but its VAE falls under the Stability Community licence and older README copies said research-only. PrismAudio is listed as MIT ([HF](https://huggingface.co/FunAudioLLM/ThinkSound), [PrismAudio](https://huggingface.co/FunAudioLLM/PrismAudio)). | Short clips | Mac support unverified |
| **Sony Woosh** (Apr 2026) | Weights CC-BY-NC; the best model, trained on licensed data, is internal-only ([Sony AI](https://ai.sony/blog/introducing-woosh-sony-ais-sound-effect-foundation-model)) | — | Unverified |

**Bottom line.** Every local video-to-audio model is built around short clips (about 8–10 s) and most weights are non-commercial. On the Mac, use them to sketch timing and find ideas, not as final assets. Sync quality is good for impacts and footsteps on short windows. No open model handles a full multi-shot sequence in one pass.

## 3. Text-to-SFX, ambience and music

- **ElevenLabs SFX:** up to 30 s per generation, seamless loops, 48 kHz WAV for non-looping effects. The v2 model is deprecated (removal on 1 Mar 2027); use `eleven_text_to_sound_v3` ([docs](https://elevenlabs.io/docs/overview/capabilities/sound-effects)). Loops are the quickest way to build ambience beds.
- **Stable Audio 2.5** (Sep 2025): Stability says it is "commercially safe, fully licensed dataset" ([Stability](https://stability.ai/news/stability-ai-introduces-stable-audio-25-the-first-audio-model-built-for-enterprise-sound-production-at-scale)). A Stable Audio 3 Small SFX model with inpaint and extend is listed by Layer ([Layer](https://layer.ai/models/stable-audio-25)); its licence is unverified.
- **Music licensing is the main trap:**
  - **ElevenLabs Music:** self-serve plans allow commercial use *except film, TV, radio and studio games*. Film, cinema and streaming require Enterprise. Some plans require attribution ([model terms](https://elevenlabs.io/eleven-music-model-specific-terms), [marketplace](https://elevenlabs.io/docs/overview/capabilities/music/marketplace), [music terms, 9 Oct 2026](https://elevenlabs.io/music-terms)).
  - **Suno:** after the Warner settlement (Nov 2025), only paid tiers get commercial rights, and downloads are capped (reported Pro 20/mo, Premier 60/mo). New terms took effect 3 Sep 2026 (reported). UMG and Sony litigation was still open as of Apr 2026. **Film and sync use is not addressed** ([Suno help](https://help.suno.com/en/articles/13614785), [Billboard](https://billboard.com/pro/suno-warner-music-sign-ai-licensing-deal-settle-lawsuit/), [Opus roundup](https://www.opus.pro/blog/ai-music-news-april-2026)).
  - **Udio:** after the UMG and WMG settlements it moved toward a licensed "walled garden" and downloads were cut off in Oct 2025. The relaunch terms are unclear ([Digital Music News](https://www.digitalmusicnews.com/2025/11/20/will-udio-still-exist-in-2026/)). **Avoid it for a film score.**
  - Epidemic Sound Pro also excludes film and festival release (reported, [ScreenWeaver](https://www.screenweaver.ai/blog/sound-for-ai-films-workflow)).
  - **Safest paths:** Adobe Firefly audio, Stable Audio, an ElevenLabs Enterprise licence, or a human composer or library licence. If you're aiming at festivals, get the terms in writing.

## 4. Cleanup and separation

- **Cinematic dialogue/music/effects (DME) models:**
  - Banquet beats Bandit on every stem in DnR-based tests ([arXiv 2408.03588](https://arxiv.org/abs/2408.03588)).
  - **MVSep DnR v3** offers SCNet, MelRoformer or an ensemble. The ensemble scores about 12.8 dB SDR on speech, 11.7 on SFX and 10.2 on music, against Bandit v2's 12.3, 10.8 and 9.1 ([MVSep](https://mvsep.com/algorithms/64)).
  - ZFTurbo's training repo has a BandIt Plus trained on DnR ([repo](https://github.com/ZFTurbo/Music-Source-Separation-Training)).
  - `python-audio-separator` (UVR engine) runs Roformer and MDXC checkpoints locally, but no DnR checkpoint was found for it.
- **Meta SAM Audio** (Dec 2025, open code and weights): separates by text prompt ("footsteps", "music"), by clicking an object in the video, or by time span ([Meta](https://ai.meta.com/samaudio/), [GitHub](https://github.com/facebookresearch/sam-audio)). This fits targeted "remove the music stab" jobs well. Mac performance is unverified.
- **Commercial options:**
  - **AudioShake:** DME separation, effects separation, and Multi-Speaker 2.0 (Sep 2026). Available on the self-serve Indie tier ([AudioShake](https://www.audioshake.ai/dialogue-music-effects-separation)).
  - **iZotope RX:** RX 11 Dialogue Isolate removes reverb and noise. **RX 12 Scene Rebalance** splits a stereo mix into dialogue, music and effects ([SOS](https://www.soundonsound.com/reviews/izotope-rx11-advanced), [Mix](https://www.mixonline.com/technology/izotope-rx-11-advanced-a-mix-real-world-review)).
  - CapCut "Separate Audio → Vocals" is a quick creator workaround for Seedance music ([X](https://x.com/Framer_X/status/2111748872871584007)).

**When salvaging beats regenerating:**

- (a) Generated dialogue whose lip-sync and performance you want to keep. Isolate it with dialogue-isolation or DME separation, then optionally run it through Voice Changer to restore the character voice.
- (b) A specific synced hit (a sword clang exactly on the frame) that's hard to recreate.
- (c) As a timing guide: drop the separated SFX stem in the timeline to show where to place regenerated foley.

Regenerate in every other case: music (always remove it), wind and ambience (it never matches across cuts), and anything with artifacts. Separated stems from generated audio carry the generator's lo-fi quality plus separation artifacts, and the background still jumps at every cut.

## 5. What AI filmmakers actually do

- **Frank Houbre** (Outerframe / ScreenWeaver), on the AI-animated series *Lost Garden* ([HackerNoon, Jul 2026](https://hackernoon.com/ai-video-comes-out-silent-here-is-the-sound-design-workflow-i-run-on-every-shot)):
  - Watch each shot muted and write a sound brief.
  - Build an ElevenLabs ambience bed first.
  - Add foley only for visible actions, matched to the on-screen surface.
  - Add Eleven Music cues last.
  - **Log a "recipe" (tool, prompt, settings) per shot** so any sound can be regenerated later.
- **ScreenWeaver's seven-pass method** ([Oct 2026](https://www.screenweaver.ai/blog/sound-for-ai-films-workflow)): spot, ambience beds, dialogue, hard FX and foley, music, mix, deliverables. Its key line is that **"shots generated separately never shared a room"**, so one continuous bed per location runs under every cut. It treats the model's native audio as scratch only, and says to scrub every edit point for background jumps.
- **Mark Wachholz**, *Unblind* ([ElevenLabs spotlight](https://elevenlabs.io/blog/mark-wachholz)): a library voice for the mother with settings pushed to maximum expressiveness. He used the SFX model for whispers, screams and distant shouted lines, and a hummed SFX motif that he extended into a song.
- **One-person Seedance + ElevenLabs workflow** ([MindStudio, Jun 2026](https://www.mindstudio.ai/blog/ai-one-person-short-film-production-seedance-elevenlabs)):
  - Lock one voice and one set of settings per character.
  - Generate lines one at a time with systematic file names.
  - **Generate dialogue before or alongside the video** so the edit is cut to real line lengths.
- **Practitioner sentiment:** creator reports have ElevenLabs covering about 60% of foley, with libraries for specific mechanical sounds ([summary](https://geo.higgsfield.ai/blog/what-tool-generate-realistic-foley-sound-effects-ai-video)). A sound-pro forum thread says AI foley "always sounds like hot garbage" but is fine for ambience ([VI-Control](https://vi-control.net/community/threads/does-a-i-make-foley-yet-any-experience.168432/page-2)).
- **Curious Refuge:** no dedicated sound course found. Its Hybrid AI Filmmaking course lists sound design as one week ([CR](https://curiousrefuge.com/hybrid-ai-filmmaking)).
- **Not found:** specific X, YouTube or Reddit breakdowns from PJ Accetturo, Dave Clark and similar creators. A manual search of X or YouTube would be needed.

## 6. Recommended workflow for GLY

### Per-shot decision tree (run in Channelz on the cut, not on loose clips)

1. **Does the shot have dialogue with visible mouth movement?**
   - **Yes, and the performance and timing are good:** separate the dialogue (DME, Roformer or RX), clean it, and optionally run Voice Changer into the character voice. Keep it.
   - **Yes, but the line is bad:** re-perform it to the clip, then Voice Changer. If the timing drifts more than about 2 frames, use lipsync-2-pro or IndexTTS2 duration control.
   - **No:** mute the clip audio.
2. **Is there a perfectly synced hard hit you can't recreate?** Extract that event (SAM Audio prompt or the DME effects stem). Otherwise, mark its timecode only.
3. **Music, wind, ambience and room sound:** always discard.

### Passes over the whole sequence

1. **Spotting:** watch the locked cut muted and export a timecoded cue list. Channelz's review pane is the natural place for this.
2. **Ambience:** one bed per location (desert canyon wind, distant sand hiss, sparse insects) made from 30 s loops (ElevenLabs SFX v3 or Stable Audio), crossfaded so it spans every cut. Add a quiet "canyon tone" layer as the film's room tone. Change beds only when the location changes.
3. **Dialogue:** a voice bible of character → voice ID, model version, settings, reference clip, and tag vocabulary. Lock the warrior's performed lines first, then design the turtle's voice. Do not mix voices made on v3 and v4 in one film.
4. **Foley and hard FX:**
   - Armour clank, footsteps on sand and rock, turtle shell scrapes. Build a small reusable **per-character foley kit** (the same armour layer for every shot) instead of generating fresh sounds per shot.
   - Use Firefly voice-timing or ElevenLabs Video-to-Music with `add_sfx` for first placement, and MMAudio locally for ideas.
   - Optionally run a Seed Audio 1.5 pass over the whole sequence and pull its SFX stem as a draft.
5. **Music:** last, cue by cue. Use a source whose licence actually allows film or festival release.
6. **Mix:**
   - Hierarchy: dialogue, then foley, then ambience, then music. Duck music 6–8 dB under lines (guide figures, [invideo](https://invideo.io/faq/how-do-you-add-voice-music-and-sound-design-to-an-ai/)).
   - Scrub every cut for background jumps.
   - Loudness to BS.1770. For example, Netflix asks for −27 LKFS dialogue-gated; for web, use the platform's target.
   - Export stems for dialogue, music, effects and ambience.
7. **Recipe log:** keep tool, model version, prompt, seed and settings per asset (Houbre's practice), so any sound can be regenerated identically.

### Tooling stack

| Role | Tools |
|---|---|
| NLE / DAW | Resolve Fairlight, or your NLE plus Reaper |
| Separation | Channelz locally (Demucs → swap in MelRoformer/SCNet DnR, plus SAM Audio for prompted removal); RX or AudioShake for hard cases |
| Voice | ElevenLabs v4 + Voice Changer (hosted); Seed-VC / Chatterbox locally (MIT, watermarked) |
| SFX | ElevenLabs SFX v3, Adobe Firefly SFX, Stable Audio 2.5 |
| Video-to-audio drafts | Seed Audio 1.5 (whole sequence), MMAudio (local, non-commercial weights) |
| Music | Licensed path only |

### Where Channelz fits

It is the **triage and salvage station**, not the main source of final audio:

- Import the NLE cut or an exported edit list.
- Separate each clip into dialogue/music/effects stems with a DnR model, which suits film better than music-focused Demucs.
- Mark each clip *keep / extract event / discard* in review.
- Export dialogue stems plus a marker or cue CSV (the spotting list) back to the NLE.

High-value features to add:

- A DnR v3 or Banquet model.
- Prompted extraction with SAM Audio.
- A per-cut "background jump" detector that compares the noise floor and spectrum on each side of an edit.
- Export of per-clip separation metadata into the recipe log.

## Open questions

- Seed Audio 1.5/2.0: official release status and licence.
- Whether MMAudio, Seed-VC and SAM Audio actually run well on M3 MPS. Needs a hands-on test.
- HunyuanVideo-Foley's exact licence text, including territory clauses.
- Suno's film and sync terms.
- Current ElevenLabs plan prices.
- Real social-media posts from named creators: X, Reddit and YouTube were barely indexed during the research.

# Design: Improving Highlight Selection for Edited Gameplay

**Status:** Phase 0, Phase 1, and Phase 2 implemented (see §10 & §11) — Phases 3a–3b pending review
**Target version:** Local-only, deterministic, no LLM / no cloud API
**Tool shape:** Fire-and-forget batch CLI (must stay that way)

---

## 1. Problem Statement

The rendered clip sometimes does not contain the most attractive moment of the video. The
miss is described as **"a different section"**, not "slightly off timing".

**Content profile (drives every decision in this document):**

| Property | Value |
|---|---|
| Genre | Gameplay |
| Format | Edited / highlight-reel gameplay |
| Duration | 20–40 minutes |
| Audio | Raw game audio + voice, **no continuous music bed** |
| Deployment | Local, batch, fire-and-forget |

The "no music bed" fact is the single most important constraint: it makes **absolute
loudness a valid excitement signal**. A music bed would have required rolling-baseline
voice-band analysis instead. That is why Phase 2 below is cheap.

---

## 2. Diagnosis — What Actually Breaks Today

Ordered by expected impact, with the reasoning chain for each. Two earlier hypotheses are
recorded as *rejected* in Section 2.5 so they are not re-litigated.

### 2.1 `SentenceSnapper` pads every clip toward maximum length  *(highest impact)*

`autoclip/engine/sentence_snapper.py`

Three independent defects compound into "clip is always ~`max_duration` long":

1. **Dead logic (`:44-54`).** All three branches of the start-detection `if/elif/else`
   assign the identical value `best_start = sub.start_time`. The intended distinction
   (prefer a segment preceded by a >0.5s pause, or by terminal punctuation) is never
   expressed in the result.
2. **Farthest-boundary selection (`:71-78`).** `punctuated[-1].end_time` selects the
   *last* punctuated caption within `[best_start + min_duration, best_start + max_duration]`.
   Because the window is ordered chronologically, `[-1]` is the boundary nearest
   `max_duration` — the clip is pulled to its longest permitted length.
3. **No-punctuation fallback (`:78`).** `candidate_ends[-1].end_time` has the same
   problem, and it is the common path for this content: auto-generated captions of gamer
   speech rarely carry terminal punctuation.

**Consequence.** A genuine 15-second clutch gets rendered as a 60-second clip: ~15s of
highlight surrounded by ~45s of filler. To a viewer this reads exactly as *"it cut a
different, boring section"* — the reported symptom. The peak may have been located
correctly; the clip bounds destroyed it.

**Note on the symptom wording:** this defect alone can produce the "different section"
perception without any localization error at all. It must be fixed before audio work is
judged, or audio improvements will be masked by it.

### 2.2 Default clip duration is wrong for gameplay

`autoclip/core/config.py:68-69` — `default_min_duration = 25.0`, `default_max_duration = 60.0`.

These are podcast/talking-head values. Gameplay highlights are shorter: a clutch, a
killstreak, a reaction, a fail. A 25s floor forces padding onto a 12s moment, and the 60s
ceiling combined with §2.1 guarantees maximum-length output.

### 2.3 Over-smoothing erases the signature shape of a gameplay highlight

`autoclip/engine/signal_processing.py` — called from `scoring.py:78-79`.

Parameters are **index-based, never scaled to video duration**. YouTube returns ~100
heatmap buckets regardless of length, so one bucket ≈ `duration/100`:

| Video | Bucket | `moving_average(3)` spans | `find_peaks` prominence looks | `min_distance=2` |
|---|---|---|---|---|
| 20 min | 12s | ±36s | ±120s | 24s |
| 40 min | 24s | ±72s | ±240s | 48s |

A gameplay highlight is a 10–30s spike. Smoothing across ±72s flattens precisely that
shape, and `min_prominence=0.04` then rejects the residual. Sharp, narrow, *correct* peaks
never become candidates at all. `min_distance=2` additionally suppresses two good moments
within 24–48s of each other.

### 2.4 A flat-but-present heatmap is trusted as if it were informative

`scoring.py:54` branches only on `metadata.has_heatmap` (`models.py:115`), which is
`len(heatmap_points) > 0`. There is **no check that the curve contains real peaks.**

Edited gameplay is already trimmed — the boring parts were removed before upload — so its
replay curve is flatter and more uniform than a podcast's. On a flat curve,
`find_peaks`' fallback (`signal_processing.py:72-75`, "pick top global values above
threshold") returns semantically arbitrary buckets that pass every downstream check.

**This is the most likely source of true "different section" errors**, as distinct from
§2.1's "correct section, ruined bounds". The app cannot currently distinguish "this video
has clear highlights" from "this curve is noise", and treats both identically.

### 2.5 Rejected hypotheses (recorded to avoid rework)

- **Heatmap bucket resolution as the primary cause.** *Rejected for 20–40 min content.*
  At this length a bucket is 12–24s and centering error is only ±6–12s against a 42.5s
  clip — the peak bucket is fully covered by the window. This reasoning was correct for
  4-hour VODs (72–144s buckets) but does **not** apply here, so no bucket-interpolation
  work is planned.
- **Background-music masking loudness.** *Rejected — no music bed.* Absolute loudness
  analysis is valid; see §2.6.

### 2.6 The missing signal: audio is never analysed

The pipeline reads heatmap, captions, comments and chapters — all text or metadata. Audio
is completely unread. For gameplay, the attractive dimension *is* audio: gunfire,
explosions, impacts, and the player's reaction. Invisible today.

Reinforcing this, the non-heatmap signals are weak on this content: captions are sparse
(auto-captions of speech), chapters are rare, and comments are near-absent. So when the
heatmap path degrades (§2.4), **nothing corrects it**.

Two secondary scoring defects compound the problem:

- **Comment score saturates instantly** (`scoring.py:225-226`): `0.3 + 0.15*log1p(likes)`
  summed then clamped at `1.0`, so two comments anywhere in the window max it out. 0.20 of
  the total weight degenerates into a binary "someone mentioned this here" flag.
  Meanwhile `max_comments=50` (`youtube.py:26`) discards most of the human signal available.
- **`HookDetector` is exact-token matching** (`hook_detector.py:31-32`): `snippet.lower().split()`
  against a 40-word set. It misses `gilanya`, `ngakakkk`, `anjirrr`, `wkwkwk`, `hahaha`
  and all emoji — i.e. most real Indonesian excitement.

---

## 3. Proposed Solution

### Phase 3a — `--debug-signals` observability  *(build first)*

New flag on `analyze` and `clip` writing a JSON sidecar per job:

- full heatmap curve (raw + smoothed) with derived per-bucket times
- detected peak indices, values, prominence
- every candidate window: raw, snapped, duration, full score breakdown
- flatness metrics (§4.1)
- audio curve + detected high-energy regions and silence gaps (from Phase 2 onward)
- effective weights and all recalibrated thresholds actually used

**Rationale for ordering.** The tool is fire-and-forget and there is currently no ground
truth (§7). Without this, every later change is unverifiable and each regression costs a
full render cycle to notice. This is the instrument that makes the rest measurable, so it
ships before any scoring change and is used to establish the §7 baseline.

### Phase 0 — Correct the clip boundaries

**0a. Rewrite `SentenceSnapper.snap`.**

- Preserve the raw window's **midpoint and target duration** rather than its edges.
- Start: snap to the nearest *credible* sentence onset — defined as one preceded by a
  pause > 0.5s **or** by terminal punctuation. If neither exists, take the nearest
  caption start (current behaviour, retained as fallback only).
- End: choose the boundary **closest to the target end** among candidates in
  `[start + min_duration, start + max_duration]`, preferring punctuated boundaries when
  several are near-equidistant. This replaces `punctuated[-1]` (farthest) with
  nearest-to-target.
- Keep the existing signature and `Tuple[float, float, str]` return so callers and the
  existing test are unaffected (see §6).

**0b. Gameplay duration defaults.** `min_duration` 25 → 15, `max_duration` 60 → 35,
exposed as `--min-dur` / `--max-dur` (already wired) and overridable by env.

**0c. Flat-heatmap detection** (§4.1). When the curve is judged uninformative, do not
take `find_peaks` output at face value: fall through to the alternative-signal path and
let audio (§Phase 2) drive.

### Phase 1 — Time-based recalibration

Convert `moving_average(window_size)`, `find_peaks(min_prominence, min_distance, threshold)`
from index units to **seconds**, scaled by `metadata.duration`. Targets:

- effective smoothing span ≈ ±5–8s regardless of video length
- `min_prominence` relative to the curve's own dynamic range, not a fixed `0.04`
- `min_distance` ≈ 10s
- retain index units internally; convert at the boundary so the public functions keep
  working (§6)

Introduce `peak_scale` settings in `config.py` with env overrides, consistent with the
existing `AUTOCLIP_*` pattern.

### Phase 2 — Local audio excitement analysis

**Extraction.** One FFmpeg pass over an **audio-only** stream (~1 MB/min; ~40 MB for a
40-minute video — acceptable for batch):

```
ffmpeg -i audio.m4a -af "aresample=16000,highpass=f=80,
  asetnsamples=n=8000:p=0,
  astats=metadata=1:reset=1,
  ametadata=print:key=lavfi.astats.Overall.RMS_level,
  silencedetect=noise=-35dB:d=0.8" -f null -
```

`asetnsamples=8000` at 16 kHz yields one RMS sample **every 0.5s** — 24–48× finer than the
heatmap on this content, at zero new Python dependencies (parse FFmpeg metadata output).

**Derived signals.**

| Signal | Definition | Captures |
|---|---|---|
| `rms_norm` | RMS envelope normalized within the video | sustained action |
| `rms_delta` | positive first difference of `rms_norm` | *onset* of loudness — "calm → explosion + scream" |
| `silence_gap` | `silencedetect` intervals | dead air; the beat before a payoff |

`rms_delta` is the important one: it fires on *transitions*, which is what an edit
punctuates, rather than merely on loud stretches.

**Stated bias.** Loudness measures **eventful**, not **attractive**. A loud explosion will
outrank a quiet funny line. For gameplay these usually coincide, which is why this is
acceptable — but it is a real bias and the reason `HookDetector` retains weight.

**Re-weighting** (env-overridable, moving audio to primary and heatmap to a prior):

| Signal | Current | Proposed |
|---|---|---|
| Audio energy | — | **0.35** |
| Heatmap | 0.45 | 0.25 |
| Hook / transcript | 0.15 | 0.15 |
| Speech dynamics | 0.10 | 0.10 |
| Comments | 0.20 | 0.10 |
| Chapters | 0.10 | 0.05 |

Comments drop because they are near-absent on this content **and** the score saturates
(§2.6). When audio is unavailable, redistribute its 0.35 pro-rata over the remaining
signals rather than scoring it 0 — a silent zero would silently flatten every candidate.

**Architectural inversion.** Audio localizes the exact second; heatmap supplies a coarse
prior over minutes. This replaces "heatmap decides, at low resolution".

### Phase 3b — Gameplay signal hardening

- **Comments** 50 → 300 (`youtube.py:26`) — cheap, already implemented.
- **`HookDetector`** regex with elongation tolerance and laughter/emoji patterns
  (`ngakak+`, `anjir+`, `wkwk+`, `haha+`, `gilaa+`, 😂🤣), replacing exact-token match.
- **Motion / scene-cut density** — `-vf "select='gt(scene,0.3)'"` on a downscaled 1 fps
  pass over already-downloaded video. Killcams and fast action spike here. *Optional;
  lowest priority given the added decode cost.*

---

## 4. Supporting Definitions

### 4.1 Heatmap flatness test

Classify the curve before trusting peaks. Compute over the raw heatmap values:

- **dynamic range** = `max - min`
- **peak-to-median ratio**
- **normalized prominence** of the best peak (prominence ÷ dynamic range)
- **coefficient of variation** across buckets

Declare the curve **flat / uninformative** when dynamic range is below an absolute floor
**and** best normalized prominence is below a threshold. On a flat verdict:

- do not use `find_peaks` output as the primary localizer
- route to alternative signals (§2.4) with audio as primary once Phase 2 lands
- record the verdict and the metrics in the `--debug-signals` sidecar

Exact thresholds are to be **fitted empirically from the §7 baseline**, not guessed here.

### 4.2 Candidate diversity

`suppress_overlapping_candidates` (`deduplicator.py`, `max_overlap_seconds=5.0`) permits
near-adjacent picks. For a batch tool producing N clips, add a configurable
`min_separation` (default ≈ 90s) so the set spans genuinely distinct moments instead of
clustering around one peak. Guard: if fewer than `target_count` candidates survive,
progressively relax and log it rather than returning fewer clips silently.

---

## 10. Implementation Log — Phase 0 (Shipped)

Implemented on the current branch. `DESIGN.md` §2.1–§2.4 are addressed.

### Files changed

| File | Change |
|---|---|
| `autoclip/engine/sentence_snapper.py` | Rewritten boundary selection (§2.1) |
| `autoclip/engine/heatmap_analyzer.py` | **New** — flatness classification (§2.4, §4.1) |
| `autoclip/engine/scoring.py` | Flatness gate, even-slice fallback, config defaults |
| `autoclip/core/config.py` | Gameplay durations 15–35s; flatness thresholds (§2.2) |
| `tests/test_phase0_boundaries.py` | **New** — 15 tests covering the above |

### What changed in the snapper

- Start selection now targets the window **midpoint**, not its raw start, so the peak
  stays centred even after boundary adjustment.
- End selection picks the boundary **nearest the target duration**; punctuation breaks a
  tie only within `END_TIE_TOLERANCE_SECONDS = 2.0`. The old `punctuated[-1]` (farthest)
  is gone.
- `_ends_thought` accepts terminal punctuation and `wkwk`/`wkwkwk`, applied uniformly to
  both sides (previously only the start side, and only as dead code).

### Deviation from the plan — and why

**`MAX_START_SNAP_SECONDS = 20.0` was added and is not in the original Phase 0 spec.**
The first implementation followed §Phase-0a literally ("take the nearest credible onset"),
which took the *globally* nearest onset regardless of distance. On gameplay, captions are
sparse — gaps of minutes — so a candidate at 300s snapped to a caption at 115s, moving the
clip 185s away from the signal that selected it. Caught by
`test_flat_heatmap_routes_to_alternative_signals`. The snap distance is now capped: beyond
the cap the ideal (signal-derived) start is kept.

This is worth flagging because it is a general risk in this content profile: **any
"snap to nearest boundary" rule needs a distance bound when caption density is low.**

### Additional safety net

`_score_from_time_slicing` was added as a last resort. A flat heatmap with no usable
comments, chapters, or captions previously yielded **zero candidates**. For a
fire-and-forget batch tool that is a silent failure, so clips are now spaced evenly and
labelled `LOW` confidence. Never triggered when any real signal exists.

### Observed effect (synthetic 30-min gameplay fixture)

| | Before | After |
|---|---|---|
| Clip duration on a spike | ~60s (max) | ~27s |
| Flat-curve video | peaks trusted arbitrarily | flagged, routed to comments |
| Both spikes at 756s / 1278s | — | both selected, 12:50 and 21:35 |
| Comment-tagged moment (1390s) on flat curve | — | selected, 23:06 |

### Test status

`32 passed` (17 pre-existing, unchanged, plus 15 new). The existing
`tests/test_transcript.py::test_sentence_snapper_aligns_to_sentence` passes unmodified,
confirming §6 compatibility.

### Still open

- §9.1 ground truth — **still blocking** confident tuning of the flatness thresholds,
  which are currently reasoned defaults (`0.25` range, `0.20` prominence ratio).
- Phases 3a, 3b — pending review.

---

## 11. Implementation Log — Phase 1 & Phase 2 (Shipped)

Implemented on the current branch. `DESIGN.md` §2.3, §2.6, §3 (Phase 1, Phase 2), and §4.2 are addressed.

### Files changed / added

| File | Change |
|---|---|
| `autoclip/engine/signal_processing.py` | Added `calculate_time_scaled_params` (§Phase 1) |
| `autoclip/engine/deduplicator.py` | Added `min_separation` with progressive relaxation (§4.2) |
| `autoclip/engine/audio_analyzer.py` | **New** — single-pass FFmpeg RMS & silence detection, window scoring, audio peak detection (§Phase 2) |
| `autoclip/extractors/audio_extractor.py` | **New** — selective audio track download via yt-dlp and analysis coordinator |
| `autoclip/core/models.py` | Added `AudioSample`, `SilenceInterval`, `AudioAnalysisResult`, `audio_score` in breakdown |
| `autoclip/core/config.py` | Peak scaling & separation settings, audio analysis weights (0.35 audio, 0.25 heatmap, etc.) |
| `autoclip/engine/scoring.py` | Integrated time scaling, audio scoring, pro-rata weight redistribution, audio-led flat curve routing |
| `autoclip/extractors/youtube.py` | Integrated `AudioExtractor` with graceful fallback |
| `autoclip/pipeline/orchestrator.py` | Wired audio analysis through `analyze` and `run_pipeline` |
| `autoclip/cli.py` | Added `--no-audio` flag and audio status reporting in terminal UI |
| `tests/test_phase1_time_scaling.py` | **New** — 5 tests covering time-scaled parameters and separation |
| `tests/test_phase2_audio_analysis.py` | **New** — 7 tests covering audio parsing, step-edge delta, scoring, redistribution, and synthetic FFmpeg execution |

### What changed in Phase 1 (Time-based Recalibration)

- `moving_average` and `find_peaks` convert desired seconds (`peak_smoothing_seconds = 12.0s`, `peak_min_distance_seconds = 10.0s`) to bucket indices at the call boundary based on `video_duration / bucket_count`.
- `min_prominence` scales dynamically with the curve's own `dynamic_range` (default ratio `0.15`).
- Identical synthetic curves at 20 min and 40 min yield comparable peak counts without over-smoothing.
- `suppress_overlapping_candidates` enforces `min_separation_seconds = 90.0s`. If fewer than `target_count` clips survive, it progressively relaxes the separation threshold down to 0 to prevent silent under-delivery.

### What changed in Phase 2 (Audio Excitement Analysis)

- Single FFmpeg pass over audio: `aresample=16000,highpass=f=80,asetnsamples=n=8000:p=0,astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level,silencedetect=noise=-35dB:d=0.8`.
- Evaluates `rms_norm` (sustained action), `rms_delta` (loudness onset transitions), and `silence_intervals` (dramatic payoff pauses).
- Weights updated: Audio 0.35, Heatmap 0.25, Transcript 0.15, Speech 0.10, Comments 0.10, Chapters 0.05.
- Pro-rata redistribution: when audio is unavailable or disabled via `--no-audio`, the 0.35 audio weight is redistributed across the remaining signals so composite scores are not deflated.
- Architectural inversion: when heatmap is flat or missing, excitation peaks from audio drive candidate selection.

### Test status

`44 passed` (32 pre-existing plus 12 new tests in `test_phase1_time_scaling.py` and `test_phase2_audio_analysis.py`).
All tests pass in ~0.55s.

---

## 5. Out of Scope

Excluded deliberately for this version:

- LLM / API-based semantic scoring (user constraint: stay local)
- Visual/face analysis beyond optional scene-cut density
- A learned ranker or persisted feedback loop — needs ~50+ corrected samples to be
  meaningful, and there is no ground truth yet (§7)
- Heatmap bucket interpolation — rejected for this content length (§2.5)
- Music-bed-robust audio analysis — no music bed (§2.5)
- Any change to the FFmpeg render pipeline (`ffmpeg_builder.py`, `video_editor.py`) —
  already works; this effort targets *which* moment, not *how* it is rendered

---

## 6. Compatibility & Testing

**Public surface preserved.** `moving_average(values, window_size)`,
`find_peaks(values, ...)` and `SentenceSnapper.snap(...)` keep their current signatures
and return types; time-based scaling happens at the call boundary via new settings. Existing
callers and tests continue to run unmodified.

**Existing test note.** `tests/test_transcript.py:26` asserts only
`snapped_end >= 30.0` and `20.0 <= duration <= 40.0` — loose enough that the §0a rewrite
should still satisfy it, as `10.0 → 38.0` and `10.0 → 48.0` both pass. It does **not**
currently pin the target-duration behaviour, so one is added.

**New tests required:**

- Snapper: chooses boundary **nearest target**, not farthest; both punctuated and
  unpunctuated caption sets; pause-based onset; empty-caption fallback.
- Flat-heatmap classification: synthetic flat curve → flat verdict, spiky curve → not flat.
- Time-based scaling: identical synthetic curves at 20 min and 40 min yield comparable
  peak counts (the core regression guard for §2.3).
- Audio: FFmpeg metadata parsing against a **recorded fixture**, not a live download;
  `rms_delta` fires on a synthetic step edge.
- Weight redistribution when audio is absent.

**Verification method.** No ground truth exists, so use the §7 baseline: render a fixed
set of videos before and after each phase and compare which moments are chosen, plus
clip-length distribution (expect median to drop from ~60s toward target once §2.1 is fixed).

---

## 7. Success Criteria & the Ground-Truth Gap

**Gap.** No specific timestamped miss is available yet. Tuning without ground truth means
tuning to assumption — and two hypotheses were already revised during discovery (§2.5).

**No-timestamp substitute (requested).** 2–3 URLs that produced **good** clips and 2–3
that produced **bad** ones. No timestamps needed. From those, profile and compare:

- heatmap flatness metrics (§4.1)
- peak count, prominence distribution
- caption density, punctuation rate
- audio RMS variance and `rms_delta` frequency
- chosen clip start offsets and duration distribution

Finding the separator between good and bad groups converts the whole plan from reasoning
into measurement, and directly fits the §4.1 thresholds.

**Measurable targets.**

| Criterion | Target |
|---|---|
| Median clip duration | ≈ 15–35s (currently ~60s) |
| Clip contains a heatmap peak bucket | 100% (currently unverified) |
| Flat-heatmap videos flagged in sidecar | 100% |
| Top clip chosen from a non-arbitrary region | Qualitative review of baseline set |
| Runtime overhead vs. today | ≤ +15% for a 40-min video |

---

## 8. Phased Delivery

| Phase | Scope | Risk | Depends on |
|---|---|---|---|
| **3a** | `--debug-signals` sidecar | Low — additive | — |
| **0** | Snapper rewrite, gameplay durations, flat-heatmap test | Medium — touches core cuts | 3a (to measure) |
| **1** | Time-based param recalibration | Low — refactor at boundary | 0 |
| **2** | Audio analysis + re-weighting | Medium — new subsystem | 0, 1 |
| **3b** | Comments, hook regex, optional scene cuts | Low | 2 |

Order is deliberate: **3a first** so fixes are measurable; **0 before 2** because the
snapper defect (§2.1) can fully mask audio improvements, and because audio is real work
that should not be built on an unverified premise.

---

## 9. Open Decisions

1. **Ground-truth set** — can good/bad URLs be provided? Determines whether §4.1
   thresholds are fitted or guessed. *Blocking for confident tuning.*
2. **Audio download in the batch flow** — always fetch audio track (slower, ~1 MB/min),
   or only when heatmap is judged flat? Full analysis is more accurate; conditional is
   faster. Leaning: always, since 40 MB/40 min is negligible and conditional analysis
   makes scoring inconsistent between videos.
3. **`--debug-signals` default** — off (explicit flag) or on into a `debug/` folder?
   Leaning: off by default, on in the baseline runs.
4. **Phase 3b scene-cut analysis** — include, given added decode cost but already-present
   source video?
5. **Percentile vs. z-score normalisation** for `rms_norm` — percentile is robust to a
   single outlier explosion; z-score amplifies quiet-but-tense passages. Needs empirical
   comparison on the baseline set.

"""Zero-API-Key Agent-Native Story Workflow Helpers.

Allows a host AI coding agent (Antigravity, T3 Code, Cursor, Claude Code, etc.)
to act directly as the Journalist & Story Director without any external LLM API key.
"""

from __future__ import annotations

import copy
import json
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from autoclip.core.models import HighlightCandidate, VideoMetadata
from autoclip.director.context_packager import ContextPackager
from autoclip.director.script_director import StoryDirector
from autoclip.engine.scoring import ScoringEngine
from autoclip.extractors.youtube import YouTubeExtractor
from autoclip.story.models import (
    FactPack,
    StoryFormat,
    StoryTimeline,
    TokenUsageReport,
)


class AgentStoryHelper:
    """Zero-token local helpers for AI-agent-directed football storytelling."""

    FORMAT_ALIASES: Dict[str, StoryFormat] = {
        "breakdown": StoryFormat.FOOTBALL_BREAKDOWN,
        "context": StoryFormat.CONTEXT_BEHIND_CLIP,
        "comparison": StoryFormat.FOOTBALL_COMPARISON,
        "untold": StoryFormat.UNTOLD_STORY,
        "what_if": StoryFormat.FOOTBALL_WHAT_IF,
    }

    _WORDS_PER_SECOND = 2.45
    _NAIVE_BASELINE_TOKENS = 60000

    @classmethod
    def resolve_format(cls, story_format: StoryFormat | str) -> StoryFormat:
        """Resolve a StoryFormat enum or short alias string to StoryFormat."""
        if isinstance(story_format, StoryFormat):
            return story_format
        key = str(story_format).strip().lower()
        if key in cls.FORMAT_ALIASES:
            return cls.FORMAT_ALIASES[key]
        return StoryFormat(key)

    @classmethod
    def prepare_fact_pack(
        cls,
        topic: str,
        story_format: StoryFormat | str = "pause_hook",
        video_url: Optional[str] = None,
        club_focus: Optional[str] = None,
        extra_notes: Optional[str] = None,
        stats_payload: Optional[dict] = None,
        sub_lang: str = "id",
        enable_audio_analysis: bool = False,
        extractor: Optional[YouTubeExtractor] = None,
        scoring_engine: Optional[ScoringEngine] = None,
    ) -> FactPack:
        """Extract local YouTube signals and package a token-budgeted FactPack (0 LLM calls)."""
        fmt = cls.resolve_format(story_format)
        metadata: Optional[VideoMetadata] = None
        candidates: Optional[List[HighlightCandidate]] = None

        if video_url:
            yt = extractor or YouTubeExtractor()
            scorer = scoring_engine or ScoringEngine()
            metadata = yt.extract(
                video_url,
                preferred_lang=sub_lang,
                extract_audio=enable_audio_analysis,
            )
            focus_track = fmt == StoryFormat.FOCUS_TRACK
            candidates = scorer.detect_highlights(
                metadata=metadata,
                target_count=1 if focus_track else 4,
                **({"min_duration": 5.0, "max_duration": 10.0} if focus_track else {}),
            )

        resolved_topic = topic.strip() if topic and topic.strip() else ""
        if not resolved_topic and metadata is not None:
            resolved_topic = metadata.title
        if not resolved_topic:
            raise ValueError("A topic or a valid video_url with a title is required.")

        fact_pack = ContextPackager.build_fact_pack(
            topic=resolved_topic,
            story_format=fmt,
            metadata=metadata,
            candidates=candidates,
            club_focus=club_focus,
            extra_notes=extra_notes,
            stats_payload=stats_payload,
        )
        if sub_lang:
            fact_pack.language = sub_lang
        return fact_pack

    @classmethod
    def build_skeleton(
        cls,
        story_format: StoryFormat | str = "pause_hook",
        topic: str = "Topik Cerita Sepak Bola",
        club_focus: Optional[str] = None,
        source_url: Optional[str] = None,
        target_duration: float = 35.0,
    ) -> StoryTimeline:
        """Build a StoryTimeline JSON skeleton without LLM calls."""
        fmt = cls.resolve_format(story_format)
        fact_pack = ContextPackager.build_fact_pack(
            topic=topic,
            story_format=fmt,
            club_focus=club_focus,
        )
        if source_url:
            fact_pack.source_url = source_url

        director = StoryDirector(provider="rule_based")
        return director.generate_timeline(fact_pack, target_duration=target_duration)

    @classmethod
    def estimate_vo_seconds(cls, narration: str) -> float:
        """Estimate voice-over duration in seconds from narration word count."""
        words = narration.split()
        if not words:
            return 0.0
        return max(2.5, round(len(words) / cls._WORDS_PER_SECOND + 0.3, 2))

    @classmethod
    def validate_and_normalize(
        cls,
        payload: dict | str | Path,
        has_local_source_video: bool = False,
    ) -> Tuple[StoryTimeline, List[str]]:
        """Normalize an agent-authored StoryTimeline payload, validate it, and emit layout warnings."""
        if isinstance(payload, Path):
            raw: Dict[str, Any] = json.loads(payload.read_text(encoding="utf-8"))
        elif isinstance(payload, str):
            raw = json.loads(payload)
        elif isinstance(payload, dict):
            raw = copy.deepcopy(payload)
        else:
            raise TypeError(f"Unsupported payload type: {type(payload)!r}")

        # 1. Auto-fill top-level fields
        if not str(raw.get("story_id") or "").strip():
            raw["story_id"] = f"story_{uuid.uuid4().hex[:8]}"

        fmt_val = raw.get("format")
        if isinstance(fmt_val, str):
            raw["format"] = "jj_mix" if fmt_val.strip().lower() == "jj_mix" else cls.resolve_format(fmt_val).value

        # 2. Relaxed per-beat normalization before Pydantic validation
        raw_beats = raw.get("beats")
        if isinstance(raw_beats, list):
            for idx, beat in enumerate(raw_beats):
                if not isinstance(beat, dict):
                    continue
                role_str = str(beat.get("role") or "scene").strip().lower()
                if not str(beat.get("beat_id") or "").strip():
                    beat["beat_id"] = f"beat_{idx + 1}_{role_str}"

                if not str(beat.get("zoom_effect") or "").strip():
                    beat["zoom_effect"] = "fast_punch" if role_str == "hook" else "subtle_in"

                if not str(beat.get("sfx") or "").strip():
                    if role_str == "hook":
                        beat["sfx"] = "whoosh"
                    elif role_str == "engagement":
                        beat["sfx"] = "pop"
                    else:
                        beat["sfx"] = "none"

                narration = str(beat.get("narration") or "")
                words = narration.split()
                td = beat.get("target_duration")
                if words and (td is None or td == 6.0 or td == 0):
                    beat["target_duration"] = max(
                        2.5, round(len(words) / cls._WORDS_PER_SECOND + 0.3, 2)
                    )

        # 3. Validate via Pydantic
        timeline = StoryTimeline.model_validate(raw)
        timeline.validate_source_footage(has_local_source_video)

        # 4. Post-validation normalization & layout/broadcast warnings
        warnings: List[str] = []
        director = StoryDirector(provider="rule_based")
        fact_pack = FactPack(
            topic=timeline.title,
            format=timeline.format,
            club_focus=timeline.club_focus,
            language=timeline.language,
            source_url=timeline.source_url,
        )
        club = timeline.club_focus or "Timnas & Liga 1"

        current_t = 0.0
        for idx, beat in enumerate(timeline.beats):
            director._ensure_visual_spec(beat, fact_pack, club, idx)

            if timeline.format in (StoryFormat.FOCUS_TRACK, StoryFormat.PODCAST_EXPLAINER) and beat.video_clip is not None:
                beat.target_duration = beat.video_clip.end_time - beat.video_clip.start_time
            beat.start_time = round(current_t, 2)
            current_t += beat.target_duration
            beat.end_time = round(current_t, 2)

            # Practical layout limits
            if len(beat.on_screen_text) > 60:
                warnings.append(
                    f"Beat '{beat.beat_id}' on_screen_text exceeds 60 chars ({len(beat.on_screen_text)})."
                )
            if beat.editorial_card and len(beat.editorial_card.headline) > 95:
                warnings.append(
                    f"Beat '{beat.beat_id}' editorial_card.headline exceeds 95 chars "
                    f"({len(beat.editorial_card.headline)})."
                )
            if beat.tactical:
                if len(beat.tactical.headline) > 65:
                    warnings.append(
                        f"Beat '{beat.beat_id}' tactical.headline exceeds 65 chars "
                        f"({len(beat.tactical.headline)})."
                    )
                for marker in beat.tactical.players:
                    if len(marker.label) > 4:
                        warnings.append(
                            f"Beat '{beat.beat_id}' PlayerMarker '{marker.id}' label "
                            f"'{marker.label}' exceeds 4 chars (may overflow jersey circle)."
                        )

        timeline.total_duration = round(current_t, 2)
        timeline.token_usage = TokenUsageReport(
            calls=[],
            prompt_tokens=0,
            completion_tokens=0,
            cached_tokens=0,
            total_tokens=0,
            estimated_cost_usd=0.0,
            naive_multimodal_baseline_tokens=cls._NAIVE_BASELINE_TOKENS,
            savings_percentage=100.0,
        )

        # Podcast explainer pacing warnings (4-7s per animation scene + 3-4s full speaker breather)
        if timeline.format == StoryFormat.PODCAST_EXPLAINER and timeline.beats:
            clip = timeline.beats[0].video_clip
            if clip is not None and clip.podcast_explainer is not None:
                scenes = sorted(clip.podcast_explainer.scenes, key=lambda s: s.start)
                subs = clip.podcast_explainer.subtitles
                for idx, sc in enumerate(scenes):
                    sc_dur = sc.end - sc.start
                    if sc_dur > 8.5:
                        warnings.append(
                            f"podcast_explainer scene '{sc.kicker}' lasts {sc_dur:.1f}s (>8.5s); "
                            "aim for 4-7s per animation scene and split long explanations with a 3-4s Full Speaker breather."
                        )
                    if idx > 0:
                        gap = sc.start - scenes[idx - 1].end
                        if gap < 2.0:
                            warnings.append(
                                f"Gap before podcast_explainer scene '{sc.kicker}' is {gap:.1f}s (<2.0s); "
                                "leave 3-4s of Full Speaker between animation cutaways for natural pacing."
                            )
                    # Lead-in check: let speaker say 2-3 opening words (+0.3s to +0.5s) before canvas slides in
                    for sub in subs:
                        delta = sc.start - sub.start
                        if -0.4 <= delta < 0.25:
                            warnings.append(
                                f"podcast_explainer scene '{sc.kicker}' starts at {sc.start:.2f}s (only {delta:+.2f}s from subtitle at {sub.start:.2f}s); "
                                "delay scene.start by +0.3s to +0.5s after the sentence begins so the speaker delivers 2-3 opening words first."
                            )
                            break

        # Beat count & VO duration warnings
        if timeline.format not in (
            StoryFormat.FOCUS_TRACK,
            StoryFormat.TUNNEL_VISION,
            StoryFormat.PODCAST_EXPLAINER,
        ):
            if len(timeline.beats) < 3 or len(timeline.beats) > 6:
                warnings.append(
                    f"Beat count ({len(timeline.beats)}) is outside the recommended 3-6 beats range."
                )

            est_vo_total = sum(cls.estimate_vo_seconds(b.narration) for b in timeline.beats)
            if est_vo_total < 15.0 or est_vo_total > 55.0:
                warnings.append(
                    f"Estimated total VO duration ({est_vo_total:.1f}s) is outside the recommended 15s-55s range."
                )

        return timeline, warnings

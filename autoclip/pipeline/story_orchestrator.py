"""End-to-end pipeline orchestrator for Next-Gen AI Football Storytelling."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Optional

from autoclip.composer.timeline_composer import TimelineComposer
from autoclip.core.config import get_settings
from autoclip.core.models import HighlightCandidate, VideoMetadata
from autoclip.director.context_packager import ContextPackager
from autoclip.director.script_director import StoryDirector
from autoclip.engine.scoring import ScoringEngine
from autoclip.extractors.youtube import YouTubeExtractor
from autoclip.story.models import StoryFormat, StoryRenderResult, StoryTimeline
from autoclip.tts.synthesizer import VoiceOverSynthesizer

logger = logging.getLogger(__name__)


class StoryOrchestrator:
    """Coordinates AI Football Storytelling script generation and multi-scene FFmpeg rendering."""

    FORMAT_ALIASES: Dict[str, StoryFormat] = {
        "breakdown": StoryFormat.FOOTBALL_BREAKDOWN,
        "context": StoryFormat.CONTEXT_BEHIND_CLIP,
        "comparison": StoryFormat.FOOTBALL_COMPARISON,
        "untold": StoryFormat.UNTOLD_STORY,
        "what_if": StoryFormat.FOOTBALL_WHAT_IF,
    }

    def __init__(
        self,
        extractor: Optional[YouTubeExtractor] = None,
        scoring_engine: Optional[ScoringEngine] = None,
        composer: Optional[TimelineComposer] = None,
    ) -> None:
        self.settings = get_settings()
        self.extractor = extractor or YouTubeExtractor()
        self.scoring_engine = scoring_engine or ScoringEngine()
        self.composer = composer or TimelineComposer()

    @classmethod
    def resolve_format(cls, story_format: StoryFormat | str) -> StoryFormat:
        """Resolve a StoryFormat enum or CLI alias string to a StoryFormat."""
        if isinstance(story_format, StoryFormat):
            return story_format
        key = str(story_format).strip().lower()
        if key in cls.FORMAT_ALIASES:
            return cls.FORMAT_ALIASES[key]
        return StoryFormat(key)

    def generate_script(
        self,
        topic: str,
        story_format: StoryFormat | str,
        video_url: Optional[str] = None,
        club_focus: Optional[str] = None,
        extra_notes: Optional[str] = None,
        stats_payload: Optional[dict[str, Any]] = None,
        llm_provider: str = "auto",
        target_duration: Optional[float] = None,
        sub_lang: str = "id",
        enable_audio_analysis: bool = False,
    ) -> StoryTimeline:
        """Build a token-budgeted FactPack and generate a validated StoryTimeline."""
        fmt = self.resolve_format(story_format)
        metadata: Optional[VideoMetadata] = None
        candidates: Optional[list[HighlightCandidate]] = None

        if video_url:
            metadata = self.extractor.extract(
                video_url,
                preferred_lang=sub_lang,
                extract_audio=enable_audio_analysis,
            )
            focus_track = fmt == StoryFormat.FOCUS_TRACK
            candidates = self.scoring_engine.detect_highlights(
                metadata=metadata,
                target_count=1 if focus_track else 4,
                **({"min_duration": 5.0, "max_duration": 10.0} if focus_track else {}),
            )
            if focus_track and not candidates:
                raise ValueError("No highlight candidate found. Use a focus_track skeleton and edit its source range.")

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

        director = StoryDirector(provider=llm_provider)
        return director.generate_timeline(
            fact_pack,
            target_duration=target_duration,
        )

    def render_story(
        self,
        timeline: StoryTimeline,
        output_dir: Path | str,
        source_video_path: Optional[Path | str] = None,
        tts_provider: str = "auto",
        voice_id: Optional[str] = None,
        preset: str = "veryfast",
        video_bitrate: str = "6000k",
        enable_subtitles: bool = True,
        enable_loudnorm: bool = True,
    ) -> StoryRenderResult:
        """Synthesize VO/SFX and compose a StoryTimeline into a broadcast-ready 9:16 MP4."""
        synthesizer = VoiceOverSynthesizer(
            provider=tts_provider,
            voice_id=voice_id,
        )
        src_path = Path(source_video_path) if source_video_path is not None else None
        return self.composer.compose(
            timeline=timeline,
            output_dir=Path(output_dir),
            source_video_path=src_path,
            tts_synthesizer=synthesizer,
            preset=preset,
            video_bitrate=video_bitrate,
            enable_subtitles=enable_subtitles,
            enable_loudnorm=enable_loudnorm,
        )

    def run_story(
        self,
        topic: str,
        story_format: StoryFormat | str,
        output_dir: Path | str,
        video_url: Optional[str] = None,
        source_video_path: Optional[Path | str] = None,
        club_focus: Optional[str] = None,
        extra_notes: Optional[str] = None,
        stats_payload: Optional[dict[str, Any]] = None,
        llm_provider: str = "auto",
        tts_provider: str = "auto",
        voice_id: Optional[str] = None,
        target_duration: Optional[float] = None,
        sub_lang: str = "id",
        enable_audio_analysis: bool = False,
        preset: str = "veryfast",
        video_bitrate: str = "6000k",
        enable_subtitles: bool = True,
        enable_loudnorm: bool = True,
    ) -> StoryRenderResult:
        """Generate a StoryTimeline script and render it end-to-end."""
        if source_video_path is not None and not Path(source_video_path).is_file():
            raise ValueError(f"Local source video file not found: {source_video_path}")
        if not (video_url or "").strip() and source_video_path is None:
            raise ValueError("Original footage is required. Pass --url or --source-video.")
        if self.resolve_format(story_format) == StoryFormat.FOCUS_TRACK and not video_url:
            raise ValueError("For a local focus_track source, set the clip range with story skeleton, then use story render.")
        timeline = self.generate_script(
            topic=topic,
            story_format=story_format,
            video_url=video_url,
            club_focus=club_focus,
            extra_notes=extra_notes,
            stats_payload=stats_payload,
            llm_provider=llm_provider,
            target_duration=target_duration,
            sub_lang=sub_lang,
            enable_audio_analysis=enable_audio_analysis,
        )
        return self.render_story(
            timeline=timeline,
            output_dir=output_dir,
            source_video_path=source_video_path,
            tts_provider=tts_provider,
            voice_id=voice_id,
            preset=preset,
            video_bitrate=video_bitrate,
            enable_subtitles=enable_subtitles,
            enable_loudnorm=enable_loudnorm,
        )

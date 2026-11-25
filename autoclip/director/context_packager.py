"""Token-frugal local pre-filtering and FactPack packaging for the AI Story Director."""

from typing import Any, Dict, List, Optional

from autoclip.core.config import get_settings
from autoclip.core.models import HighlightCandidate, VideoMetadata
from autoclip.story.models import FactPack, StoryFormat


class ContextPackager:
    """Packages video metadata, candidates, and notes into a token-budgeted FactPack."""

    MAX_CANDIDATES = 4
    MAX_COMMENTS = 12
    MAX_COMMENT_CHARS = 160
    MAX_CHAPTERS = 8
    MAX_SNIPPET_CHARS = 200

    @staticmethod
    def estimate_tokens(text: str) -> int:
        """Deterministic token count estimator (~3.8 characters per token)."""
        return max(1, int(len(text) / 3.8))

    @classmethod
    def build_fact_pack(
        cls,
        topic: str,
        story_format: StoryFormat,
        metadata: Optional[VideoMetadata] = None,
        candidates: Optional[List[HighlightCandidate]] = None,
        club_focus: Optional[str] = None,
        extra_notes: Optional[str] = None,
        stats_payload: Optional[Dict[str, Any]] = None,
        max_tokens: Optional[int] = None,
    ) -> FactPack:
        """Build a pre-filtered, token-budgeted FactPack with zero LLM calls."""
        budget = max_tokens if max_tokens is not None else get_settings().max_factpack_tokens

        # 1. Top 4 candidates sorted by composite_score desc
        sorted_candidates = sorted(
            candidates or [],
            key=lambda c: c.composite_score,
            reverse=True,
        )[: cls.MAX_CANDIDATES]

        compact_candidates: List[Dict[str, Any]] = [
            {
                "start_time": round(c.start_time, 2),
                "end_time": round(c.end_time, 2),
                "duration": round(c.duration, 2),
                "score": round(c.composite_score, 4),
                "snippet": " ".join((c.transcript_snippet or "").split())[: cls.MAX_SNIPPET_CHARS],
            }
            for c in sorted_candidates
        ]

        # 2. Top 12 viewer comments sorted by like_count desc, trimmed to 160 chars
        top_comments: List[str] = []
        chapters: List[str] = []
        source_url: Optional[str] = None
        video_title: Optional[str] = None
        channel: Optional[str] = None
        video_duration = 0.0

        if metadata is not None:
            source_url = metadata.url
            video_title = metadata.title
            channel = metadata.channel
            video_duration = metadata.duration

            sorted_comments = sorted(
                metadata.comments_with_timestamps,
                key=lambda cm: cm.like_count,
                reverse=True,
            )[: cls.MAX_COMMENTS]
            top_comments = [
                " ".join(cm.text.split())[: cls.MAX_COMMENT_CHARS]
                for cm in sorted_comments
                if cm.text.strip()
            ]
            chapters = [
                " ".join(ch.title.split())
                for ch in metadata.chapters[: cls.MAX_CHAPTERS]
                if ch.title.strip()
            ]

        clean_notes = extra_notes.strip() if extra_notes and extra_notes.strip() else None

        pack = FactPack(
            topic=topic,
            format=story_format,
            club_focus=club_focus,
            source_url=source_url,
            video_title=video_title,
            channel=channel,
            video_duration=video_duration,
            candidate_clips=compact_candidates,
            top_comments=top_comments,
            chapters=chapters,
            extra_notes=clean_notes,
            stats_payload=stats_payload,
            estimated_input_tokens=0,
        )

        # 3. Enforce token budget by trimming extra_notes first, then lower-priority lists
        tokens = cls.estimate_tokens(pack.model_dump_json())
        if tokens > budget and pack.extra_notes:
            excess_chars = int((tokens - budget) * 3.8) + 24
            keep_chars = len(pack.extra_notes) - excess_chars
            if keep_chars > 20:
                pack.extra_notes = pack.extra_notes[:keep_chars].rstrip() + "..."
            else:
                pack.extra_notes = None
            tokens = cls.estimate_tokens(pack.model_dump_json())

        while tokens > budget and pack.top_comments:
            pack.top_comments.pop()
            tokens = cls.estimate_tokens(pack.model_dump_json())

        while tokens > budget and pack.chapters:
            pack.chapters.pop()
            tokens = cls.estimate_tokens(pack.model_dump_json())

        while tokens > budget and pack.candidate_clips:
            pack.candidate_clips.pop()
            tokens = cls.estimate_tokens(pack.model_dump_json())

        pack.estimated_input_tokens = cls.estimate_tokens(pack.model_dump_json())
        return pack

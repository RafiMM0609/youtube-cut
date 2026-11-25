"""YouTube metadata and multi-signal extractor using yt-dlp."""

import logging
from typing import Optional, List, Dict, Any
import yt_dlp

from autoclip.core.config import get_settings
from autoclip.core.models import (
    VideoMetadata,
    Chapter,
)
from autoclip.extractors.heatmap_extractor import HeatmapExtractor
from autoclip.extractors.comment_extractor import CommentExtractor
from autoclip.extractors.subtitle_extractor import SubtitleExtractor
from autoclip.extractors.description_extractor import DescriptionTimestampExtractor
from autoclip.extractors.audio_extractor import AudioExtractor

logger = logging.getLogger(__name__)


class YouTubeExtractor:
    """Extracts rich engagement signals and metadata without downloading full video bytes."""

    def __init__(
        self,
        extract_comments: bool = True,
        max_comments: int = 50,
        extract_audio: Optional[bool] = None,
        subtitle_extractor: Optional[SubtitleExtractor] = None,
        heatmap_extractor: Optional[HeatmapExtractor] = None,
        comment_extractor: Optional[CommentExtractor] = None,
        description_extractor: Optional[DescriptionTimestampExtractor] = None,
        audio_extractor: Optional[AudioExtractor] = None,
    ):
        self.settings = get_settings()
        self.extract_comments = extract_comments
        self.max_comments = max_comments
        self.extract_audio = (
            extract_audio if extract_audio is not None else self.settings.enable_audio_analysis
        )

        self.subtitle_extractor = subtitle_extractor or SubtitleExtractor()
        self.heatmap_extractor = heatmap_extractor or HeatmapExtractor()
        self.comment_extractor = comment_extractor or CommentExtractor()
        self.description_extractor = description_extractor or DescriptionTimestampExtractor()
        self.audio_extractor = audio_extractor or AudioExtractor()

        self._ydl_opts = {
            "skip_download": True,
            "quiet": True,
            "no_warnings": True,
            "extract_flat": False,
            "format": "all/best",
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": ["id", "en", ".*"],
            "getcomments": extract_comments,
            "max_comments": max_comments if extract_comments else 0,
            "extractor_args": {
                "youtube": {
                    "player_client": self.settings.youtube_player_clients
                }
            },
        }

    def extract(
        self,
        video_url: str,
        preferred_lang: Optional[str] = None,
        extract_audio: Optional[bool] = None,
    ) -> VideoMetadata:
        """Extracts complete metadata, heatmap, subtitles, comments, and audio excitement.

        Args:
            video_url: YouTube watch URL or Short URL.
            preferred_lang: Optional ISO language code to prioritize for subtitles (e.g. 'id', 'en').
            extract_audio: Whether to download and analyze audio stream (defaults to instance setting).

        Returns:
            Populated VideoMetadata domain model.
        """
        logger.info(f"Extracting metadata for URL: {video_url} (preferred sub lang: {preferred_lang})")

        with yt_dlp.YoutubeDL(self._ydl_opts) as ydl:
            info = ydl.extract_info(video_url, download=False)

        if not info:
            raise ValueError(f"Failed to fetch metadata from {video_url}")

        video_id = info.get("id", "")
        title = info.get("title", "Untitled")
        channel = info.get("uploader", "Unknown Channel")
        duration = float(info.get("duration", 0.0))
        view_count = info.get("view_count")
        like_count = info.get("like_count")
        thumbnail = info.get("thumbnail")
        description = info.get("description", "")

        # 1. Extract Chapters (Official Player Chapters + Description Timestamp Mining)
        chapters = self._extract_all_chapters(info, description, duration)

        # 2. Extract Heatmap via HeatmapExtractor
        heatmap_points = self.heatmap_extractor.extract(info)

        # 3. Extract Subtitles via SubtitleExtractor
        subtitles, detected_sub_lang = self.subtitle_extractor.extract(
            info=info, preferred_lang=preferred_lang
        )

        # 4. Extract Timestamped Comments via CommentExtractor
        comment_signals = self.comment_extractor.extract(info) if self.extract_comments else []

        # 5. Extract & Analyze Audio Excitement (Phase 2)
        should_extract_audio = (
            extract_audio if extract_audio is not None else self.extract_audio
        )
        audio_analysis = None
        if should_extract_audio:
            audio_analysis = self.audio_extractor.extract(video_url, video_id=video_id)

        has_audio = bool(audio_analysis and audio_analysis.is_available)

        return VideoMetadata(
            id=video_id,
            url=video_url,
            title=title,
            channel=channel,
            duration=duration,
            view_count=view_count,
            like_count=like_count,
            thumbnail_url=thumbnail,
            description=description,
            chapters=chapters,
            heatmap=heatmap_points,
            subtitles=subtitles,
            subtitle_language=detected_sub_lang,
            comments_with_timestamps=comment_signals,
            audio_analysis=audio_analysis,
            has_heatmap=len(heatmap_points) > 0,
            has_subtitles=len(subtitles) > 0,
            has_audio_analysis=has_audio,
        )

    def _extract_all_chapters(self, info: Dict[str, Any], description: str, duration: float) -> List[Chapter]:
        """Combines official YouTube chapters with creator timestamps mined from description."""
        chapters: List[Chapter] = []
        raw_chapters = info.get("chapters") or []
        for ch in raw_chapters:
            try:
                chapters.append(
                    Chapter(
                        title=ch.get("title", "Chapter"),
                        start_time=float(ch.get("start_time", 0.0)),
                        end_time=float(ch.get("end_time", 0.0)),
                    )
                )
            except (ValueError, TypeError):
                continue

        # Mine description timestamps
        desc_chapters = self.description_extractor.extract(description, video_duration=duration)
        if not chapters:
            return desc_chapters

        # Merge description chapters if not overlapping with existing official chapters
        for dc in desc_chapters:
            if not any(abs(dc.start_time - c.start_time) < 4.0 for c in chapters):
                chapters.append(dc)

        chapters.sort(key=lambda c: c.start_time)
        return chapters

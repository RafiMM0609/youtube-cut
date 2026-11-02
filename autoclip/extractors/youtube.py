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

logger = logging.getLogger(__name__)


class YouTubeExtractor:
    """Extracts rich engagement signals and metadata without downloading full video bytes."""

    def __init__(
        self,
        extract_comments: bool = True,
        max_comments: int = 50,
        subtitle_extractor: Optional[SubtitleExtractor] = None,
        heatmap_extractor: Optional[HeatmapExtractor] = None,
        comment_extractor: Optional[CommentExtractor] = None,
    ):
        self.settings = get_settings()
        self.extract_comments = extract_comments
        self.max_comments = max_comments

        self.subtitle_extractor = subtitle_extractor or SubtitleExtractor()
        self.heatmap_extractor = heatmap_extractor or HeatmapExtractor()
        self.comment_extractor = comment_extractor or CommentExtractor()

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

    def extract(self, video_url: str, preferred_lang: Optional[str] = None) -> VideoMetadata:
        """Extracts complete metadata, heatmap, subtitles, and timestamped comments.

        Args:
            video_url: YouTube watch URL or Short URL.
            preferred_lang: Optional ISO language code to prioritize for subtitles (e.g. 'id', 'en').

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

        # 1. Extract Chapters
        chapters = self._extract_chapters(info)

        # 2. Extract Heatmap via HeatmapExtractor
        heatmap_points = self.heatmap_extractor.extract(info)

        # 3. Extract Subtitles via SubtitleExtractor
        subtitles, detected_sub_lang = self.subtitle_extractor.extract(
            info=info, preferred_lang=preferred_lang
        )

        # 4. Extract Timestamped Comments via CommentExtractor
        comment_signals = self.comment_extractor.extract(info) if self.extract_comments else []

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
            has_heatmap=len(heatmap_points) > 0,
            has_subtitles=len(subtitles) > 0,
        )

    def _extract_subtitles(self, info: Dict[str, Any], preferred_lang: Optional[str] = None):
        """Delegates subtitle resolution to SubtitleExtractor for backward compatibility."""
        return self.subtitle_extractor.extract(info, preferred_lang=preferred_lang)

    @staticmethod
    def _extract_chapters(info: Dict[str, Any]) -> List[Chapter]:
        """Extracts chapter metadata from YouTube manifest."""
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
        return chapters

"""Extractor for mining chapters and highlighted timestamps from video descriptions."""

import re
import logging
from typing import List
from autoclip.core.models import Chapter

logger = logging.getLogger(__name__)


class DescriptionTimestampExtractor:
    """Mines creator-defined chapter markers and timestamps from YouTube descriptions."""

    # Matches timestamps like 01:23, 1:05:40, [02:30], (05:45)
    TIMESTAMP_REGEX = re.compile(r"(?:\[|\()?(?:(\d{1,2}):)?(\d{1,2}):(\d{2})(?:\]|\))?")

    @classmethod
    def extract(cls, description: str, video_duration: float = 0.0) -> List[Chapter]:
        """Extracts chronological chapters from the video description text.

        Args:
            description: Raw video description text.
            video_duration: Total video length in seconds for computing final chapter end.

        Returns:
            List of Chapter objects parsed from description lines.
        """
        if not description:
            return []

        raw_chapters = []
        for line in description.splitlines():
            line_str = line.strip()
            match = cls.TIMESTAMP_REGEX.search(line_str)
            if not match:
                continue

            h = int(match.group(1)) if match.group(1) else 0
            m = int(match.group(2))
            s = int(match.group(3))
            start_sec = float((h * 3600) + (m * 60) + s)

            # Strip the timestamp itself, brackets, colons, and leading dashes to get chapter title
            title = cls.TIMESTAMP_REGEX.sub("", line_str).strip(" -:[]()|")
            if not title:
                title = f"Part @ {int(start_sec // 60):02d}:{int(start_sec % 60):02d}"

            raw_chapters.append((start_sec, title))

        if not raw_chapters:
            return []

        # Sort chronologically
        raw_chapters.sort(key=lambda x: x[0])

        # Remove duplicate timestamps that occur within 3 seconds of each other
        unique_chapters = []
        for start_sec, title in raw_chapters:
            if not unique_chapters or (start_sec - unique_chapters[-1][0]) > 3.0:
                unique_chapters.append((start_sec, title))

        chapters: List[Chapter] = []
        n = len(unique_chapters)
        for i in range(n):
            start_sec, title = unique_chapters[i]
            if i < n - 1:
                end_sec = unique_chapters[i + 1][0]
            else:
                end_sec = max(start_sec + 60.0, video_duration if video_duration > 0 else start_sec + 60.0)

            chapters.append(
                Chapter(
                    title=title[:60],
                    start_time=round(start_sec, 2),
                    end_time=round(end_sec, 2),
                )
            )

        return chapters

"""Viewer comment timestamp miner for social engagement signals."""

import re
import logging
from typing import List, Dict, Any
from autoclip.core.models import CommentSignal

logger = logging.getLogger(__name__)


class CommentExtractor:
    """Mines timestamped moments and praise from YouTube comments."""

    # Matches timestamps like 02:30, 1:04:20, or 00:45
    TIME_PATTERN = re.compile(r"\b(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\b")

    @classmethod
    def extract(cls, info: Dict[str, Any]) -> List[CommentSignal]:
        """Extracts comment signals containing timestamps with like weighting.

        Args:
            info: Extracted yt-dlp video info dictionary.

        Returns:
            List of CommentSignal models.
        """
        comments = info.get("comments") or []
        signals: List[CommentSignal] = []

        for c in comments:
            text = c.get("text", "")
            matches = list(cls.TIME_PATTERN.finditer(text))
            if not matches:
                continue

            author = c.get("author", "Anonymous")
            likes = int(c.get("like_count") or 0)

            for m in matches:
                hours = int(m.group(1)) if m.group(1) else 0
                minutes = int(m.group(2))
                seconds = int(m.group(3))
                total_sec = (hours * 3600) + (minutes * 60) + seconds

                signals.append(
                    CommentSignal(
                        author=author,
                        text=text.strip(),
                        timestamp_seconds=float(total_sec),
                        like_count=likes,
                    )
                )

        return signals

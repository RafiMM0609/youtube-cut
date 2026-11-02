"""Aligns clip boundaries to natural speech sentences and pauses."""

from typing import List, Tuple, Optional
from autoclip.core.models import SubtitleSegment


class SentenceSnapper:
    """Snaps raw audio/video timestamps to complete spoken sentence boundaries."""

    @staticmethod
    def snap(
        raw_start: float,
        raw_end: float,
        subtitles: List[SubtitleSegment],
        min_duration: float = 25.0,
        max_duration: float = 60.0,
        video_duration: float = 0.0,
    ) -> Tuple[float, float, str]:
        """Aligns raw start/end times with subtitle sentence boundaries.

        Args:
            raw_start: Initial start time in seconds.
            raw_end: Initial end time in seconds.
            subtitles: Chronological subtitle segments.
            min_duration: Minimum clip duration in seconds.
            max_duration: Maximum clip duration in seconds.
            video_duration: Total video length in seconds.

        Returns:
            Tuple of (snapped_start, snapped_end, aggregated_transcript_text).
        """
        if not subtitles:
            # If no subtitles exist, fallback to clamped raw boundaries
            start = max(0.0, raw_start)
            end = min(video_duration if video_duration > 0 else raw_end, raw_end)
            if (end - start) < min_duration:
                end = min(video_duration, start + min_duration) if video_duration > 0 else start + min_duration
            if (end - start) > max_duration:
                end = start + max_duration
            return round(start, 2), round(end, 2), ""

        # 1. Find the subtitle closest to raw_start
        # Look for sentence beginnings (preceded by punctuation or pause > 0.5s)
        best_start = raw_start
        for i, sub in enumerate(subtitles):
            if sub.start_time <= raw_start <= sub.end_time:
                # Inside a subtitle: look at previous segment
                if i > 0 and (subtitles[i].start_time - subtitles[i - 1].end_time > 0.5):
                    best_start = sub.start_time
                elif i > 0 and any(subtitles[i - 1].text.rstrip().endswith(p) for p in [".", "!", "?", "...", "wkwk"]):
                    best_start = sub.start_time
                else:
                    best_start = sub.start_time
                break
            elif sub.start_time > raw_start:
                best_start = sub.start_time
                break

        # 2. Find natural end point
        # Target end around best_start + desired duration
        target_end = best_start + (raw_end - raw_start)
        best_end = target_end

        candidate_ends = [
            sub for sub in subtitles
            if best_start + min_duration <= sub.end_time <= best_start + max_duration
        ]

        if candidate_ends:
            # Prefer segment ending with terminal punctuation
            punctuated = [
                sub for sub in candidate_ends
                if any(sub.text.rstrip().endswith(p) for p in [".", "!", "?", "..."])
            ]
            if punctuated:
                best_end = punctuated[-1].end_time
            else:
                best_end = candidate_ends[-1].end_time
        else:
            # If none fell into the perfect range, clamp within max_duration
            best_end = min(best_start + max_duration, video_duration if video_duration > 0 else best_start + max_duration)

        # Ensure bounds
        duration = best_end - best_start
        if duration < min_duration:
            best_end = min(video_duration if video_duration > 0 else best_start + min_duration, best_start + min_duration)
        elif duration > max_duration:
            best_end = best_start + max_duration

        best_start = max(0.0, best_start)
        if video_duration > 0 and best_end > video_duration:
            best_end = video_duration

        # 3. Aggregate transcript snippet
        snippet_words = [
            sub.text for sub in subtitles
            if sub.end_time >= best_start and sub.start_time <= best_end
        ]
        snippet_text = " ".join(snippet_words).strip()

        return round(best_start, 2), round(best_end, 2), snippet_text

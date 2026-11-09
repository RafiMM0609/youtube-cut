"""Aligns clip boundaries to natural speech sentences and pauses."""

from typing import List, Tuple

from autoclip.core.models import SubtitleSegment


class SentenceSnapper:
    """Snaps raw audio/video timestamps to complete spoken sentence boundaries.

    The goal is to keep the reported highlight *inside* the clip while padding it
    only as far as the target duration requires. Selecting the farthest available
    boundary (the previous behaviour) inflated every clip toward ``max_duration``
    and buried short highlights in filler.
    """

    #: Minimum silent gap that marks a credible sentence onset.
    CREDIBLE_PAUSE_SECONDS: float = 0.5

    #: Caption endings that read as a completed thought.
    TERMINAL_PUNCTUATION: Tuple[str, ...] = (".", "!", "?", "...", "wkwk", "wkwkwk")

    #: Two end boundaries within this many seconds of each other count as a tie,
    #: which punctuation then breaks.
    END_TIE_TOLERANCE_SECONDS: float = 2.0

    #: Don't drag the start further than this to reach a caption onset. Without a
    #: bound, sparse captions (gaps of minutes in gameplay) would teleport the
    #: clip to an unrelated part of the video.
    MAX_START_SNAP_SECONDS: float = 20.0

    @classmethod
    def _ends_thought(cls, text: str) -> bool:
        """True when the caption text reads as a finished sentence."""
        stripped = (text or "").rstrip()
        return any(stripped.endswith(p) for p in cls.TERMINAL_PUNCTUATION)

    @classmethod
    def _is_credible_onset(cls, index: int, subtitles: List[SubtitleSegment]) -> bool:
        """True when caption ``index`` plausibly starts a fresh sentence.

        A credible onset follows either a real pause or a completed sentence, so
        cutting there does not open mid-clause.
        """
        if index == 0:
            return True
        gap = subtitles[index].start_time - subtitles[index - 1].end_time
        return gap > cls.CREDIBLE_PAUSE_SECONDS or cls._ends_thought(subtitles[index - 1].text)

    @classmethod
    def _choose_start(cls, ideal_start: float, subtitles: List[SubtitleSegment]) -> float:
        """Picks the credible onset nearest the ideal start, else any nearest onset.

        Snap distance is capped: sparse captions must not relocate the clip far
        from where the signal actually pointed.
        """
        credible = [
            sub.start_time
            for i, sub in enumerate(subtitles)
            if cls._is_credible_onset(i, subtitles)
        ]
        pool = credible or [sub.start_time for sub in subtitles]
        best = min(pool, key=lambda t: abs(t - ideal_start))

        if abs(best - ideal_start) > cls.MAX_START_SNAP_SECONDS:
            return ideal_start
        return best

    @classmethod
    def _choose_end(
        cls,
        target_end: float,
        best_start: float,
        subtitles: List[SubtitleSegment],
        min_duration: float,
        max_duration: float,
        video_duration: float,
    ) -> float:
        """Picks the boundary closest to the target end, not the farthest available."""
        lower = best_start + min_duration
        upper = best_start + max_duration

        candidate_ends = [sub for sub in subtitles if lower <= sub.end_time <= upper]
        if not candidate_ends:
            end = min(max(target_end, lower), upper)
            return min(end, video_duration) if video_duration > 0 else end

        nearest = min(candidate_ends, key=lambda s: abs(s.end_time - target_end))
        if cls._ends_thought(nearest.text):
            return nearest.end_time

        # Nearest boundary is mid-thought: accept a punctuated one instead only
        # when it is effectively as close.
        punctuated = [sub for sub in candidate_ends if cls._ends_thought(sub.text)]
        if not punctuated:
            return nearest.end_time

        nearest_dist = abs(nearest.end_time - target_end)
        tied = [
            sub for sub in punctuated
            if abs(sub.end_time - target_end) <= nearest_dist + cls.END_TIE_TOLERANCE_SECONDS
        ]
        if tied:
            return min(tied, key=lambda s: abs(s.end_time - target_end)).end_time
        return nearest.end_time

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

        The raw window's *midpoint and duration* are preserved: the window is
        re-centred on the nearest credible onset, then extended to the boundary
        closest to that target duration. Bounds are then clamped to
        ``[min_duration, max_duration]`` and to the video length.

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
        if min_duration > max_duration:
            min_duration, max_duration = max_duration, min_duration

        # Target duration comes from the requested window, clamped to policy.
        requested_duration = raw_end - raw_start
        if requested_duration <= 0:
            requested_duration = min_duration
        target_duration = max(min_duration, min(max_duration, requested_duration))

        if not subtitles:
            # No captions: clamp the raw boundaries, as before.
            start = max(0.0, raw_start)
            end = raw_end
            if (end - start) < min_duration:
                end = start + min_duration
            if (end - start) > max_duration:
                end = start + max_duration
            if video_duration > 0:
                end = min(end, video_duration)
            return round(start, 2), round(end, 2), ""

        midpoint = (raw_start + raw_end) / 2.0
        ideal_start = max(0.0, midpoint - (target_duration / 2.0))

        best_start = SentenceSnapper._choose_start(ideal_start, subtitles)
        best_end = SentenceSnapper._choose_end(
            target_end=best_start + target_duration,
            best_start=best_start,
            subtitles=subtitles,
            min_duration=min_duration,
            max_duration=max_duration,
            video_duration=video_duration,
        )

        # Final bounds enforcement.
        best_start = max(0.0, best_start)
        best_end = max(best_end, best_start + min_duration)
        best_end = min(best_end, best_start + max_duration)
        if video_duration > 0:
            best_end = min(best_end, video_duration)
            if (best_end - best_start) < min_duration:
                best_start = max(0.0, best_end - min_duration)

        # Aggregate transcript snippet.
        snippet_words = [
            sub.text for sub in subtitles
            if sub.end_time >= best_start and sub.start_time <= best_end
        ]
        snippet_text = " ".join(snippet_words).strip()

        return round(best_start, 2), round(best_end, 2), snippet_text

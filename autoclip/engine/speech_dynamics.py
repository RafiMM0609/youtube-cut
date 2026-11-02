"""Analyzes speech pacing, words-per-minute (WPM), and spoken dynamics."""

from typing import List
from autoclip.core.models import SubtitleSegment


class SpeechDynamicsAnalyzer:
    """Evaluates speech velocity and verbal excitement to identify high-retention segments."""

    @staticmethod
    def calculate_wpm(start_time: float, end_time: float, subtitles: List[SubtitleSegment]) -> float:
        """Calculates Words Per Minute (WPM) for a specific time window.

        Args:
            start_time: Window start offset in seconds.
            end_time: Window end offset in seconds.
            subtitles: Chronological subtitle segments.

        Returns:
            Calculated WPM as a float.
        """
        duration = end_time - start_time
        if duration <= 0 or not subtitles:
            return 0.0

        # Filter subtitle segments that overlap with the target time window
        relevant = [
            s for s in subtitles
            if s.end_time > start_time and s.start_time < end_time
        ]
        if not relevant:
            return 0.0

        total_words = sum(len(s.text.split()) for s in relevant)
        duration_minutes = duration / 60.0
        return total_words / duration_minutes

    @classmethod
    def score_speech_dynamics(
        cls,
        start_time: float,
        end_time: float,
        subtitles: List[SubtitleSegment],
    ) -> float:
        """Computes a normalized engagement score (0.0 to 1.0) based on speech dynamics.

        Pacing rationale:
            - < 80 WPM: Monotonous, sluggish delivery (0.20 - 0.50)
            - 80 - 130 WPM: Steady conversational delivery (0.50 - 0.75)
            - 130 - 190 WPM: High-energy, punchy viral pacing (0.75 - 1.00)
            - > 220 WPM: Hyper-fast delivery, slight clamp (0.75 - 0.85)

        Returns:
            Normalized speech dynamic score between 0.0 and 1.0.
        """
        wpm = cls.calculate_wpm(start_time, end_time, subtitles)
        if wpm <= 0:
            return 0.20  # Neutral fallback for segments without speech

        if wpm < 80.0:
            return round(0.20 + (wpm / 80.0) * 0.30, 3)
        elif wpm <= 180.0:
            return round(0.50 + ((wpm - 80.0) / 100.0) * 0.50, 3)
        elif wpm <= 240.0:
            return round(1.00 - ((wpm - 180.0) / 60.0) * 0.20, 3)
        else:
            return 0.750

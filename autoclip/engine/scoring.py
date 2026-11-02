"""Multi-factor highlight detection and candidate ranking engine."""

import math
import logging
from typing import List, Optional

from autoclip.core.config import get_settings
from autoclip.core.models import (
    VideoMetadata,
    HighlightCandidate,
    ScoreBreakdown,
)
from autoclip.engine.signal_processing import moving_average, find_peaks
from autoclip.engine.sentence_snapper import SentenceSnapper
from autoclip.engine.hook_detector import HookDetector
from autoclip.engine.speech_dynamics import SpeechDynamicsAnalyzer
from autoclip.engine.deduplicator import suppress_overlapping_candidates

logger = logging.getLogger(__name__)


class ScoringEngine:
    """Engine for ranking highlight segments using multi-modal engagement signals."""

    def __init__(
        self,
        weight_heatmap: Optional[float] = None,
        weight_comment: Optional[float] = None,
        weight_transcript: Optional[float] = None,
        weight_chapter: Optional[float] = None,
        weight_speech: Optional[float] = None,
        hook_detector: Optional[HookDetector] = None,
        speech_analyzer: Optional[SpeechDynamicsAnalyzer] = None,
    ):
        settings = get_settings()
        self.w_heat = weight_heatmap if weight_heatmap is not None else settings.weight_heatmap
        self.w_comm = weight_comment if weight_comment is not None else settings.weight_comment
        self.w_trans = weight_transcript if weight_transcript is not None else settings.weight_transcript
        self.w_chap = weight_chapter if weight_chapter is not None else settings.weight_chapter
        self.w_speech = weight_speech if weight_speech is not None else settings.weight_speech
        self.hook_detector = hook_detector or HookDetector()
        self.speech_analyzer = speech_analyzer or SpeechDynamicsAnalyzer()

    def detect_highlights(
        self,
        metadata: VideoMetadata,
        target_count: int = 3,
        min_duration: float = 25.0,
        max_duration: float = 60.0,
    ) -> List[HighlightCandidate]:
        """Runs multi-signal scoring and returns top non-overlapping highlight candidates."""
        logger.info(f"Analyzing highlights for: {metadata.title} ({metadata.duration:.1f}s)")

        if metadata.has_heatmap:
            candidates = self._score_from_heatmap(metadata, min_duration, max_duration)
        else:
            logger.info("No heatmap available; falling back to comments, chapters, and transcript")
            candidates = self._score_from_alternative_signals(metadata, min_duration, max_duration)

        # Sort by composite score descending
        candidates.sort(key=lambda c: c.composite_score, reverse=True)

        # Non-maximum suppression to eliminate overlapping clips
        return suppress_overlapping_candidates(
            candidates=candidates,
            target_count=target_count,
            max_overlap_seconds=5.0,
        )

    def _score_from_heatmap(
        self,
        metadata: VideoMetadata,
        min_duration: float,
        max_duration: float,
    ) -> List[HighlightCandidate]:
        """Extracts peak candidates from YouTube's most replayed heatmap curve."""
        raw_values = [p.value for p in metadata.heatmap]
        smoothed = moving_average(raw_values, window_size=3)
        peak_indices = find_peaks(smoothed, min_prominence=0.04, min_distance=2, threshold=0.10)

        candidates: List[HighlightCandidate] = []

        for idx in peak_indices:
            pt = metadata.heatmap[idx]
            peak_time = (pt.start_time + pt.end_time) / 2.0

            neighbor_pts = metadata.heatmap[max(0, idx - 1): min(len(metadata.heatmap), idx + 2)]
            peak_intensity = max(p.value for p in neighbor_pts)

            # Center default window around peak
            half_dur = (min_duration + max_duration) / 4.0
            raw_start = max(0.0, peak_time - half_dur)
            raw_end = raw_start + (min_duration + max_duration) / 2.0

            # Snap to sentence boundaries
            snapped_start, snapped_end, snippet = SentenceSnapper.snap(
                raw_start=raw_start,
                raw_end=raw_end,
                subtitles=metadata.subtitles,
                min_duration=min_duration,
                max_duration=max_duration,
                video_duration=metadata.duration,
            )

            # Calculate individual sub-scores
            heat_score = min(1.0, peak_intensity * 1.2)
            comm_score = self._compute_comment_score(snapped_start, snapped_end, metadata)
            trans_score = self.hook_detector.score_transcript(snippet)
            chap_score = self._compute_chapter_score(snapped_start, snapped_end, metadata)
            speech_score = self.speech_analyzer.score_speech_dynamics(snapped_start, snapped_end, metadata.subtitles)

            composite = (
                (self.w_heat * heat_score) +
                (self.w_comm * comm_score) +
                (self.w_trans * trans_score) +
                (self.w_chap * chap_score) +
                (self.w_speech * speech_score)
            )

            tier = "HIGH" if composite >= 0.70 else ("MEDIUM" if composite >= 0.45 else "LOW")

            candidates.append(
                HighlightCandidate(
                    id=f"clip_{int(snapped_start)}_{int(snapped_end)}",
                    start_time=snapped_start,
                    end_time=snapped_end,
                    duration=round(snapped_end - snapped_start, 2),
                    composite_score=round(composite, 3),
                    breakdown=ScoreBreakdown(
                        heatmap_score=round(heat_score, 3),
                        comment_score=round(comm_score, 3),
                        transcript_score=round(trans_score, 3),
                        chapter_score=round(chap_score, 3),
                        speech_score=round(speech_score, 3),
                    ),
                    label=f"Highlight @ {int(snapped_start // 60):02d}:{int(snapped_start % 60):02d}",
                    transcript_snippet=snippet[:180] + ("..." if len(snippet) > 180 else "") if snippet else None,
                    confidence_tier=tier,
                )
            )

        return candidates

    def _score_from_alternative_signals(
        self,
        metadata: VideoMetadata,
        min_duration: float,
        max_duration: float,
    ) -> List[HighlightCandidate]:
        """Fallback scoring using comments, chapters, and transcript density."""
        candidates: List[HighlightCandidate] = []

        # 1. Use comment timestamps if available
        for cs in metadata.comments_with_timestamps:
            raw_start = max(0.0, cs.timestamp_seconds - 5.0)
            raw_end = raw_start + ((min_duration + max_duration) / 2.0)

            snapped_start, snapped_end, snippet = SentenceSnapper.snap(
                raw_start, raw_end, metadata.subtitles, min_duration, max_duration, metadata.duration
            )

            comm_score = min(1.0, 0.4 + (math.log1p(cs.like_count) * 0.1))
            trans_score = self.hook_detector.score_transcript(snippet)
            chap_score = self._compute_chapter_score(snapped_start, snapped_end, metadata)
            speech_score = self.speech_analyzer.score_speech_dynamics(snapped_start, snapped_end, metadata.subtitles)

            composite = (comm_score * 0.40) + (speech_score * 0.25) + (trans_score * 0.20) + (chap_score * 0.15)
            tier = "HIGH" if composite >= 0.60 else "MEDIUM"

            candidates.append(
                HighlightCandidate(
                    id=f"clip_comm_{int(snapped_start)}",
                    start_time=snapped_start,
                    end_time=snapped_end,
                    duration=round(snapped_end - snapped_start, 2),
                    composite_score=round(composite, 3),
                    breakdown=ScoreBreakdown(
                        heatmap_score=0.0,
                        comment_score=round(comm_score, 3),
                        transcript_score=round(trans_score, 3),
                        chapter_score=round(chap_score, 3),
                        speech_score=round(speech_score, 3),
                    ),
                    label=f"Viewer Tagged: {cs.author[:20]}",
                    transcript_snippet=snippet[:180] if snippet else None,
                    confidence_tier=tier,
                )
            )

        # 2. If still empty, use chapters or time slicing
        if not candidates and metadata.chapters:
            for ch in metadata.chapters:
                snapped_start, snapped_end, snippet = SentenceSnapper.snap(
                    ch.start_time, ch.start_time + 45.0, metadata.subtitles, min_duration, max_duration, metadata.duration
                )
                speech_score = self.speech_analyzer.score_speech_dynamics(snapped_start, snapped_end, metadata.subtitles)
                trans_score = self.hook_detector.score_transcript(snippet)
                composite = (0.8 * 0.50) + (speech_score * 0.30) + (trans_score * 0.20)
                candidates.append(
                    HighlightCandidate(
                        id=f"clip_chap_{int(snapped_start)}",
                        start_time=snapped_start,
                        end_time=snapped_end,
                        duration=round(snapped_end - snapped_start, 2),
                        composite_score=round(composite, 3),
                        breakdown=ScoreBreakdown(
                            chapter_score=0.8,
                            speech_score=round(speech_score, 3),
                            transcript_score=round(trans_score, 3),
                        ),
                        label=f"Chapter: {ch.title[:30]}",
                        transcript_snippet=snippet[:180] if snippet else None,
                        confidence_tier="MEDIUM",
                    )
                )

        return candidates

    @staticmethod
    def _compute_comment_score(start: float, end: float, metadata: VideoMetadata) -> float:
        """Calculates comment endorsement score for a given time window."""
        score = 0.0
        for cs in metadata.comments_with_timestamps:
            if start <= cs.timestamp_seconds <= end:
                score += 0.3 + (0.15 * math.log1p(cs.like_count))
        return min(1.0, score)

    @staticmethod
    def _compute_chapter_score(start: float, end: float, metadata: VideoMetadata) -> float:
        """Gives a bonus if the clip aligns with the start of an identified chapter."""
        for ch in metadata.chapters:
            if abs(start - ch.start_time) < 8.0:
                return 0.8
        return 0.1

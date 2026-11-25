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
from autoclip.engine.signal_processing import moving_average, find_peaks, calculate_time_scaled_params
from autoclip.engine.sentence_snapper import SentenceSnapper
from autoclip.engine.hook_detector import HookDetector
from autoclip.engine.speech_dynamics import SpeechDynamicsAnalyzer
from autoclip.engine.audio_analyzer import AudioExcitementAnalyzer
from autoclip.engine.deduplicator import suppress_overlapping_candidates
from autoclip.engine.heatmap_analyzer import HeatmapAnalyzer, HeatmapVerdict

logger = logging.getLogger(__name__)


class ScoringEngine:
    """Engine for ranking highlight segments using multi-modal engagement signals."""

    def __init__(
        self,
        weight_heatmap: Optional[float] = None,
        weight_audio: Optional[float] = None,
        weight_comment: Optional[float] = None,
        weight_transcript: Optional[float] = None,
        weight_chapter: Optional[float] = None,
        weight_speech: Optional[float] = None,
        hook_detector: Optional[HookDetector] = None,
        speech_analyzer: Optional[SpeechDynamicsAnalyzer] = None,
        audio_analyzer: Optional[AudioExcitementAnalyzer] = None,
    ):
        settings = get_settings()
        self.w_heat = weight_heatmap if weight_heatmap is not None else settings.weight_heatmap
        self.w_audio = weight_audio if weight_audio is not None else settings.weight_audio
        self.w_comm = weight_comment if weight_comment is not None else settings.weight_comment
        self.w_trans = weight_transcript if weight_transcript is not None else settings.weight_transcript
        self.w_chap = weight_chapter if weight_chapter is not None else settings.weight_chapter
        self.w_speech = weight_speech if weight_speech is not None else settings.weight_speech
        self.hook_detector = hook_detector or HookDetector()
        self.speech_analyzer = speech_analyzer or SpeechDynamicsAnalyzer()
        self.audio_analyzer = audio_analyzer or AudioExcitementAnalyzer()
        self.heatmap_analyzer = HeatmapAnalyzer()
        self._settings = settings
        #: Verdict from the most recent detection run, for observability.
        self.last_heatmap_verdict: Optional[HeatmapVerdict] = None

    def _get_effective_weights(self, has_audio: bool) -> dict:
        """Returns normalized weights. When audio is unavailable, its weight is redistributed pro-rata."""
        if has_audio and self.w_audio > 0:
            total = (
                self.w_audio
                + self.w_heat
                + self.w_trans
                + self.w_comm
                + self.w_speech
                + self.w_chap
            )
            total = total if total > 0 else 1.0
            return {
                "audio": self.w_audio / total,
                "heat": self.w_heat / total,
                "trans": self.w_trans / total,
                "comm": self.w_comm / total,
                "speech": self.w_speech / total,
                "chap": self.w_chap / total,
            }
        else:
            # Pro-rata redistribution of audio weight across remaining signals
            rem_sum = (
                self.w_heat
                + self.w_trans
                + self.w_comm
                + self.w_speech
                + self.w_chap
            )
            rem_sum = rem_sum if rem_sum > 0 else 1.0
            return {
                "audio": 0.0,
                "heat": self.w_heat / rem_sum,
                "trans": self.w_trans / rem_sum,
                "comm": self.w_comm / rem_sum,
                "speech": self.w_speech / rem_sum,
                "chap": self.w_chap / rem_sum,
            }

    def _heatmap_is_usable(self, metadata: VideoMetadata) -> bool:
        """True when a heatmap exists *and* its curve carries real peaks."""
        if not metadata.has_heatmap:
            self.last_heatmap_verdict = None
            return False

        verdict = self.heatmap_analyzer.analyze(
            heatmap=metadata.heatmap,
            video_duration=metadata.duration,
            min_dynamic_range=self._settings.heatmap_flat_min_dynamic_range,
            min_prominence_ratio=self._settings.heatmap_flat_min_prominence_ratio,
        )
        self.last_heatmap_verdict = verdict

        if verdict.is_flat:
            logger.info(
                "Heatmap present but flat (%s); falling back to alternative signals",
                "; ".join(verdict.reasons) or "no stand-out peak",
            )
        return not verdict.is_flat

    def detect_highlights(
        self,
        metadata: VideoMetadata,
        target_count: int = 3,
        min_duration: Optional[float] = None,
        max_duration: Optional[float] = None,
    ) -> List[HighlightCandidate]:
        """Runs multi-signal scoring and returns top non-overlapping highlight candidates."""
        if min_duration is None:
            min_duration = self._settings.default_min_duration
        if max_duration is None:
            max_duration = self._settings.default_max_duration
        if min_duration > max_duration:
            min_duration, max_duration = max_duration, min_duration
        logger.info(f"Analyzing highlights for: {metadata.title} ({metadata.duration:.1f}s)")

        if self._heatmap_is_usable(metadata):
            candidates = self._score_from_heatmap(metadata, min_duration, max_duration)
        else:
            logger.info("No usable heatmap; falling back to comments, chapters, and transcript")
            candidates = self._score_from_alternative_signals(metadata, min_duration, max_duration)

        # A flat heatmap can leave every alternative signal empty. Returning
        # nothing would silently break a fire-and-forget batch, so space clips
        # evenly across the video as a last resort.
        if not candidates and metadata.duration > 0:
            logger.info("No signal-based candidates; falling back to even time slicing")
            candidates = self._score_from_time_slicing(
                metadata, target_count, min_duration, max_duration
            )

        # Sort by composite score descending
        candidates.sort(key=lambda c: c.composite_score, reverse=True)

        # Non-maximum suppression to eliminate overlapping clips
        return suppress_overlapping_candidates(
            candidates=candidates,
            target_count=target_count,
            max_overlap_seconds=5.0,
            min_separation_seconds=self._settings.min_separation_seconds,
        )

    def _score_from_heatmap(
        self,
        metadata: VideoMetadata,
        min_duration: float,
        max_duration: float,
    ) -> List[HighlightCandidate]:
        """Extracts peak candidates from YouTube's most replayed heatmap curve."""
        raw_values = [p.value for p in metadata.heatmap]
        dynamic_range = max(raw_values) - min(raw_values) if raw_values else 0.0

        # Phase 1: Time-based parameter scaling
        scaled_params = calculate_time_scaled_params(
            video_duration=metadata.duration,
            bucket_count=len(metadata.heatmap),
            dynamic_range=dynamic_range,
            target_smoothing_seconds=self._settings.peak_smoothing_seconds,
            target_min_distance_seconds=self._settings.peak_min_distance_seconds,
            prominence_ratio=self._settings.peak_prominence_ratio,
            min_threshold=self._settings.peak_min_threshold,
        )
        smoothed = moving_average(raw_values, window_size=scaled_params["window_size"])
        peak_indices = find_peaks(
            smoothed,
            min_prominence=scaled_params["min_prominence"],
            min_distance=scaled_params["min_distance"],
            threshold=scaled_params["threshold"],
        )

        has_audio = bool(
            metadata.has_audio_analysis and metadata.audio_analysis and metadata.audio_analysis.is_available
        )
        weights = self._get_effective_weights(has_audio)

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
            audio_score = (
                self.audio_analyzer.score_window(snapped_start, snapped_end, metadata.audio_analysis)
                if has_audio and metadata.audio_analysis
                else 0.0
            )
            comm_score = self._compute_comment_score(snapped_start, snapped_end, metadata)
            trans_score = self.hook_detector.score_transcript(snippet)
            chap_score = self._compute_chapter_score(snapped_start, snapped_end, metadata)
            speech_score = self.speech_analyzer.score_speech_dynamics(snapped_start, snapped_end, metadata.subtitles)

            composite = (
                (weights["heat"] * heat_score)
                + (weights["audio"] * audio_score)
                + (weights["comm"] * comm_score)
                + (weights["trans"] * trans_score)
                + (weights["chap"] * chap_score)
                + (weights["speech"] * speech_score)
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
                        audio_score=round(audio_score, 3),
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
        """Fallback scoring using audio peaks, comments, chapters, and transcript density."""
        candidates: List[HighlightCandidate] = []
        has_audio = bool(
            metadata.has_audio_analysis and metadata.audio_analysis and metadata.audio_analysis.is_available
        )

        # 1. Architectural inversion: if audio is available, audio excitation peaks lead the alternative signal path
        if has_audio and metadata.audio_analysis:
            audio_peaks = self.audio_analyzer.find_audio_peaks(
                metadata.audio_analysis,
                min_distance_seconds=self._settings.peak_min_distance_seconds,
            )
            half_dur = (min_duration + max_duration) / 4.0
            for peak_time in audio_peaks:
                raw_start = max(0.0, peak_time - half_dur)
                raw_end = raw_start + (min_duration + max_duration) / 2.0
                snapped_start, snapped_end, snippet = SentenceSnapper.snap(
                    raw_start, raw_end, metadata.subtitles, min_duration, max_duration, metadata.duration
                )
                audio_score = self.audio_analyzer.score_window(snapped_start, snapped_end, metadata.audio_analysis)
                comm_score = self._compute_comment_score(snapped_start, snapped_end, metadata)
                trans_score = self.hook_detector.score_transcript(snippet)
                chap_score = self._compute_chapter_score(snapped_start, snapped_end, metadata)
                speech_score = self.speech_analyzer.score_speech_dynamics(snapped_start, snapped_end, metadata.subtitles)

                composite = (
                    (0.40 * audio_score)
                    + (0.20 * comm_score)
                    + (0.15 * trans_score)
                    + (0.15 * speech_score)
                    + (0.10 * chap_score)
                )
                tier = "HIGH" if composite >= 0.65 else ("MEDIUM" if composite >= 0.45 else "LOW")
                candidates.append(
                    HighlightCandidate(
                        id=f"clip_audio_{int(snapped_start)}",
                        start_time=snapped_start,
                        end_time=snapped_end,
                        duration=round(snapped_end - snapped_start, 2),
                        composite_score=round(composite, 3),
                        breakdown=ScoreBreakdown(
                            heatmap_score=0.0,
                            audio_score=round(audio_score, 3),
                            comment_score=round(comm_score, 3),
                            transcript_score=round(trans_score, 3),
                            chapter_score=round(chap_score, 3),
                            speech_score=round(speech_score, 3),
                        ),
                        label=f"Audio Peak @ {int(snapped_start // 60):02d}:{int(snapped_start % 60):02d}",
                        transcript_snippet=snippet[:180] + ("..." if len(snippet) > 180 else "") if snippet else None,
                        confidence_tier=tier,
                    )
                )

        # 2. Use comment timestamps if available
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
            audio_score = (
                self.audio_analyzer.score_window(snapped_start, snapped_end, metadata.audio_analysis)
                if has_audio and metadata.audio_analysis
                else 0.0
            )

            if has_audio:
                composite = (
                    (0.30 * audio_score)
                    + (0.30 * comm_score)
                    + (0.20 * speech_score)
                    + (0.10 * trans_score)
                    + (0.10 * chap_score)
                )
            else:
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
                        audio_score=round(audio_score, 3),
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

        # 3. If still empty, use chapters or time slicing
        if not candidates and metadata.chapters:
            for ch in metadata.chapters:
                snapped_start, snapped_end, snippet = SentenceSnapper.snap(
                    ch.start_time, ch.start_time + 45.0, metadata.subtitles, min_duration, max_duration, metadata.duration
                )
                speech_score = self.speech_analyzer.score_speech_dynamics(snapped_start, snapped_end, metadata.subtitles)
                trans_score = self.hook_detector.score_transcript(snippet)
                audio_score = (
                    self.audio_analyzer.score_window(snapped_start, snapped_end, metadata.audio_analysis)
                    if has_audio and metadata.audio_analysis
                    else 0.0
                )
                if has_audio:
                    composite = (0.40 * 0.8) + (0.30 * audio_score) + (0.15 * speech_score) + (0.15 * trans_score)
                else:
                    composite = (0.8 * 0.50) + (speech_score * 0.30) + (trans_score * 0.20)
                candidates.append(
                    HighlightCandidate(
                        id=f"clip_chap_{int(snapped_start)}",
                        start_time=snapped_start,
                        end_time=snapped_end,
                        duration=round(snapped_end - snapped_start, 2),
                        composite_score=round(composite, 3),
                        breakdown=ScoreBreakdown(
                            heatmap_score=0.0,
                            audio_score=round(audio_score, 3),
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

    def _score_from_time_slicing(
        self,
        metadata: VideoMetadata,
        target_count: int,
        min_duration: float,
        max_duration: float,
    ) -> List[HighlightCandidate]:
        """Last-resort even spacing across the video when no signal yields a peak."""
        duration = metadata.duration
        if duration <= 0 or target_count <= 0:
            return []

        clip_len = min(max_duration, max(min_duration, (min_duration + max_duration) / 2.0))
        if clip_len >= duration:
            slots = 1
        else:
            slots = min(target_count, max(1, int(duration // clip_len)))

        has_audio = bool(
            metadata.has_audio_analysis and metadata.audio_analysis and metadata.audio_analysis.is_available
        )

        candidates: List[HighlightCandidate] = []
        for i in range(slots):
            # Centre each slot within its slice so clips do not hug the edges.
            centre = ((i + 0.5) / slots) * duration
            raw_start = max(0.0, centre - clip_len / 2.0)
            raw_end = raw_start + clip_len

            snapped_start, snapped_end, snippet = SentenceSnapper.snap(
                raw_start, raw_end, metadata.subtitles,
                min_duration, max_duration, duration,
            )
            speech_score = self.speech_analyzer.score_speech_dynamics(
                snapped_start, snapped_end, metadata.subtitles
            )
            trans_score = self.hook_detector.score_transcript(snippet)
            audio_score = (
                self.audio_analyzer.score_window(snapped_start, snapped_end, metadata.audio_analysis)
                if has_audio and metadata.audio_analysis
                else 0.0
            )

            if has_audio:
                composite = (audio_score * 0.40) + (speech_score * 0.30) + (trans_score * 0.30)
            else:
                composite = (speech_score * 0.5) + (trans_score * 0.5)

            candidates.append(
                HighlightCandidate(
                    id=f"clip_slice_{int(snapped_start)}",
                    start_time=snapped_start,
                    end_time=snapped_end,
                    duration=round(snapped_end - snapped_start, 2),
                    composite_score=round(composite, 3),
                    breakdown=ScoreBreakdown(
                        audio_score=round(audio_score, 3),
                        speech_score=round(speech_score, 3),
                        transcript_score=round(trans_score, 3),
                    ),
                    label=f"Even slice #{i + 1}",
                    transcript_snippet=snippet[:180] if snippet else None,
                    confidence_tier="LOW",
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

"""Tests for multi-signal scoring engine and deduplication."""

from autoclip.core.models import (
    VideoMetadata,
    HeatmapPoint,
    CommentSignal,
    SubtitleSegment,
    Chapter,
)
from autoclip.engine.scoring import ScoringEngine


def test_scoring_with_heatmap_and_comments():
    engine = ScoringEngine()

    # Build mock metadata with a peak at 60s
    heatmap = [
        HeatmapPoint(start_time=0.0, end_time=10.0, value=0.1),
        HeatmapPoint(start_time=10.0, end_time=20.0, value=0.2),
        HeatmapPoint(start_time=50.0, end_time=70.0, value=0.95), # Strong peak
        HeatmapPoint(start_time=70.0, end_time=80.0, value=0.2),
        HeatmapPoint(start_time=140.0, end_time=160.0, value=0.85), # Second peak
        HeatmapPoint(start_time=160.0, end_time=170.0, value=0.1),
    ]

    comments = [
        CommentSignal(author="ViewerA", text="01:05 ngakak parah wkwk", timestamp_seconds=65.0, like_count=150)
    ]

    subtitles = [
        SubtitleSegment(start_time=48.0, end_time=55.0, text="Nah sekarang perhatikan momen ini."),
        SubtitleSegment(start_time=56.0, end_time=82.0, text="Ternyata gila banget bro hasilnya!"),
        SubtitleSegment(start_time=135.0, end_time=165.0, text="Bagian kedua yang nggak kalah seru."),
    ]

    meta = VideoMetadata(
        id="mock123",
        url="https://youtube.com/watch?v=mock123",
        title="Mock Video Title",
        channel="Mock Channel",
        duration=200.0,
        heatmap=heatmap,
        subtitles=subtitles,
        comments_with_timestamps=comments,
        has_heatmap=True,
        has_subtitles=True,
    )

    candidates = engine.detect_highlights(meta, target_count=2, min_duration=25.0, max_duration=50.0)

    assert len(candidates) >= 1
    # First candidate should cover the 60s region
    top = candidates[0]
    assert 40.0 <= top.start_time <= 65.0
    assert top.composite_score > 0.60
    assert top.breakdown.comment_score > 0.0
    assert top.breakdown.heatmap_score > 0.8

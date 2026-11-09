"""Tests for clip-boundary snapping, gameplay defaults, and flatness detection."""

from autoclip.core.models import (
    CommentSignal,
    HeatmapPoint,
    SubtitleSegment,
    VideoMetadata,
)
from autoclip.core.config import get_settings
from autoclip.engine.heatmap_analyzer import HeatmapAnalyzer
from autoclip.engine.scoring import ScoringEngine
from autoclip.engine.sentence_snapper import SentenceSnapper


def _unpunctuated_captions() -> list:
    """Auto-captions of gamer speech: no terminal punctuation anywhere."""
    return [
        SubtitleSegment(start_time=float(t), end_time=float(t + 4), text=f"kata {t}")
        for t in range(0, 120, 5)
    ]


# --------------------------------------------------------------------------- #
# SentenceSnapper: boundary selection
# --------------------------------------------------------------------------- #


def test_snapper_ends_near_target_not_farthest_boundary():
    """The clip must not inflate to max_duration when a closer end exists."""
    subtitles = _unpunctuated_captions()

    start, end, _ = SentenceSnapper.snap(
        raw_start=10.0, raw_end=40.0, subtitles=subtitles,
        min_duration=15.0, max_duration=35.0, video_duration=200.0,
    )

    duration = end - start
    assert duration <= 35.0
    # Target was 30s; the old code took the farthest boundary in range (~35s).
    assert duration <= 32.0, f"clip inflated to {duration}s instead of ~30s"


def test_snapper_prefers_punctuated_end_on_tie():
    """A punctuated boundary wins only when it is effectively as close."""
    subtitles = [
        SubtitleSegment(start_time=0.0, end_time=5.0, text="pembuka"),
        SubtitleSegment(start_time=5.0, end_time=20.0, text="tengah"),
        SubtitleSegment(start_time=20.0, end_time=21.0, text="penutup lengkap."),
    ]

    _, end, _ = SentenceSnapper.snap(
        raw_start=0.0, raw_end=20.5, subtitles=subtitles,
        min_duration=15.0, max_duration=35.0, video_duration=100.0,
    )

    assert end == 21.0


def test_snapper_ignores_distant_punctuation():
    """Punctuation must not drag the end far past the requested duration."""
    subtitles = [
        SubtitleSegment(start_time=0.0, end_time=10.0, text="awal"),
        SubtitleSegment(start_time=10.0, end_time=20.0, text="target dekat"),
        SubtitleSegment(start_time=20.0, end_time=34.0, text="jauh sekali."),
    ]

    _, end, _ = SentenceSnapper.snap(
        raw_start=0.0, raw_end=20.0, subtitles=subtitles,
        min_duration=15.0, max_duration=35.0, video_duration=100.0,
    )

    # 20.0 is near the target; 34.0 sits beyond the 2s tie tolerance.
    assert end == 20.0


def test_snapper_respects_duration_bounds():
    subtitles = _unpunctuated_captions()
    start, end, snippet = SentenceSnapper.snap(
        raw_start=30.0, raw_end=200.0, subtitles=subtitles,
        min_duration=15.0, max_duration=35.0, video_duration=120.0,
    )

    assert 15.0 <= (end - start) <= 35.0
    assert end <= 120.0
    assert start >= 0.0
    assert snippet


def test_snapper_handles_empty_captions():
    start, end, snippet = SentenceSnapper.snap(
        raw_start=10.0, raw_end=20.0, subtitles=[],
        min_duration=15.0, max_duration=35.0, video_duration=100.0,
    )
    assert end - start >= 15.0
    assert end - start <= 35.0
    assert snippet == ""


def test_snapper_swaps_inverted_bounds():
    subtitles = _unpunctuated_captions()
    start, end, _ = SentenceSnapper.snap(
        raw_start=10.0, raw_end=40.0, subtitles=subtitles,
        min_duration=35.0, max_duration=15.0, video_duration=200.0,
    )
    assert 15.0 <= (end - start) <= 35.0


# --------------------------------------------------------------------------- #
# Gameplay duration defaults
# --------------------------------------------------------------------------- #


def test_gameplay_duration_defaults():
    settings = get_settings()
    assert settings.default_min_duration == 15.0
    assert settings.default_max_duration == 35.0


def test_detect_highlights_uses_configured_defaults():
    """Omitting durations must fall back to the gameplay window, not 25-60."""
    engine = ScoringEngine()
    meta = VideoMetadata(
        id="x", url="u", title="t", channel="c", duration=600.0,
        has_heatmap=False, has_subtitles=False,
    )

    candidates = engine.detect_highlights(meta, target_count=2)
    assert candidates, "expected even-slice fallback candidates"
    for cand in candidates:
        assert 15.0 <= cand.duration <= 35.0


# --------------------------------------------------------------------------- #
# Heatmap flatness detection
# --------------------------------------------------------------------------- #


def _heatmap(values) -> list:
    return [
        HeatmapPoint(start_time=i * 10.0, end_time=(i + 1) * 10.0, value=v)
        for i, v in enumerate(values)
    ]


def test_flat_heatmap_is_detected():
    verdict = HeatmapAnalyzer.analyze(_heatmap([0.5, 0.51, 0.49, 0.5, 0.52, 0.5]))
    assert verdict.is_flat
    assert verdict.reasons


def test_spiky_heatmap_is_not_flat():
    values = [0.05, 0.08, 0.06, 0.95, 0.07, 0.05, 0.06, 0.05]
    verdict = HeatmapAnalyzer.analyze(_heatmap(values))
    assert not verdict.is_flat
    assert verdict.best_prominence_ratio > 0.2


def test_high_range_but_no_standout_peak_is_flat():
    """A rising ramp has range but no local peak standing out."""
    values = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8]
    verdict = HeatmapAnalyzer.analyze(_heatmap(values))
    assert verdict.is_flat
    assert verdict.dynamic_range >= 0.25


def test_too_few_buckets_is_flat():
    verdict = HeatmapAnalyzer.analyze(_heatmap([0.1, 0.9]))
    assert verdict.is_flat


def test_flat_heatmap_routes_to_alternative_signals():
    """A flat curve must not be trusted; comments should drive selection."""
    engine = ScoringEngine()
    meta = VideoMetadata(
        id="x", url="u", title="t", channel="c", duration=600.0,
        heatmap=_heatmap([0.50, 0.51, 0.50, 0.52, 0.49, 0.50]),
        subtitles=_unpunctuated_captions(),
        comments_with_timestamps=[
            CommentSignal(author="a", text="05:00 keren", timestamp_seconds=300.0, like_count=100)
        ],
        has_heatmap=True,
        has_subtitles=True,
    )

    candidates = engine.detect_highlights(meta, target_count=1)

    assert engine.last_heatmap_verdict is not None
    assert engine.last_heatmap_verdict.is_flat
    assert candidates
    # The chosen clip should sit on the comment-tagged moment.
    assert abs(candidates[0].start_time - 300.0) <= 20.0


def test_no_candidates_falls_back_to_even_slicing():
    """A fire-and-forget batch must never silently produce zero clips."""
    engine = ScoringEngine()
    meta = VideoMetadata(
        id="x", url="u", title="t", channel="c", duration=600.0,
        heatmap=_heatmap([0.5, 0.5, 0.5, 0.5, 0.5]),
        has_heatmap=True, has_subtitles=False,
    )

    candidates = engine.detect_highlights(meta, target_count=3)

    assert candidates
    assert len(candidates) == 3
    for cand in candidates:
        assert 15.0 <= cand.duration <= 35.0
        assert 0.0 <= cand.start_time < 600.0


def test_even_slice_when_no_heatmap_at_all():
    engine = ScoringEngine()
    meta = VideoMetadata(
        id="x", url="u", title="t", channel="c", duration=300.0,
        has_heatmap=False, has_subtitles=False,
    )
    candidates = engine.detect_highlights(meta, target_count=2)
    assert len(candidates) == 2

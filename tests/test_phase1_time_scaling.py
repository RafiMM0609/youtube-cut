"""Tests for Phase 1 time-based parameter scaling and candidate separation."""

import pytest
from autoclip.engine.signal_processing import (
    calculate_time_scaled_params,
    find_peaks,
    moving_average,
)
from autoclip.engine.deduplicator import suppress_overlapping_candidates
from autoclip.core.models import HighlightCandidate, ScoreBreakdown


def test_time_scaled_params_on_varying_durations():
    """Verifies that smoothing and distance parameters scale to video length."""
    # 5-minute video: 300s, 100 buckets -> 3s per bucket
    p_5m = calculate_time_scaled_params(
        video_duration=300.0,
        bucket_count=100,
        dynamic_range=0.8,
        target_smoothing_seconds=12.0,
        target_min_distance_seconds=10.0,
    )
    # 12s / 3s = 4 -> odd nearest is 3 (or 5)
    assert p_5m["window_size"] in (3, 5)
    # 10s / 3s = 3 buckets
    assert p_5m["min_distance"] == 3
    # Prominence scales relative to dynamic range: 0.8 * 0.15 = 0.12
    assert p_5m["min_prominence"] == pytest.approx(0.12, abs=0.01)

    # 20-minute video: 1200s, 100 buckets -> 12s per bucket
    p_20m = calculate_time_scaled_params(
        video_duration=1200.0,
        bucket_count=100,
        dynamic_range=0.8,
        target_smoothing_seconds=12.0,
        target_min_distance_seconds=10.0,
    )
    # Bucket is already 12s; window size must not over-smooth
    assert p_20m["window_size"] == 1
    # 10s / 12s -> 1 bucket min distance
    assert p_20m["min_distance"] == 1

    # 40-minute video: 2400s, 100 buckets -> 24s per bucket
    p_40m = calculate_time_scaled_params(
        video_duration=2400.0,
        bucket_count=100,
        dynamic_range=0.8,
        target_smoothing_seconds=12.0,
        target_min_distance_seconds=10.0,
    )
    assert p_40m["window_size"] == 1
    assert p_40m["min_distance"] == 1


def test_time_scaled_prominence_tracks_dynamic_range():
    """Prominence threshold adapts to the curve's own dynamic range."""
    # High dynamic range
    p_high = calculate_time_scaled_params(
        video_duration=600.0, bucket_count=100, dynamic_range=0.9, prominence_ratio=0.15
    )
    assert p_high["min_prominence"] == pytest.approx(0.135, abs=0.005)

    # Low dynamic range
    p_low = calculate_time_scaled_params(
        video_duration=600.0, bucket_count=100, dynamic_range=0.3, prominence_ratio=0.15
    )
    assert p_low["min_prominence"] == pytest.approx(0.045, abs=0.005)

    # Floor guard: minimum prominence is never below 0.02
    p_tiny = calculate_time_scaled_params(
        video_duration=600.0, bucket_count=100, dynamic_range=0.05, prominence_ratio=0.15
    )
    assert p_tiny["min_prominence"] >= 0.02


def test_identical_curves_at_20m_and_40m_yield_comparable_peak_counts():
    """Core regression guard for §2.3: 40m video must not flatten away peaks."""
    # Synthetic curve with 2 clear distinct spikes
    curve = [0.1] * 100
    curve[25] = 0.9  # Peak 1
    curve[65] = 0.85 # Peak 2

    # 20-minute video
    params_20m = calculate_time_scaled_params(
        video_duration=1200.0, bucket_count=100, dynamic_range=0.8
    )
    smoothed_20m = moving_average(curve, window_size=params_20m["window_size"])
    peaks_20m = find_peaks(
        smoothed_20m,
        min_prominence=params_20m["min_prominence"],
        min_distance=params_20m["min_distance"],
        threshold=params_20m["threshold"],
    )

    # 40-minute video
    params_40m = calculate_time_scaled_params(
        video_duration=2400.0, bucket_count=100, dynamic_range=0.8
    )
    smoothed_40m = moving_average(curve, window_size=params_40m["window_size"])
    peaks_40m = find_peaks(
        smoothed_40m,
        min_prominence=params_40m["min_prominence"],
        min_distance=params_40m["min_distance"],
        threshold=params_40m["threshold"],
    )

    # Both must identify both peaks without suppressing them
    assert len(peaks_20m) == 2
    assert len(peaks_40m) == 2
    assert 25 in peaks_20m and 65 in peaks_20m
    assert 25 in peaks_40m and 65 in peaks_40m


def test_candidate_separation_enforces_diversity():
    """Separates candidates so they do not cluster within min_separation_seconds."""
    c1 = HighlightCandidate(
        id="c1", start_time=100.0, end_time=125.0, duration=25.0, composite_score=0.90,
        breakdown=ScoreBreakdown(), label="Top Highlight"
    )
    # c2 is only 30s away from c1 (same scene cluster, no overlap)
    c2_near = HighlightCandidate(
        id="c2", start_time=130.0, end_time=155.0, duration=25.0, composite_score=0.85,
        breakdown=ScoreBreakdown(), label="Near Highlight"
    )
    # c3 is 150s away from c1 (distinct scene)
    c3_far = HighlightCandidate(
        id="c3", start_time=250.0, end_time=275.0, duration=25.0, composite_score=0.80,
        breakdown=ScoreBreakdown(), label="Far Highlight"
    )

    # Target count = 2, min_separation = 90.0s
    selected = suppress_overlapping_candidates(
        [c1, c2_near, c3_far],
        target_count=2,
        max_overlap_seconds=5.0,
        min_separation_seconds=90.0,
    )

    assert len(selected) == 2
    assert selected[0].id == "c1"
    # c3_far is picked instead of c2_near to guarantee distinct highlights
    assert selected[1].id == "c3"


def test_candidate_separation_relaxes_when_fewer_survive():
    """Progressive relaxation ensures target_count is fulfilled if valid non-overlapping clips exist."""
    c1 = HighlightCandidate(
        id="c1", start_time=100.0, end_time=125.0, duration=25.0, composite_score=0.90,
        breakdown=ScoreBreakdown(), label="Top Highlight"
    )
    # Only one other candidate exists, and it's 40s away (< 90s min_separation)
    c2 = HighlightCandidate(
        id="c2", start_time=140.0, end_time=165.0, duration=25.0, composite_score=0.80,
        breakdown=ScoreBreakdown(), label="Near Highlight"
    )

    # Asking for 2 clips: relaxation must allow c2 to be selected rather than returning only 1 clip
    selected = suppress_overlapping_candidates(
        [c1, c2],
        target_count=2,
        max_overlap_seconds=5.0,
        min_separation_seconds=90.0,
    )

    assert len(selected) == 2
    assert selected[0].id == "c1"
    assert selected[1].id == "c2"

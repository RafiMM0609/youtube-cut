"""Tests for signal smoothing and peak detection algorithms."""

from autoclip.engine.signal_processing import moving_average, find_peaks


def test_moving_average_smoothing():
    raw = [0.1, 0.9, 0.1, 0.8, 0.2]
    smoothed = moving_average(raw, window_size=3)
    assert len(smoothed) == len(raw)
    # The middle values should be smoothed
    assert smoothed[1] < 0.9
    assert smoothed[2] > 0.1


def test_find_peaks_identifies_local_maxima():
    # Signal with two clear peaks at indices 3 and 8
    # 0    1    2    3    4    5    6    7    8    9
    signal = [0.1, 0.2, 0.3, 0.9, 0.3, 0.2, 0.3, 0.5, 0.85, 0.1]
    peaks = find_peaks(signal, min_prominence=0.2, min_distance=2, threshold=0.4)

    assert 3 in peaks
    assert 8 in peaks
    # Index 3 (0.90) should be ranked higher or equal to Index 8 (0.85)
    assert peaks[0] == 3


def test_find_peaks_enforces_minimum_distance():
    # Two adjacent high spikes at index 4 and 5
    signal = [0.1, 0.1, 0.2, 0.5, 0.95, 0.90, 0.4, 0.1, 0.1]
    peaks = find_peaks(signal, min_prominence=0.2, min_distance=3, threshold=0.4)

    # Only one of 4 or 5 should be accepted due to min_distance=3
    assert len(peaks) == 1
    assert peaks[0] == 4
